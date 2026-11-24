"""검증한 수집 snapshot을 한 로컬 읽기 전용 검색 색인으로 연결한다."""

from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import sqlite3
import stat
import time
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from kodfc.catalog import catalog_search_text
from kodfc.catalog_backend import validate_search_window
from kodfc.cli_parser import KoreanArgumentParser
from kodfc.errors import KODFCError
from kodfc.inventory_manifest import report_snapshots, snapshot_scope
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object
from kodfc.migration import TIERS, Tier, migrate_catalog_entry
from kodfc.repository import (
    DATASET_ID_PATTERN,
    DatasetCatalogService,
    RepositoryConfig,
    normalize_sources_document,
    normalize_taxonomy_document,
)
from kodfc.schema_store import available_schemas, load_schema
from kodfc.secure_io import read_repository_file, secure_open_flags, stat_identity
from kodfc.validation import load_yaml_document

DATABASE = "catalog.sqlite"
INDEX_VERSION = "0.1.0"
# 검색어 부분 일치를 위한 선택적 FTS5 trigram 색인. 없는 이전 색인은 전체 스캔으로 읽는다.
FTS_TABLE = "datasets_fts"
FTS_MIN_QUERY_CHARS = 3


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


INDEX_VERIFICATION_MODES: tuple[str, ...] = ("always", "cached")
_VERIFICATION_CACHE = "index-verification.json"
_MAX_CACHE_BYTES = 1024 * 1024


# 검사 내용을 바꾸면 올린다. 이전 버전이 남긴 기록은 믿지 않고 전체를 다시 검증한다.
_VERIFICATION_CHECKS_VERSION = 1


def _verification_cache_path(config: InventoryIndexConfig) -> Path:
    if config.cache_dir is not None:
        return config.cache_dir / _VERIFICATION_CACHE
    explicit = os.environ.get("KODFC_CACHE_DIR")
    if explicit:
        return Path(explicit).expanduser() / _VERIFICATION_CACHE
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".cache"
    return root / "kodfc" / _VERIFICATION_CACHE


def _read_verification_cache(path: Path) -> dict[str, Any]:
    """검증 기록을 읽는다. 읽을 수 없거나 믿을 수 없으면 빈 기록으로 본다(전체 검증으로 돌아감).

    다른 사용자가 만들었거나 고칠 수 있는 파일은 믿지 않는다.
    """

    try:
        status = path.lstat()
        if not stat.S_ISREG(status.st_mode) or status.st_size > _MAX_CACHE_BYTES:
            return {}
        if os.name == "posix" and (status.st_uid != os.getuid() or status.st_mode & 0o022):
            return {}
        document = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        # 기록은 시작 시간을 줄이는 수단일 뿐이다. 어떤 문제든 전체 검증으로 돌아가면 된다.
        return {}
    return document if isinstance(document, dict) else {}


