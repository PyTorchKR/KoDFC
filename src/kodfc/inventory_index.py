"""검증한 수집 snapshot을 한 로컬 읽기 전용 검색 색인으로 연결한다."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sqlite3
import stat
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import yaml

from kodfc.catalog import _search_text
from kodfc.cli_parser import KoreanArgumentParser
from kodfc.errors import KODFCError
from kodfc.inventory_manifest import report_snapshots, snapshot_scope
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object
from kodfc.repository import (
    DATASET_ID_PATTERN,
    MAX_QUERY_LENGTH,
    DatasetCatalogService,
    RepositoryConfig,
    _normalize_sources_document,
    _normalize_taxonomy_document,
    effective_result_limit,
)
from kodfc.schema_store import available_schemas, load_schema
from kodfc.secure_io import read_repository_file, secure_open_flags, stat_identity
from kodfc.validation import load_yaml_document

DATABASE = "catalog.sqlite"
INDEX_VERSION = "0.1.0"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _invalid() -> KODFCError:
    return KODFCError("INDEX_INVALID: 색인 형식·지문·완료 상태가 유효하지 않습니다.")


def _database_fingerprint(root: Path) -> tuple[dict[str, Any], tuple[int, ...]]:
    """DB 전체를 메모리에 올리지 않고 고정 파일의 지문을 계산한다."""
    descriptor = os.open(root / DATABASE, secure_open_flags())
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise _invalid()
        digest = hashlib.sha256()
        while chunk := os.read(descriptor, 1024 * 1024):
            digest.update(chunk)
        identity = stat_identity(before)
        if identity != stat_identity(os.fstat(descriptor)) or identity != stat_identity(
            (root / DATABASE).lstat()
        ):
            raise _invalid()
        return {"file": DATABASE, "bytes": before.st_size, "sha256": digest.hexdigest()}, identity
    finally:
        os.close(descriptor)


def build_index(
    project_root: Path,
    reports: list[Path],
    output: Path,
    sources: list[str] | None = None,
) -> dict[str, Any]:
    """새 디렉터리에 색인을 만들고 완료 manifest를 마지막에 쓴다. 덮어쓰지 않는다."""
    project_root = project_root.resolve()
    # 시작 시점 report도 고정한다. 원천 데이터와 API는 이 경로에서 열지 않는다.
    inputs: list[dict[str, Any]] = []
    for report in reports:
        relative = report.absolute().relative_to(project_root)
        _, raw, error = read_repository_file(project_root, relative.parts, max_bytes=16 * 1024**2)
        if error or raw is None:
            raise _invalid()
        inputs.append(
            {
                "path": relative.as_posix(),
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
    selected = report_snapshots(project_root, reports, sources)
    canonical: dict[str, Any] = {}
    for name, normalize in [
        ("sources", _normalize_sources_document),
        ("taxonomy", _normalize_taxonomy_document),
    ]:
        parts = ("catalog", f"{name}.yaml")
        _, raw, error = read_repository_file(project_root, parts, max_bytes=4 * 1024**2)
        if error or raw is None:
            raise _invalid()
        try:
            document = load_yaml_document(Path(parts[-1]), content=raw.decode("utf-8"))
        except (ValueError, yaml.YAMLError) as parse_error:
            raise _invalid() from parse_error
        if not isinstance(document, dict):
            raise _invalid()
        canonical[name] = normalize(document)
        inputs.append(
            {"path": "/".join(parts), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        )
    output.mkdir(parents=True, exist_ok=False)
    count = 0
    cards = 0
    source_items = {item["id"]: item for item in canonical["sources"]["sources"]}
    source_name_variants = []
    scopes = []
    try:
        with closing(sqlite3.connect(output / DATABASE)) as db, db:
            db.executescript("""
                CREATE TABLE metadata (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE datasets (
                    dataset_id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL UNIQUE,
                    source TEXT NOT NULL, modalities TEXT NOT NULL, tasks TEXT NOT NULL,
                    languages TEXT NOT NULL, access_type TEXT NOT NULL,
                    search_text TEXT NOT NULL, payload TEXT NOT NULL, card TEXT
                );
                CREATE INDEX datasets_source ON datasets(source, ordinal);
            """)
            for root, expected in selected:
                service = DatasetCatalogService(RepositoryConfig(root, max_results=100))
                status = service.get_catalog_status()
                if (
                    service.catalog_sha256 != expected["catalog_sha256"]
                    or status["dataset_count"] != expected["shard_count"]
                    or not status["is_valid"]
                ):
                    raise _invalid()
                public = service.get_taxonomy()
                if canonical["taxonomy"] != public["taxonomy"]:
                    raise KODFCError("INDEX_CONFLICT: snapshot 사이의 분류체계가 다릅니다.")
                for source in public["sources"]["sources"]:
                    previous = source_items.get(source["id"])
                    if previous is None or any(
                        previous[key] != source[key] for key in ("homepage", "kind")
                    ):
                        raise KODFCError(
                            "INDEX_CONFLICT: 현재 등록부와 출처 ID·주소·종류가 다릅니다."
                        )
                    if previous["name"] != source["name"]:
                        source_name_variants.append(
                            {
                                "repository_root": root.relative_to(project_root).as_posix(),
                                "source_id": source["id"],
                                "snapshot_name": source["name"],
                                "canonical_name": previous["name"],
                            }
                        )
                for offset in range(0, expected["shard_count"], 100):
                    page = service.search_datasets(offset=offset, limit=100)
                    for entry in page["items"]:
                        if entry["source"]["id"] != expected["source"]:
                            raise _invalid()
                        card = (
                            service.get_fitness_card(entry["dataset_id"])
                            if entry.get("card_path")
                            else None
                        )
                        db.execute(
                            "INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (
                                entry["dataset_id"],
                                count,
                                entry["source"]["id"],
                                _json(entry["modalities"]),
                                _json(entry["tasks"]),
                                _json(entry["languages"]),
                                entry["access"]["type"],
                                _search_text(entry).casefold(),
                                _json(entry),
                                _json(card) if card is not None else None,
                            ),
                        )
                        count += 1
                        cards += card is not None
                if snapshot_scope(root) != expected:
                    raise _invalid()
                scopes.append(
                    {"repository_root": root.relative_to(project_root).as_posix(), **expected}
                )
                print(f"색인 {len(scopes)}/{len(selected)} snapshot, {count:,}항목", flush=True)
            status = dict(
                dataset_count=count,
                linked_card_count=cards,
                valid_card_count=cards,
                issue_count=0,
                is_valid=True,
                issues=[],
                schema_version="0.1.0",
                read_only=True,
            )
            db.executemany(
                "INSERT INTO metadata VALUES (?,?)",
                [
                    ("status", _json(status)),
                    ("taxonomy", _json(canonical)),
                    ("version", _json(INDEX_VERSION)),
                ],
            )
            db.commit()
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise _invalid()
        fingerprint, _ = _database_fingerprint(output)
        for reference in inputs:
            _, raw, error = read_repository_file(
                project_root, Path(reference["path"]).parts, max_bytes=16 * 1024**2
            )
            if error or raw is None or hashlib.sha256(raw).hexdigest() != reference["sha256"]:
                raise _invalid()
        manifest = dict(
            format_version=INDEX_VERSION,
            kind="kodfc-inventory-index",
            status="complete",
            built_at=datetime.now(UTC).isoformat(),
            database=fingerprint,
            records=count,
            linked_cards=cards,
            snapshots=len(scopes),
            inputs=inputs,
            snapshot_scope=scopes,
            source_name_variants=source_name_variants,
            provider_catalog_coverage="not_assessed",
        )
        with (output / "manifest.json").open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        return manifest
    except sqlite3.IntegrityError as error:
        raise KODFCError("INDEX_CONFLICT: 데이터셋 ID 또는 색인 순서가 중복됩니다.") from error
    except (OSError, sqlite3.Error) as error:
        raise _invalid() from error


@dataclass(frozen=True, slots=True)
class InventoryIndexConfig:
    index_root: Path
    max_results: int = 50

    def __post_init__(self) -> None:
        object.__setattr__(self, "index_root", self.index_root.expanduser().resolve())
        if not 1 <= self.max_results <= 100:
            raise ValueError("max_results는 1 이상 100 이하여야 합니다.")


class IndexedCatalogService:
    """기동 시 지문을 확인한 고정 색인을 읽는다. MCP 호출로는 경로를 받지 않는다."""

    def __init__(self, config: InventoryIndexConfig) -> None:
        self.config = config
        self.root = config.index_root
        self.path = self.root / DATABASE
        try:
            _, raw, error = read_repository_file(
                self.root, ("manifest.json",), max_bytes=4 * 1024**2
            )
            if error or raw is None:
                raise _invalid()
            manifest = loads_finite_json(raw, object_pairs_hook=unique_json_object)
            ensure_document_depth(manifest, max_depth=40)
            fingerprint, self._identity = _database_fingerprint(self.root)
            if (
                not isinstance(manifest, dict)
                or manifest.get("format_version") != INDEX_VERSION
                or manifest.get("kind") != "kodfc-inventory-index"
                or manifest.get("status") != "complete"
                or manifest.get("database") != fingerprint
            ):
                raise _invalid()
            with self._connect() as db:
                if db.execute("SELECT payload FROM metadata WHERE key='version'").fetchone() != (
                    _json(INDEX_VERSION),
                ):
                    raise _invalid()
                self._status = self._metadata(db, "status")
                self._taxonomy = self._metadata(db, "taxonomy")
                count = db.execute("SELECT count(*),count(card) FROM datasets").fetchone()
                if count != (manifest["records"], manifest["linked_cards"]) or count != (
                    self._status["dataset_count"],
                    self._status["valid_card_count"],
                ):
                    raise _invalid()
        except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as error:
            raise _invalid() from error

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            if stat_identity(self.path.lstat()) != self._identity:
                raise _invalid()
            db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
            try:
                db.execute("PRAGMA query_only=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                yield db
            finally:
                db.close()
            if stat_identity(self.path.lstat()) != self._identity:
                raise _invalid()
        except (OSError, sqlite3.Error) as error:
            raise _invalid() from error

    @staticmethod
    def _metadata(db: sqlite3.Connection, key: str) -> dict[str, Any]:
        row = db.execute("SELECT payload FROM metadata WHERE key=?", (key,)).fetchone()
        if row is None:
            raise _invalid()
        return cast(dict[str, Any], loads_finite_json(row[0], object_pairs_hook=unique_json_object))

    def search_datasets(
        self,
        *,
        query: str | None = None,
        source: str | None = None,
        modality: str | None = None,
        task: str | None = None,
        language: str | None = None,
        access_type: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> dict[str, Any]:
        limit = effective_result_limit(limit, self.config.max_results)
        if query is not None and len(query) > MAX_QUERY_LENGTH:
            raise KODFCError(f"INVALID_QUERY: query는 {MAX_QUERY_LENGTH}자를 초과할 수 없습니다.")
        if offset < 0:
            raise KODFCError("INVALID_OFFSET: offset은 0 이상이어야 합니다.")
        if not 1 <= limit <= self.config.max_results:
            raise KODFCError(
                f"INVALID_LIMIT: limit은 1 이상 {self.config.max_results} 이하여야 합니다."
            )
        clauses = []
        parameters: list[str | int] = []
        for field, value in [("source", source), ("access_type", access_type)]:
            if value:
                clauses.append(f"{field}=?")
                parameters.append(value)
        for field, value in [("modalities", modality), ("tasks", task), ("languages", language)]:
            if value:
                clauses.append(f"EXISTS (SELECT 1 FROM json_each({field}) WHERE value=?)")
                parameters.append(value)
        if query:
            clauses.append("instr(search_text,?)>0")
            parameters.append(query.casefold())
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connect() as db:
            total = db.execute("SELECT count(*) FROM datasets" + where, parameters).fetchone()[0]
            rows = []
            if offset < total:
                rows = db.execute(
                    "SELECT payload FROM datasets" + where + " ORDER BY ordinal LIMIT ? OFFSET ?",
                    [*parameters, limit, offset],
                ).fetchall()
        return {
            "items": [json.loads(row[0]) for row in rows],
            "total": total,
            "offset": offset,
            "limit": limit,
        }

    def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        return self._entry(dataset_id, card=False)

    def get_fitness_card(self, dataset_id: str) -> dict[str, Any]:
        return self._entry(dataset_id, card=True)

    def _entry(self, dataset_id: str, *, card: bool) -> dict[str, Any]:
        if not DATASET_ID_PATTERN.fullmatch(dataset_id):
            raise KODFCError("INVALID_DATASET_ID: 올바른 dataset_id를 지정하세요.")
        with self._connect() as db:
            row = db.execute(
                "SELECT payload,card FROM datasets WHERE dataset_id=?", (dataset_id,)
            ).fetchone()
        if row is None:
            raise KODFCError(f"DATASET_NOT_FOUND: 데이터셋을 찾을 수 없습니다: {dataset_id}")
        payload = row[1 if card else 0]
        if payload is None:
            raise KODFCError(f"CARD_NOT_AVAILABLE: 연결된 Fitness Card가 없습니다: {dataset_id}")
        return cast(dict[str, Any], json.loads(payload))

    def get_catalog_status(self) -> dict[str, Any]:
        with self._connect():
            return copy.deepcopy(self._status)

    def get_taxonomy(self) -> dict[str, Any]:
        with self._connect():
            return copy.deepcopy(self._taxonomy)

    def get_schema(self, name: str) -> dict[str, Any]:
        if name not in available_schemas():
            raise KODFCError("SCHEMA_NOT_FOUND: 지원하는 스키마 이름을 지정하세요.")
        return copy.deepcopy(load_schema(name))


def main(argv: Sequence[str] | None = None) -> int:
    parser = KoreanArgumentParser(
        description="수집 보고서의 검증된 snapshot을 로컬 검색 색인으로 만듭니다."
    )
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--inventory-report", type=Path, action="append", required=True)
    parser.add_argument("--source", action="append")
    parser.add_argument(
        "--output", type=Path, required=True, help="새 색인 디렉터리(덮어쓰기 없음)"
    )
    args = parser.parse_args(argv)
    try:
        result = build_index(args.project_root, args.inventory_report, args.output, args.source)
        print(f"색인 완료: {result['records']:,}항목, {result['snapshots']}개 snapshot")
    except (KODFCError, RuntimeError, ValueError, OSError) as error:
        parser.exit(2, f"오류: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
