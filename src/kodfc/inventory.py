"""공식 목록 CSV·JSON을 로컬 MCP preview용 카탈로그로 변환한다. 네트워크 없음."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict, dataclass, replace
from datetime import date
from itertools import batched
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from kodfc.cli_parser import KoreanArgumentParser
from kodfc.collector_workflow import (
    load_collection_config,
    serialize_catalog_jsonl,
    write_catalog_jsonl,
)
from kodfc.collectors import (
    CatalogFieldMapping,
    CsvSourceAdapter,
    JsonSourceAdapter,
    MappingNormalizer,
    collect_catalog_entries,
    create_nia_aihub_catalog_normalizer,
)
from kodfc.collectors.models import RawRecord
from kodfc.collectors.nia_aihub_catalog import NIA_AIHUB_CATALOG_HEADERS
from kodfc.collectors.urls import validate_public_url
from kodfc.errors import KODFCError
from kodfc.inventory_manifest import MAX_SHARD_BYTES
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.secure_io import read_repository_file

MAX_INPUT_BYTES = 256 * 1024 * 1024
DATA_GO_KR_URL = "https://www.data.go.kr/data/15062804/fileData.do"
BUSAN_URL = "https://data.busan.go.kr/bdip/opendata/dataSet.do"
DATA_GO_KR_HEADERS = (
    "목록키",
    "목록유형",
    "목록명",
    "파일데이터명",
    "분류체계",
    "제공기관코드",
    "제공기관",
    "관리 부서명",
    "관리부서 전화번호",
    "보유근거",
    "수집방법",
    "업데이트 주기",
    "차기 등록 예정일",
    "매체유형",
    "전체행",
    "확장자(데이터포맷)",
    "키워드",
    "다운로드_활용신청건수",
    "등록일",
    "수정일",
    "데이터 한계",
    "제공형태",
    "설명",
    "기타 유의사항",
    "공간범위",
    "시간범위",
    "비용부과유무",
    "비용부과기준 및 단위",
    "이용허락범위",
    "API 유형",
    "신청가능 트래픽",
    "심의 유형",
    "조회수",
    "목록 URL",
    "국가중점여부",
    "표준데이터여부",
)
SEOUL_HEADERS = (
    "서비스 ID",
    "구분",
    "서비스명",
    "서비스 설명",
    "분류체계",
    "제공부서",
    "서비스 등록일",
    "데이터 수정일",
    "목록 URL",
    "키워드",
    "서비스 여부",
    "총 이용건수",
)


@dataclass(frozen=True)
class _InventoryRows:
    source_id: str
    items: tuple[RawRecord, ...]

    def records(self) -> tuple[RawRecord, ...]:
        return self.items


def _normalizer(source: str, source_url: str | None) -> tuple[MappingNormalizer, tuple[str, ...]]:
    if source == "nia-aihub":
        normalizer = create_nia_aihub_catalog_normalizer()
        # 소개문은 원본에 보존한다. preview에는 식별·탐색용 필드만 전달한다.
        return replace(normalizer, fields=replace(normalizer.fields, description_ko=None)), (
            NIA_AIHUB_CATALOG_HEADERS
        )
    if source == "data-go-kr":
        return MappingNormalizer(
            source_id=source,
            source_name="공공데이터포털",
            fields=CatalogFieldMapping(
                dataset_url="목록 URL",
                source_dataset_id="목록키",
                name_ko="목록명",
                provider="제공기관",
                updated_at="수정일",
                license_name="이용허락범위",
            ),
            required_source_dataset_id=True,
            allowed_dataset_hosts=("www.data.go.kr", "data.go.kr"),
            provenance_source_urls=(DATA_GO_KR_URL,),
        ), DATA_GO_KR_HEADERS
    if source == "seoul-open-data":
        if source_url is None:
            raise KODFCError("서울시 목록은 --source-url에 공식 월간 공지 URL이 필요합니다.")
        validate_public_url(source_url, field="source_url")
        if urlsplit(source_url).hostname != "data.seoul.go.kr":
            raise KODFCError("서울시 목록 출처는 data.seoul.go.kr이어야 합니다.")
        return MappingNormalizer(
            source_id=source,
            source_name="서울 열린데이터광장",
            fields=CatalogFieldMapping(
                dataset_url="목록 URL",
                source_dataset_id="서비스 ID",
                name_ko="서비스명",
                provider="제공부서",
                updated_at="데이터 수정일",
            ),
            required_source_dataset_id=True,
            allowed_dataset_hosts=("data.seoul.go.kr",),
            provenance_source_urls=(source_url,),
        ), SEOUL_HEADERS
    if source == "busan-open-data":
        return MappingNormalizer(
            source_id=source,
            source_name="부산 Big-데이터웨이브",
            fields=CatalogFieldMapping(
                dataset_url="dataset_url",
                source_dataset_id="PUBLICDATAPK",
                name_ko="PUBLICDATASJ",
                provider="INSTTNM",
                updated_at="UPDTDT",
            ),
            required_source_dataset_id=True,
            allowed_dataset_hosts=("data.busan.go.kr",),
            allowed_dataset_paths=("/bdip/opendata/detail.do",),
            dataset_url_id_query_key="publicdatapk",
            provenance_source_urls=(BUSAN_URL,),
        ), ()
    raise KODFCError("지원하지 않는 목록 출처입니다.")


def _read(path: Path, max_bytes: int) -> bytes:
    _, content, error = read_repository_file(path.parent, (path.name,), max_bytes=max_bytes)
    if error or content is None:
        raise KODFCError(error or "입력 파일을 찾을 수 없습니다.")
    return content


def build_inventory(
    input_path: Path,
    output: Path,
    *,
    source: str | None = None,
    collected_at: date,
    expected_rows: int,
    repository_root: Path,
    source_url: str | None = None,
    shard_size: int = 20_000,
    allow_partial: bool = False,
    mapping_config: Path | None = None,
) -> dict[str, Any]:
    """원본 수·오류·해시와 함께 새 로컬 preview 디렉터리를 생성한다.

    기존 출력과 공개 카탈로그를 덮어쓰지 않는다. manifest.json이 없는 출력은 미완성이다.
    expected_rows는 해당 입력 snapshot의 검증된 행 수이며 제공처 전체 데이터셋 수가 아니다.
    """
    if expected_rows < 1 or not 1 <= shard_size <= 20_000:
        raise KODFCError("예상 행 수는 양수, shard_size는 1~20000이어야 합니다.")
    if output.exists() or output.is_symlink():
        raise KODFCError("기존 출력 디렉터리를 덮어쓰지 않습니다.")
    if (source is None) == (mapping_config is None):
        raise KODFCError("source 또는 mapping_config 중 하나만 지정해야 합니다.")
    headers: tuple[str, ...] | None
    if mapping_config is not None:
        config = load_collection_config(mapping_config)
        normalizer = config.normalizer
        if source_url is not None:
            validate_public_url(source_url, field="source_url")
            normalizer = replace(normalizer, provenance_source_urls=(source_url,))
        input_format, records_path, delimiter = (
            config.input_format,
            config.records_path,
            config.delimiter,
        )
        headers = None
    else:
        assert source is not None
        normalizer, headers = _normalizer(source, source_url)
        input_format = "json" if source == "busan-open-data" else "csv"
        records_path = "result" if source == "busan-open-data" else None
        delimiter = ","
    raw = _read(input_path, MAX_INPUT_BYTES)
    fingerprint = hashlib.sha256(raw).hexdigest()
    # ponytail: 최대 256MiB를 메모리에서 처리한다. 더 큰 목록은 스트리밍 adapter로 전환한다.
    adapter: CsvSourceAdapter | JsonSourceAdapter
    if input_format == "json":
        adapter = JsonSourceAdapter(
            source_id=normalizer.source_id,
            payload=raw.decode("utf-8-sig"),
            records_path=records_path,
            max_payload_bytes=MAX_INPUT_BYTES,
        )
    else:
        adapter = CsvSourceAdapter(
            source_id=normalizer.source_id,
            payload=raw.decode("utf-8-sig"),
            expected_headers=headers,
            delimiter=delimiter,
            max_payload_bytes=MAX_INPUT_BYTES,
        )
    del raw
    records = adapter.records()
    if len(records) != expected_rows:
        raise KODFCError(
            "입력 snapshot의 예상 행 수와 실제 행 수가 다릅니다. 결과를 만들지 않습니다."
        )
    if source == "data-go-kr":
        paths = {"FILE": "fileData", "API": "openapi", "STD": "standard"}
        for row in records:
            kind, key = row.get("목록유형"), row.get("목록키")
            expected_path = f"/data/{key}/{paths.get(str(kind))}.do"
            if kind not in paths or urlsplit(str(row.get("목록 URL"))).path != expected_path:
                raise KODFCError("공공데이터포털 목록유형·식별자·URL이 일치하지 않습니다.")
    if source == "seoul-open-data":
        records = tuple(
            {
                **row,
                "데이터 수정일": value.removesuffix("(1회성데이터)")
                if isinstance(value := row.get("데이터 수정일"), str)
                else value,
            }
            for row in records
        )
    if source == "busan-open-data":
        # 공식 목록 화면의 doDetail(publicdatapk) URL 규칙. 빈 날짜는 미확인으로 남긴다.
        busan_records: list[RawRecord] = []
        for row in records:
            updated = row.get("UPDTDT")
            if updated not in (None, "") and (
                not isinstance(updated, str)
                or not updated.isascii()
                or not updated.isdigit()
                or len(updated) != 8
            ):
                raise KODFCError("부산 목록 수정일은 YYYYMMDD 또는 빈 값이어야 합니다.")
            busan_records.append(
                {
                    **row,
                    "dataset_url": "https://data.busan.go.kr/bdip/opendata/detail.do?"
                    + urlencode({"publicdatapk": row.get("PUBLICDATAPK")}),
                    "UPDTDT": date.fromisoformat(str(updated)).isoformat() if updated else None,
                }
            )
        records = tuple(busan_records)
    result = collect_catalog_entries(
        _InventoryRows(normalizer.source_id, records),
        normalizer,
        collected_at=collected_at,
    )
    if result.errors and not allow_partial:
        raise KODFCError(
            f"정규화 오류 {len(result.errors)}건: --allow-partial로 격리할 수 있습니다."
        )
    if not result.entries:
        raise KODFCError("정상 항목이 없어 preview를 생성하지 않습니다.")
    if source == "seoul-open-data":
        if any(row["서비스 여부"] not in {"서비스 중", "서비스 종료"} for row in records):
            raise KODFCError("서울시 서비스 상태 형식이 변경되었습니다.")
        rejected_indexes = {error.record_index for error in result.errors}
        accepted_rows = (
            row for index, row in enumerate(records, start=1) if index not in rejected_indexes
        )
        for entry, row in zip(result.entries, accepted_rows, strict=True):
            if row["서비스 여부"] == "서비스 종료":
                entry["status"] = "deprecated"
    del records, adapter
    metadata = {
        name: _read(repository_root / "catalog" / name, 4 * 1024 * 1024)
        for name in ("sources.yaml", "taxonomy.yaml")
    }
    output.mkdir()  # 배타적 생성: 입력·기존 카탈로그는 수정하지 않는다.
    shards = []
    for index, entries in enumerate(batched(result.entries, shard_size), start=1):
        content = serialize_catalog_jsonl(entries)
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_SHARD_BYTES:
            raise KODFCError("출력 크기 한도 초과: 더 작은 --shard-size로 새 출력에 재실행하세요.")
        root = output / f"part-{index:03d}"
        (root / "catalog").mkdir(parents=True)
        (root / "cards").mkdir()
        for name, value in metadata.items():
            (root / "catalog" / name).write_bytes(value)
        write_catalog_jsonl(root / "catalog" / "datasets.jsonl", content)
        if not DatasetCatalogService(RepositoryConfig(root)).get_catalog_status()["is_valid"]:
            raise KODFCError("출력 카탈로그의 제공처·분류 참조 검증에 실패했습니다.")
        shards.append(
            {
                "repository_root": root.name,
                "count": len(entries),
                "bytes": len(encoded),
                "sha256": hashlib.sha256(encoded).hexdigest(),
            }
        )
    manifest = {
        "format_version": "0.1.0",
        "source": normalizer.source_id,
        "collected_at": collected_at.isoformat(),
        "source_urls": list(normalizer.provenance_source_urls),
        "input_sha256": fingerprint,
        "expected_rows": expected_rows,
        "processed_count": result.processed_count,
        "accepted_count": result.accepted_count,
        "rejected_count": result.rejected_count,
        "status": "partial" if result.errors else "complete_for_input_snapshot",
        "national_coverage": "not_assessed",
        "raw_dataset_downloaded": False,
        "review_status": "not_reviewed",
        "shards": shards,
        "errors": [asdict(error) for error in result.errors],
    }
    if mapping_config is not None:
        # 파싱에 실제 사용한 설정을 보존한다. 이후 YAML 편집과 무관하게 매핑을 확인할 수 있다.
        manifest["mapping_config"] = {
            "input_format": input_format,
            "records_path": records_path,
            "delimiter": delimiter,
            "normalizer": asdict(normalizer),
        }
    # 같은 제공처의 증분 snapshot을 함께 연결해도 호스트 설정 이름이 충돌하지 않게 한다.
    snapshot_key = hashlib.sha256(str(output.resolve()).encode()).hexdigest()[:12]
    host_config = {
        "mcpServers": {
            f"kodfc-{normalizer.source_id}-{snapshot_key}-{shard['repository_root']}": {
                "command": sys.executable,
                "args": [
                    "-m",
                    "kodfc.mcp_server",
                    "--repository-root",
                    str((output / str(shard["repository_root"])).resolve()),
                ],
            }
            for shard in shards
        }
    }
    (output / "mcp-host.example.json").write_text(
        json.dumps(host_config, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = KoreanArgumentParser(description=__doc__)
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--source",
        choices=["nia-aihub", "data-go-kr", "seoul-open-data", "busan-open-data"],
    )
    source_group.add_argument("--mapping-config", type=Path)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--collected-at", type=date.fromisoformat, required=True)
    parser.add_argument("--expected-rows", type=int, required=True)
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    parser.add_argument("--source-url")
    parser.add_argument("--shard-size", type=int, default=20_000)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    try:
        manifest = build_inventory(
            args.input,
            args.output,
            source=args.source,
            collected_at=args.collected_at,
            expected_rows=args.expected_rows,
            repository_root=args.repository_root,
            source_url=args.source_url,
            shard_size=args.shard_size,
            allow_partial=args.allow_partial,
            mapping_config=args.mapping_config,
        )
    except (KODFCError, ValueError, OSError) as error:
        parser.exit(2, f"오류: {error}\n")
    print(
        f"목록 처리 {manifest['processed_count']}건, 정상 {manifest['accepted_count']}건, "
        f"격리 {manifest['rejected_count']}건; {manifest['status']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