def _write_verification_cache(path: Path, document: dict[str, Any]) -> None:
    """기록을 못 남겨도 조회에는 영향이 없다. 다음 시작 때 전체를 다시 대조할 뿐이다."""

    temporary = path.with_name(f"{path.name}.{os.getpid()}.{time.monotonic_ns()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(temporary, flags, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(json.dumps(document, ensure_ascii=True, indent=2) + "\n")
        os.replace(temporary, path)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _verified_fingerprint(
    config: InventoryIndexConfig, manifest_raw: bytes, manifest: Any
) -> tuple[dict[str, Any], tuple[int, ...], bool, dict[str, Any] | None]:
    """(DB 지문, identity, 이전 검증을 그대로 믿는지, 검증 뒤 남길 기록)을 돌려준다.

    ``cached``이고 파일 identity·manifest·선언된 지문이 지난번 전체 검증 때와 같으면 전체 대조를
    건너뛴다. 그렇지 않으면 전체를 대조하고, 호출자가 나머지 검사까지 통과한 뒤 기록을 남긴다.
    """

    root = config.index_root
    if config.verification != "cached":
        fingerprint, identity = _database_fingerprint(root)
        return fingerprint, identity, False, None
    declared = manifest.get("database") if isinstance(manifest, dict) else None
    status = (root / DATABASE).lstat()
    if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
        raise _invalid()
    identity = stat_identity(status)
    record = {
        "checks_version": _VERIFICATION_CHECKS_VERSION,
        "identity": list(identity),
        "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        "database": declared,
    }
    try:
        cache = _read_verification_cache(_verification_cache_path(config))
    except Exception:
        # 예: 홈 폴더를 알 수 없는 계정. 기록 없이 전체 검증으로 진행한다.
        cache = {}
    if isinstance(declared, dict) and cache.get(str(root)) == record:
        return declared, identity, True, None
    fingerprint, identity = _database_fingerprint(root)
    return fingerprint, identity, False, {**record, "identity": list(identity)}


def _remember_verification(config: InventoryIndexConfig, record: dict[str, Any]) -> None:
    try:
        path = _verification_cache_path(config)
        cache = _read_verification_cache(path)
        cache[str(config.index_root)] = record
        _write_verification_cache(path, cache)
    except Exception:
        return


_BUILD_TABLE = "build_snapshots"
_BUILD_PLAN_KEY = "build_plan"
_BUILD_PHASE_KEY = "build_phase"
_BUILD_LOCK = ".build.lock"
_BUILD_FTS_KEY = "build_fts_rowid"
_FTS_CHUNK_ROWS = 50_000


def build_index(
    project_root: Path,
    reports: list[Path],
    output: Path,
    sources: list[str] | None = None,
    migrate_tier: Tier | None = None,
    *,
    resume: bool = False,
    time_budget_seconds: float | None = None,
) -> dict[str, Any]:
    """새 디렉터리에 색인을 만들고 완료 manifest를 마지막에 쓴다. 덮어쓰지 않는다.

    ``migrate_tier``를 주면 0.1.0 항목을 그 계층의 카탈로그 0.2.0으로 바꿔 색인한다. 원본
    snapshot은 그대로이며 지문 검증도 원본 기준이다. 계층은 추정하지 않고 호출자가 정한다.

    snapshot마다 항목과 완료 기록을 한 트랜잭션으로 넣으므로 중단돼도 반쯤 들어간 snapshot은
    남지 않는다. ``resume``이면 같은 입력·snapshot·변환 계획으로 중단된 색인을 이어서 만들고,
    이미 넣은 snapshot의 지문을 다시 확인한다. ``time_budget_seconds``가 지나면 다음 단계를
    시작하지 않고 ``{"status": "in_progress", ...}``를 돌려준다. 완료 manifest가 없는 색인은
    MCP가 열지 않는다.
    """
    started = time.monotonic()
    worked = False  # 호출마다 최소 한 단계는 진행해 시간 예산이 작아도 끝이 난다.

    def out_of_time() -> bool:
        return (
            worked
            and time_budget_seconds is not None
            and time.monotonic() - started > time_budget_seconds
        )

    migrated_validator = (
        Draft202012Validator(load_schema("catalog", "0.2.0"), format_checker=FormatChecker())
        if migrate_tier is not None
        else None
    )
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
        ("sources", normalize_sources_document),
        ("taxonomy", normalize_taxonomy_document),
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
    planned_scopes = [
        {"repository_root": root.relative_to(project_root).as_posix(), **expected}
        for root, expected in selected
    ]
    plan = {
        "index_version": INDEX_VERSION,
        "inputs": inputs,
        "snapshots": planned_scopes,
        "migrate_tier": migrate_tier,
    }
    if resume:
        if (output / "manifest.json").exists():
            raise KODFCError("INDEX_CONFLICT: 이미 완료된 색인은 이어서 만들지 않습니다.")
        if not (output / DATABASE).is_file():
            raise _invalid()
    else:
        output.mkdir(parents=True, exist_ok=False)
    source_items = {item["id"]: item for item in canonical["sources"]["sources"]}
    lock = -1
    try:
        lock = os.open(output / _BUILD_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise KODFCError("INDEX_CONFLICT: 같은 색인을 다른 작업이 만들고 있습니다.") from None
        with closing(sqlite3.connect(output / DATABASE)) as db:
            if not resume:
                db.executescript(f"""
                    CREATE TABLE metadata (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
                    CREATE TABLE datasets (
                        dataset_id TEXT PRIMARY KEY, ordinal INTEGER NOT NULL UNIQUE,
                        source TEXT NOT NULL, modalities TEXT NOT NULL, tasks TEXT NOT NULL,
                        languages TEXT NOT NULL, access_type TEXT NOT NULL,
                        search_text TEXT NOT NULL, payload TEXT NOT NULL, card TEXT
                    );
                    CREATE INDEX datasets_source ON datasets(source, ordinal);
                    CREATE TABLE {_BUILD_TABLE} (
                        position INTEGER PRIMARY KEY, payload TEXT NOT NULL
                    );
                """)
                with db:
                    db.execute("INSERT INTO metadata VALUES (?,?)", (_BUILD_PLAN_KEY, _json(plan)))
            elif _metadata_value(db, _BUILD_PLAN_KEY) != plan:
                raise KODFCError(
                    "INDEX_CONFLICT: 이어서 만들 색인의 입력·snapshot·변환 계획이 다릅니다."
                )
            done = [
                cast(dict[str, Any], json.loads(row[0]))
                for row in db.execute(f"SELECT payload FROM {_BUILD_TABLE} ORDER BY position")
            ]
            for position, record in enumerate(done):
                root, expected = selected[position]
                if record["scope"] != planned_scopes[position] or snapshot_scope(root) != expected:
                    raise _invalid()
            count, cards = db.execute("SELECT count(*), count(card) FROM datasets").fetchone()

            def progress(phase: str) -> dict[str, Any]:
                return {
                    "status": "in_progress",
                    "phase": phase,
                    "snapshots_done": len(done),
                    "snapshots_total": len(selected),
                    "records": count,
                }

            for position in range(len(done), len(selected)):
                if out_of_time():
                    return progress("snapshots")
                root, expected = selected[position]
                with db:
                    added, added_cards, variants = _index_snapshot(
                        db,
                        root,
                        expected,
                        project_root=project_root,
                        canonical=canonical,
                        source_items=source_items,
                        first_ordinal=count,
                        migrate_tier=migrate_tier,
                        migrated_validator=migrated_validator,
                    )
                    record = {
                        "scope": planned_scopes[position],
                        "source_name_variants": variants,
                    }
                    db.execute(
                        f"INSERT INTO {_BUILD_TABLE} VALUES (?,?)", (position, _json(record))
                    )
                done.append(record)
                count += added
                cards += added_cards
                worked = True
                print(f"색인 {len(done)}/{len(selected)} snapshot, {count:,}항목", flush=True)

            phase = _metadata_value(db, _BUILD_PHASE_KEY)
            if phase == "indexed" and not _search_index_consistent(db, count):
                phase = None  # 이전 형식의 중단으로 비어 있는 검색 표는 다시 만든다.
            if phase is None:
                if out_of_time():
                    return progress("search_index")
                with db:
                    # 검색 표 삭제·생성과 단계 기록을 한 트랜잭션으로 묶는다.
                    # Python sqlite3는 DDL을 자동 트랜잭션에 넣지 않으므로 명시적으로 시작한다.
                    db.execute("BEGIN")
                    supported = _build_search_index(db)
                    phase = "search_index" if supported else "search_index_filled"
                    db.executemany(
                        "INSERT OR REPLACE INTO metadata VALUES (?,?)",
                        [(_BUILD_PHASE_KEY, _json(phase)), (_BUILD_FTS_KEY, _json(0))],
                    )
                worked = True
            if phase == "search_index":
                last_rowid = int(_metadata_value(db, _BUILD_FTS_KEY) or 0)
                while True:
                    if out_of_time():
                        return progress("search_index")
                    rows = db.execute(
                        "SELECT rowid, search_text FROM datasets WHERE rowid > ? "
                        "ORDER BY rowid LIMIT ?",
                        (last_rowid, _FTS_CHUNK_ROWS),
                    ).fetchall()
                    with db:
                        db.execute("BEGIN")
                        # 자동 병합은 한 청크가 큰 segment를 다시 쓰게 만들어 중단 단위를 깨므로
                        # 생성 중에는 끈다. 질의는 여러 segment를 그대로 읽는다.
                        for option, value in (("automerge", 0), ("crisismerge", 64)):
                            db.execute(
                                f"INSERT INTO {FTS_TABLE}({FTS_TABLE}, rank) VALUES (?, ?)",
                                (option, value),
                            )
                        if rows:
                            db.executemany(
                                f"INSERT INTO {FTS_TABLE}(rowid, search_text) VALUES (?,?)", rows
                            )
                            last_rowid = rows[-1][0]
                        db.executemany(
                            "INSERT OR REPLACE INTO metadata VALUES (?,?)",
                            [
                                (_BUILD_FTS_KEY, _json(last_rowid)),
                                *(
                                    []
                                    if rows
                                    else [(_BUILD_PHASE_KEY, _json("search_index_filled"))]
                                ),
                            ],
                        )
                    worked = True
                    if not rows:
                        phase = "search_index_filled"
                        break
            if phase == "search_index_filled":
                if not _search_index_consistent(db, count):
                    raise _invalid()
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
                with db:
                    db.executemany(
                        "INSERT OR REPLACE INTO metadata VALUES (?,?)",
                        [
                            ("status", _json(status)),
                            ("taxonomy", _json(canonical)),
                            ("version", _json(INDEX_VERSION)),
                            (_BUILD_PHASE_KEY, _json("indexed")),
                        ],
                    )
                worked = True
                phase = "indexed"
            if phase == "indexed":
                if out_of_time():
                    return progress("finalize")
                # 생성 계획·완료 기록은 지우지 않고 남겨 어느 시점에 중단돼도 이어서 확인할 수 있게
                # 한다. 이 표와 키는 생성 근거이며 조회에는 쓰지 않는다.
                if not _search_index_consistent(db, count):
                    raise _invalid()
                if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise _invalid()
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO metadata VALUES (?,?)",
                        (_BUILD_PHASE_KEY, _json("verified")),
                    )
                worked = True
                phase = "verified"
            if phase != "verified" or not _search_index_consistent(db, count):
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
            snapshots=len(done),
            inputs=inputs,
            snapshot_scope=[record["scope"] for record in done],
            source_name_variants=[
                variant for record in done for variant in record["source_name_variants"]
            ],
            provider_catalog_coverage="not_assessed",
        )
        if migrate_tier is not None:
            manifest["catalog_migration"] = {"to_schema_version": "0.2.0", "tier": migrate_tier}
        with (output / "manifest.json").open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        (output / _BUILD_LOCK).unlink()
        return manifest
    except sqlite3.IntegrityError as error:
        raise KODFCError("INDEX_CONFLICT: 데이터셋 ID 또는 색인 순서가 중복됩니다.") from error
    except (OSError, sqlite3.Error) as error:
        raise _invalid() from error
    finally:
        if lock >= 0:
            os.close(lock)


