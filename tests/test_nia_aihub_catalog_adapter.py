from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from kodfc.cli import main
from kodfc.collector_workflow import collect_nia_aihub_catalog_from_file
from kodfc.collectors import (
    NIA_AIHUB_CATALOG_HEADERS,
    NIA_AIHUB_CATALOG_SOURCE_URL,
    CollectionErrorCode,
    NIAAIHubCatalogCsvAdapter,
    SourceAdapter,
    collect_catalog_entries,
    create_nia_aihub_catalog_normalizer,
)
from kodfc.errors import KODFCError

FIXTURES = Path(__file__).parent / "fixtures" / "nia-aihub"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "collectors"
COLLECTED_AT = date(2026, 8, 1)


def test_official_csv_shape_has_deterministic_conservative_output() -> None:
    first = collect_nia_aihub_catalog_from_file(
        FIXTURES / "catalog.synthetic.csv",
        collected_at=COLLECTED_AT,
    )
    second = collect_nia_aihub_catalog_from_file(
        FIXTURES / "catalog.synthetic.csv",
        collected_at=COLLECTED_AT,
    )

    assert first.jsonl == second.jsonl
    assert [entry["dataset_id"] for entry in first.entries] == [
        "aihub-999999920",
        "aihub-999999921",
    ]
    for entry in first.entries:
        assert entry["status"] == "draft"
        assert entry["domains"] == ["other"]
        assert entry["modalities"] == ["other"]
        assert entry["tasks"] == ["other"]
        assert entry["languages"] == ["und"]
        assert entry["access"] == {"type": "unknown", "sample_available": None}
        assert entry["license"] == {
            "name": None,
            "redistribution": "unknown",
            "commercial_use": "unknown",
            "attribution_required": None,
        }
        assert entry["source"]["provider"] is None
        assert entry["provenance"]["source_urls"] == [
            entry["source"]["dataset_url"],
            NIA_AIHUB_CATALOG_SOURCE_URL,
        ]
        assert "last_verified_at" not in entry["provenance"]


def test_adapter_requires_exact_official_header_order_and_accepts_bom() -> None:
    payload = (FIXTURES / "catalog.synthetic.csv").read_text(encoding="utf-8")
    adapter = NIAAIHubCatalogCsvAdapter(payload=f"\ufeff{payload}")
    assert isinstance(adapter, SourceAdapter)
    assert tuple(adapter.records()[0]) == NIA_AIHUB_CATALOG_HEADERS

    wrong_order = payload.replace(
        "구축년도,데이터명,분야,유형,소개,링크",
        "데이터명,구축년도,분야,유형,소개,링크",
        1,
    )
    result = collect_catalog_entries(
        NIAAIHubCatalogCsvAdapter(payload=wrong_order),
        create_nia_aihub_catalog_normalizer(),
        collected_at=COLLECTED_AT,
    )
    assert result.processed_count == 0
    assert result.errors[0].code == CollectionErrorCode.ADAPTER_ERROR
    assert "고정 형식" in result.errors[0].message

    leading_space = payload.replace("구축년도,", " 구축년도,", 1)
    whitespace_result = collect_catalog_entries(
        NIAAIHubCatalogCsvAdapter(payload=leading_space),
        create_nia_aihub_catalog_normalizer(),
        collected_at=COLLECTED_AT,
    )
    assert whitespace_result.errors[0].code == CollectionErrorCode.ADAPTER_ERROR


def test_invalid_rows_are_isolated_without_raw_values() -> None:
    path = FIXTURES / "catalog-invalid.synthetic.csv"
    with pytest.raises(KODFCError, match="COLLECTION_FAILED"):
        collect_nia_aihub_catalog_from_file(path, collected_at=COLLECTED_AT)

    partial = collect_nia_aihub_catalog_from_file(
        path,
        collected_at=COLLECTED_AT,
        allow_partial=True,
    )
    assert [entry["dataset_id"] for entry in partial.entries] == ["aihub-999999930"]
    assert [error.code for error in partial.errors] == [
        CollectionErrorCode.NORMALIZATION_ERROR,
        CollectionErrorCode.DUPLICATE_DATASET_ID,
        CollectionErrorCode.NORMALIZATION_ERROR,
        CollectionErrorCode.NORMALIZATION_ERROR,
    ]
    assert [error.record_index for error in partial.errors] == [2, 3, 4, 5]
    assert all("정상 합성 행" not in error.message for error in partial.errors)


def test_duplicate_query_identifier_is_rejected() -> None:
    payload = (
        "구축년도,데이터명,분야,유형,소개,링크\n"
        "2025,중복 query 합성 행,한국어,텍스트,합성 설명,"
        "https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=1&dataSetSn=2\n"
    )
    result = collect_catalog_entries(
        NIAAIHubCatalogCsvAdapter(payload=payload),
        create_nia_aihub_catalog_normalizer(),
        collected_at=COLLECTED_AT,
    )
    assert result.accepted_count == 0
    assert result.errors[0].code == CollectionErrorCode.NORMALIZATION_ERROR
    assert "정확히 하나" in result.errors[0].message


def test_non_dataset_aihub_path_is_rejected() -> None:
    payload = (
        "구축년도,데이터명,분야,유형,소개,링크\n"
        "2025,잘못된 경로 합성 행,한국어,텍스트,합성 설명,"
        "https://www.aihub.or.kr/other/path?dataSetSn=999999940\n"
    )
    result = collect_catalog_entries(
        NIAAIHubCatalogCsvAdapter(payload=payload),
        create_nia_aihub_catalog_normalizer(),
        collected_at=COLLECTED_AT,
    )
    assert result.accepted_count == 0
    assert result.errors[0].code == CollectionErrorCode.NORMALIZATION_ERROR
    assert "path" in result.errors[0].message


def test_cp949_is_an_explicit_compatibility_option(tmp_path: Path) -> None:
    payload = (FIXTURES / "catalog.synthetic.csv").read_text(encoding="utf-8")
    cp949_path = tmp_path / "catalog-cp949.csv"
    cp949_path.write_bytes(payload.encode("cp949"))

    with pytest.raises(KODFCError, match="UTF-8-SIG"):
        collect_nia_aihub_catalog_from_file(cp949_path, collected_at=COLLECTED_AT)

    result = collect_nia_aihub_catalog_from_file(
        cp949_path,
        collected_at=COLLECTED_AT,
        input_encoding="cp949",
    )
    assert len(result.entries) == 2


def test_cli_and_documented_example_are_reproducible(
    capsys: pytest.CaptureFixture[str],
) -> None:
    example = EXAMPLES / "nia-aihub-catalog.example.csv"
    result = main(
        [
            "catalog",
            "collect-nia-aihub",
            str(example),
            "--collected-at",
            "2026-08-01",
        ]
    )
    output = capsys.readouterr()
    entries = [json.loads(line) for line in output.out.splitlines()]
    assert result == 0
    assert [entry["dataset_id"] for entry in entries] == [
        "aihub-999999920",
        "aihub-999999921",
    ]

    repeated = collect_nia_aihub_catalog_from_file(example, collected_at=COLLECTED_AT)
    assert repeated.jsonl == output.out
