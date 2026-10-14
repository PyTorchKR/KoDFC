from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

import pytest

from kodfc.errors import KODFCError
from kodfc.inventory import DATA_GO_KR_HEADERS, SEOUL_HEADERS, build_inventory
from kodfc.repository import DatasetCatalogService, RepositoryConfig

ROOT = Path(__file__).resolve().parents[1]


def _csv(path: Path, headers: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def _row(key: str = "99999991") -> dict[str, str]:
    return {
        "목록키": key,
        "목록유형": "FILE",
        "목록명": "합성 대기 관측 목록",
        "목록 URL": f"https://www.data.go.kr/data/{key}/fileData.do",
        "수정일": "2026-09-01",
        "제공기관": "합성 기관",
        "이용허락범위": "합성 이용조건: 사람 확인 필요",
        "설명": "DO_NOT_EXPORT_DESCRIPTION",
        "관리부서 전화번호": "DO_NOT_EXPORT_CONTACT",
    }


def test_inventory_shards_are_valid_read_only_repositories(tmp_path: Path) -> None:
    source = tmp_path / "input.csv"
    _csv(source, DATA_GO_KR_HEADERS, [_row(), _row("99999992")])
    output = tmp_path / "preview"
    manifest = build_inventory(
        source,
        output,
        source="data-go-kr",
        collected_at=date(2026, 10, 3),
        expected_rows=2,
        repository_root=ROOT,
        shard_size=1,
    )
    assert manifest["status"] == "complete_for_input_snapshot"
    assert manifest["national_coverage"] == "not_assessed"
    assert manifest["accepted_count"] == 2
    assert len(manifest["shards"]) == 2
    config = json.loads((output / "mcp-host.example.json").read_text())
    assert len(config["mcpServers"]) == 2
    assert all(server["args"][1] == "kodfc.mcp_server" for server in config["mcpServers"].values())
    for shard in manifest["shards"]:
        root = output / shard["repository_root"]
        service = DatasetCatalogService(RepositoryConfig(root))
        result = service.search_datasets(query="대기")
        assert result["total"] == 1
        entry = result["items"][0]
        assert entry["access"]["type"] == "unknown"
        assert entry["license"]["commercial_use"] == "unknown"
        assert entry["status"] == "draft"
        assert "DO_NOT_EXPORT" not in json.dumps(entry)
    with pytest.raises(KODFCError, match="덮어쓰지"):
        build_inventory(
            source,
            output,
            source="data-go-kr",
            collected_at=date(2026, 10, 3),
            expected_rows=2,
            repository_root=ROOT,
        )


@pytest.mark.parametrize("failure", ["count", "duplicate", "url_id", "url_secret", "symlink"])
def test_inventory_rejects_invalid_input(tmp_path: Path, failure: str) -> None:
    source = tmp_path / "input.csv"
    row = _row()
    if failure == "url_id":
        row["목록 URL"] = "https://www.data.go.kr/data/11111111/fileData.do"
    if failure == "url_secret":
        row["목록 URL"] += "?api_key=SYNTHETIC_SECRET"
    rows = [row, row] if failure == "duplicate" else [row]
    _csv(source, DATA_GO_KR_HEADERS, rows)
    if failure == "symlink":
        link = tmp_path / "link.csv"
        link.symlink_to(source)
        source = link
    output = tmp_path / "preview"
    with pytest.raises(KODFCError):
        build_inventory(
            source,
            output,
            source="data-go-kr",
            collected_at=date(2026, 10, 3),
            expected_rows=10 if failure == "count" else len(rows),
            repository_root=ROOT,
        )
    assert not output.exists()


def test_seoul_missing_url_is_quarantined_and_closed_service_is_deprecated(tmp_path: Path) -> None:
    source = tmp_path / "seoul.csv"
    _csv(
        source,
        SEOUL_HEADERS,
        [
            {
                "서비스 ID": "OA-99991",
                "서비스명": "합성 종료 목록",
                "서비스 여부": "서비스 종료",
                "데이터 수정일": "2026-09-01(1회성데이터)",
                "목록 URL": "https://data.seoul.go.kr/dataList/OA-99991/S/1/datasetView.do",
            },
            {"서비스 ID": "OA-99992", "서비스명": "합성 URL 누락", "서비스 여부": "서비스 종료"},
        ],
    )
    output = tmp_path / "preview"
    manifest = build_inventory(
        source,
        output,
        source="seoul-open-data",
        collected_at=date(2026, 10, 3),
        expected_rows=2,
        repository_root=ROOT,
        allow_partial=True,
        source_url="https://data.seoul.go.kr/together/notice/datasetNoticeView.do?seq=synthetic",
    )
    assert manifest["status"] == "partial"
    assert manifest["processed_count"] == 2
    assert manifest["accepted_count"] == manifest["rejected_count"] == 1
    assert manifest["errors"][0]["record_index"] == 2
    service = DatasetCatalogService(RepositoryConfig(output / "part-001"))
    entry = service.search_datasets()["items"][0]
    assert entry["status"] == "deprecated"
    assert entry["metadata"]["updated_at"] == "2026-09-01"


@pytest.mark.parametrize("rejected_first", [False, True])
@pytest.mark.parametrize("accepted_state", ["서비스 중", "서비스 종료"])
def test_seoul_status_comes_from_the_accepted_row(
    tmp_path: Path, rejected_first: bool, accepted_state: str
) -> None:
    accepted = {
        "서비스 ID": "OA-99991",
        "서비스명": "합성 채택 목록",
        "서비스 여부": accepted_state,
        "목록 URL": "https://data.seoul.go.kr/dataList/OA-99991/S/1/datasetView.do",
    }
    rejected = {
        **accepted,
        "서비스명": "합성 격리 목록",
        "서비스 여부": "서비스 종료" if accepted_state == "서비스 중" else "서비스 중",
    }
    if rejected_first:
        rejected["목록 URL"] = ""
    source = tmp_path / "seoul.csv"
    _csv(source, SEOUL_HEADERS, [rejected, accepted] if rejected_first else [accepted, rejected])
    output = tmp_path / "preview"
    manifest = build_inventory(
        source,
        output,
        source="seoul-open-data",
        collected_at=date(2026, 10, 3),
        expected_rows=2,
        repository_root=ROOT,
        allow_partial=True,
        source_url="https://data.seoul.go.kr/together/notice/datasetNoticeView.do?seq=synthetic",
    )
    assert manifest["status"] == "partial"
    assert manifest["accepted_count"] == manifest["rejected_count"] == 1
    assert manifest["errors"][0]["record_index"] == (1 if rejected_first else 2)
    assert manifest["errors"][0]["code"] == (
        "normalization_error" if rejected_first else "duplicate_dataset_id"
    )
    service = DatasetCatalogService(RepositoryConfig(output / "part-001"))
    entry = service.search_datasets()["items"][0]
    assert entry["name"]["ko"] == "합성 채택 목록"
    assert entry["status"] == ("deprecated" if accepted_state == "서비스 종료" else "draft")


@pytest.mark.parametrize("unknown_first", [False, True])
def test_seoul_unknown_state_is_rejected_even_in_duplicate_rows(
    tmp_path: Path, unknown_first: bool
) -> None:
    known = {
        "서비스 ID": "OA-99991",
        "서비스명": "합성 목록",
        "서비스 여부": "서비스 중",
        "목록 URL": "https://data.seoul.go.kr/dataList/OA-99991/S/1/datasetView.do",
    }
    unknown = {**known, "서비스 여부": "알 수 없는 상태"}
    source = tmp_path / "seoul.csv"
    _csv(source, SEOUL_HEADERS, [unknown, known] if unknown_first else [known, unknown])
    output = tmp_path / "preview"
    with pytest.raises(KODFCError, match="서울시 서비스 상태 형식"):
        build_inventory(
            source,
            output,
            source="seoul-open-data",
            collected_at=date(2026, 10, 3),
            expected_rows=2,
            repository_root=ROOT,
            allow_partial=True,
            source_url="https://data.seoul.go.kr/together/notice/datasetNoticeView.do?seq=synthetic",
        )
    assert not output.exists()


def test_busan_bulk_ids_dates_and_unknown_permissions(tmp_path: Path) -> None:
    source = tmp_path / "busan.json"
    rows = [
        {
            "PUBLICDATAPK": "FD_99991",
            "PUBLICDATASJ": "합성 대기 목록",
            "UPDTDT": "20260930",
            "PUBLICDATADC": "DO_NOT_EXPORT_DESCRIPTION",
        },
        {"PUBLICDATAPK": "99999992", "PUBLICDATASJ": "합성 날짜 없음", "UPDTDT": ""},
    ]
    source.write_text(json.dumps({"result": rows}), encoding="utf-8")
    output = tmp_path / "preview"
    manifest = build_inventory(
        source,
        output,
        source="busan-open-data",
        collected_at=date(2026, 10, 3),
        expected_rows=2,
        repository_root=ROOT,
    )
    assert manifest["accepted_count"] == 2
    service = DatasetCatalogService(RepositoryConfig(output / "part-001"))
    entries = service.search_datasets()["items"]
    by_id = {entry["source"]["source_dataset_id"]: entry for entry in entries}
    assert by_id["FD_99991"]["metadata"]["updated_at"] == "2026-09-30"
    assert "updated_at" not in by_id["99999992"].get("metadata", {})
    assert by_id["FD_99991"]["source"]["dataset_url"].endswith("?publicdatapk=FD_99991")
    assert all(entry["license"]["commercial_use"] == "unknown" for entry in entries)
    assert "DO_NOT_EXPORT" not in json.dumps(entries)
    second_output = tmp_path / "second-preview"
    build_inventory(
        source,
        second_output,
        source="busan-open-data",
        collected_at=date(2026, 10, 3),
        expected_rows=2,
        repository_root=ROOT,
    )
    first_names = set(json.loads((output / "mcp-host.example.json").read_text())["mcpServers"])
    second_names = set(
        json.loads((second_output / "mcp-host.example.json").read_text())["mcpServers"]
    )
    assert first_names.isdisjoint(second_names)
    # 일괄 결과도 ID 중복·날짜 형식 변경을 완전한 목록으로 내보내면 안 된다.
    for bad_rows in ([rows[0], rows[0]], [{**rows[0], "UPDTDT": "2026-09-30"}]):
        source.write_text(json.dumps({"result": bad_rows}), encoding="utf-8")
        with pytest.raises(KODFCError):
            build_inventory(
                source,
                tmp_path / "invalid",
                source="busan-open-data",
                collected_at=date(2026, 10, 3),
                expected_rows=len(bad_rows),
                repository_root=ROOT,
            )
        assert not (tmp_path / "invalid").exists()


def test_inventory_reuses_generic_mapping_with_provenance(tmp_path: Path) -> None:
    source = tmp_path / "records.json"
    source.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "id": "synthetic-1",
                        "title": "합성 공개 목록",
                        "url": "https://example.org/data/1",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    mapping = tmp_path / "mapping.yaml"
    mapping.write_text(
        "version: 0.1.0\nformat: json\nsource:\n  id: community\n  name: 합성 목록\n"
        "records_path: items\nfields:\n  source_dataset_id: id\n  name_ko: title\n"
        "  dataset_url: url\n",
        encoding="utf-8",
    )
    output = tmp_path / "preview"
    manifest = build_inventory(
        source,
        output,
        mapping_config=mapping,
        collected_at=date(2026, 10, 3),
        expected_rows=1,
        repository_root=ROOT,
        source_url="https://example.org/catalog",
    )
    assert manifest["source"] == "community"
    assert manifest["source_urls"] == ["https://example.org/catalog"]
    assert manifest["mapping_config"]["normalizer"]["fields"]["name_ko"] == "title"
    service = DatasetCatalogService(RepositoryConfig(output / "part-001"))
    entry = service.search_datasets()["items"][0]
    assert "https://example.org/catalog" in entry["provenance"]["source_urls"]
    assert entry["license"]["redistribution"] == "unknown"
    with pytest.raises(KODFCError, match="하나만"):
        build_inventory(
            source,
            tmp_path / "invalid",
            source="data-go-kr",
            mapping_config=mapping,
            collected_at=date(2026, 10, 3),
            expected_rows=1,
            repository_root=ROOT,
        )
    mapping.write_text(mapping.read_text().replace("id: community", "id: unknown-source"))
    unknown_output = tmp_path / "unknown-source"
    with pytest.raises(KODFCError):
        build_inventory(
            source,
            unknown_output,
            mapping_config=mapping,
            collected_at=date(2026, 10, 3),
            expected_rows=1,
            repository_root=ROOT,
        )
    assert not (unknown_output / "manifest.json").exists()