def _index_snapshot(
    db: sqlite3.Connection,
    root: Path,
    expected: dict[str, Any],
    *,
    project_root: Path,
    canonical: dict[str, Any],
    source_items: dict[str, dict[str, Any]],
    first_ordinal: int,
    migrate_tier: Tier | None,
    migrated_validator: Draft202012Validator | None,
) -> tuple[int, int, list[dict[str, Any]]]:
    """snapshot 하나를 검증해 넣는다. 호출자의 트랜잭션 안에서 실행한다."""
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
    variants: list[dict[str, Any]] = []
    for source in public["sources"]["sources"]:
        previous = source_items.get(source["id"])
        if previous is None or any(previous[key] != source[key] for key in ("homepage", "kind")):
            raise KODFCError("INDEX_CONFLICT: 현재 등록부와 출처 ID·주소·종류가 다릅니다.")
        if previous["name"] != source["name"]:
            variants.append(
                {
                    "repository_root": root.relative_to(project_root).as_posix(),
                    "source_id": source["id"],
                    "snapshot_name": source["name"],
                    "canonical_name": previous["name"],
                }
            )
    added = 0
    added_cards = 0
    for offset in range(0, expected["shard_count"], 100):
        page = service.search_datasets(offset=offset, limit=100)
        for entry in page["items"]:
            if entry["source"]["id"] != expected["source"]:
                raise _invalid()
            card = service.get_fitness_card(entry["dataset_id"]) if entry.get("card_path") else None
            if migrate_tier is not None and migrated_validator is not None:
                entry, _ = migrate_catalog_entry(entry, tier=migrate_tier)
                if next(migrated_validator.iter_errors(entry), None) is not None:
                    raise KODFCError(
                        "INDEX_MIGRATION_INVALID: 0.2.0으로 바꾼 항목이 스키마 검증을 "
                        f"통과하지 못했습니다: {entry['dataset_id']}"
                    )
            db.execute(
                "INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    entry["dataset_id"],
                    first_ordinal + added,
                    entry["source"]["id"],
                    _json(entry["modalities"]),
                    _json(entry["tasks"]),
                    _json(entry["languages"]),
                    entry["access"]["type"],
                    catalog_search_text(entry).casefold(),
                    _json(entry),
                    _json(card) if card is not None else None,
                ),
            )
            added += 1
            added_cards += card is not None
    if snapshot_scope(root) != expected:
        raise _invalid()
    return added, added_cards, variants


def _metadata_value(db: sqlite3.Connection, key: str) -> Any:
    row = db.execute("SELECT payload FROM metadata WHERE key=?", (key,)).fetchone()
    return None if row is None else json.loads(row[0])


def _build_search_index(db: sqlite3.Connection) -> bool:
    """빈 FTS5 trigram 검색 표를 새로 만든다. 이 SQLite가 지원하지 않으면 False를 준다.

    이전 시도에서 남은 표는 지우고 다시 만든다. 호출자가 트랜잭션을 열고, 내용은
    ``build_index``가 rowid 순서로 나눠 채운다.
    """
    db.execute(f"DROP TABLE IF EXISTS {FTS_TABLE}")
    try:
        db.execute(
            f"CREATE VIRTUAL TABLE {FTS_TABLE} USING fts5(search_text, content='datasets', "
            "content_rowid='rowid', tokenize='trigram case_sensitive 1')"
        )
    except sqlite3.OperationalError:
        return False
    return True


def _search_index_consistent(db: sqlite3.Connection, count: int) -> bool:
    """검색 표가 없거나(미지원) 모든 항목을 담고 있으면 True."""
    if not _has_search_index(db):
        return True
    row = db.execute(f"SELECT count(*) FROM {FTS_TABLE}_docsize").fetchone()
    return bool(row) and row[0] == count


def _has_search_index(db: sqlite3.Connection) -> bool:
    row = db.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (FTS_TABLE,)
    ).fetchone()
    return bool(row and row[0])


@dataclass(frozen=True, slots=True)
class InventoryIndexConfig:
    """색인 위치와 조회 설정.

    ``verification``이 ``"always"``이면 열 때마다 DB 전체의 SHA-256을 manifest와 대조한다.
    ``"cached"``이면 전체 대조에 한 번 성공한 뒤로는 파일의 장치·inode·크기·수정·변경 시각과
    manifest가 그때와 같을 때 전체 대조를 건너뛴다. 수 GB 색인에서 서버 시작 시간을 줄이기
    위한 선택이며, 파일이 바뀌면(변경 시각 포함) 다시 전체를 대조한다.
    """

    index_root: Path
    max_results: int = 50
    verification: str = "always"
    cache_dir: Path | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "index_root", self.index_root.expanduser().resolve())
        if not 1 <= self.max_results <= 100:
            raise ValueError("max_results는 1 이상 100 이하여야 합니다.")
        if self.verification not in INDEX_VERIFICATION_MODES:
            raise ValueError("verification은 always 또는 cached여야 합니다.")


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
            fingerprint, self._identity, trusted, record = _verified_fingerprint(
                config, raw, manifest
            )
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
                self._fts = _has_search_index(db)
                declared_counts = (manifest["records"], manifest["linked_cards"])
                if declared_counts != (
                    self._status["dataset_count"],
                    self._status["valid_card_count"],
                ):
                    raise _invalid()
                # 전체 표를 읽는 대조는 파일이 이전에 검증한 그대로일 때 건너뛴다.
                if not trusted:
                    count = db.execute("SELECT count(*),count(card) FROM datasets").fetchone()
                    if count != declared_counts or not _search_index_consistent(db, count[0]):
                        raise _invalid()
            if record is not None:
                _remember_verification(config, record)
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
        domain: str | None = None,
        status: str | None = None,
        has_card: bool | None = None,
        tier: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> dict[str, Any]:
        limit = validate_search_window(
            query=query, offset=offset, limit=limit, max_results=self.config.max_results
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
        if domain:
            clauses.append(
                "EXISTS (SELECT 1 FROM json_each(json_extract(payload,'$.domains')) WHERE value=?)"
            )
            parameters.append(domain)
        if status:
            clauses.append("json_extract(payload,'$.status')=?")
            parameters.append(status)
        if has_card is not None:
            clauses.append("card IS NOT NULL" if has_card else "card IS NULL")
        if tier:
            clauses.append("json_extract(payload,'$.tier')=?")
            parameters.append(tier)
        if query:
            needle = query.casefold()
            if self._fts and len(needle) >= FTS_MIN_QUERY_CHARS:
                # 따옴표로 묶은 trigram 구문은 instr와 같은 부분 문자열 일치를 색인으로 찾는다.
                clauses.append(
                    f"rowid IN (SELECT rowid FROM {FTS_TABLE} WHERE {FTS_TABLE} MATCH ?)"
                )
                parameters.append('"' + needle.replace('"', '""') + '"')
            else:
                clauses.append("instr(search_text,?)>0")
                parameters.append(needle)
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

    @property
    def max_results(self) -> int:
        return self.config.max_results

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

    def get_schema(self, name: str, version: str | None = None) -> dict[str, Any]:
        if name not in available_schemas():
            raise KODFCError("SCHEMA_NOT_FOUND: 지원하는 스키마 이름을 지정하세요.")
        return copy.deepcopy(load_schema(name, version))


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
    parser.add_argument(
        "--resume",
        action="store_true",
        help="같은 입력·계획으로 중단된 색인을 이어서 만들기(완료 snapshot 지문을 다시 확인)",
    )
    parser.add_argument(
        "--time-budget",
        type=float,
        help="이 초가 지나면 다음 단계를 시작하지 않고 멈춤(--resume으로 이어서 실행)",
    )
    parser.add_argument(
        "--migrate-tier",
        choices=TIERS,
        help="0.1.0 항목을 이 계층의 카탈로그 0.2.0으로 바꿔 색인(원본 snapshot은 그대로)",
    )
    args = parser.parse_args(argv)
    try:
        result = build_index(
            args.project_root,
            args.inventory_report,
            args.output,
            args.source,
            migrate_tier=args.migrate_tier,
            resume=args.resume,
            time_budget_seconds=args.time_budget,
        )
        if result.get("status") == "in_progress":
            print(
                f"색인 진행 중({result['phase']}): {result['snapshots_done']}/"
                f"{result['snapshots_total']} snapshot, {result['records']:,}항목. "
                "같은 인자에 --resume을 붙여 이어서 실행하세요."
            )
            return 0
        print(f"색인 완료: {result['records']:,}항목, {result['snapshots']}개 snapshot")
    except (KODFCError, RuntimeError, ValueError, OSError) as error:
        parser.exit(2, f"오류: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
