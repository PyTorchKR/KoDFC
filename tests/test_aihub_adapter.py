from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import cast

import pytest

from kodfc.cli import main
from kodfc.collector_workflow import collect_aihub_snapshot_from_file
from kodfc.collectors import (
    AIHubOfflineAdapter,
    AIHubSnapshotFormat,
    CollectionErrorCode,
    CollectionResult,
    SourceAdapter,
    collect_catalog_entries,
    create_aihub_normalizer,
)
from kodfc.errors import KODFCError

FIXTURES = Path(__file__).parent / "fixtures" / "aihub"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "collectors"
COLLECTED_AT = date(2026, 7, 31)


def _collect_fixture(
    name: str,
    input_format: AIHubSnapshotFormat,
) -> tuple[AIHubOfflineAdapter, CollectionResult]:
    payload = (FIXTURES / name).read_text(encoding="utf-8")
    adapter = AIHubOfflineAdapter(payload=payload, input_format=input_format)
    return adapter, collect_catalog_entries(
        adapter,
        create_aihub_normalizer(),
        collected_at=COLLECTED_AT,
    )


def test_json_and_csv_fixed_snapshots_have_same_deterministic_output() -> None:
    json_first = collect_aihub_snapshot_from_file(
        FIXTURES / "metadata.synthetic.json",
        input_format="json",
        collected_at=COLLECTED_AT,
    )
    json_second = collect_aihub_snapshot_from_file(
        FIXTURES / "metadata.synthetic.json",
        input_format="json",
        collected_at=COLLECTED_AT,
    )
    csv_result = collect_aihub_snapshot_from_file(
        FIXTURES / "metadata.synthetic.csv",
        input_format="csv",
        collected_at=COLLECTED_AT,
    )

    assert json_first.jsonl == json_second.jsonl == csv_result.jsonl
    assert [entry["dataset_id"] for entry in json_first.entries] == [
        "aihub-999999901",
        "aihub-999999902",
    ]


def test_aihub_defaults_do_not_infer_review_or_usage_rights() -> None:
    adapter, result = _collect_fixture("metadata.synthetic.json", "json")

    assert isinstance(adapter, SourceAdapter)
    assert result.is_success
    assert [entry["access"]["sample_available"] for entry in result.entries] == [
        False,
        None,
    ]
    for entry in result.entries:
        assert entry["status"] == "draft"
        assert entry["access"]["type"] == "unknown"
        assert entry["license"] == {
            "name": None,
            "redistribution": "unknown",
            "commercial_use": "unknown",
            "attribution_required": None,
        }
        assert entry["provenance"]["collected_at"] == "2026-07-31"
        assert "last_verified_at" not in entry["provenance"]


def test_invalid_fixture_isolates_required_field_duplicate_and_provider_url_errors() -> None:
    _, result = _collect_fixture("metadata-invalid.synthetic.json", "json")

    assert result.processed_count == 4
    assert result.accepted_count == 1
    assert [error.code for error in result.errors] == [
        CollectionErrorCode.NORMALIZATION_ERROR,
        CollectionErrorCode.DUPLICATE_DATASET_ID,
        CollectionErrorCode.NORMALIZATION_ERROR,
    ]
    assert result.errors[0].record_index == 2
    assert "name" in result.errors[0].message
    assert result.errors[1].dataset_id == "aihub-999999903"
    assert result.errors[2].record_index == 4
    assert "hostname" in result.errors[2].message


@pytest.mark.parametrize("missing", ["dataSetSn", "dataSetNm", "dataSetUrl"])
def test_aihub_required_fields_are_enforced(missing: str) -> None:
    record = {
        "dataSetSn": "999999910",
        "dataSetNm": "필수 필드 검증용 합성 데이터",
        "dataSetUrl": "https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=999999910",
    }
    del record[missing]
    adapter = AIHubOfflineAdapter(
        payload=json.dumps({"datasets": [record]}, ensure_ascii=False),
        input_format="json",
    )

    result = collect_catalog_entries(
        adapter,
        create_aihub_normalizer(),
        collected_at=COLLECTED_AT,
    )

    assert result.accepted_count == 0
    assert result.errors[0].code == CollectionErrorCode.NORMALIZATION_ERROR


def test_aihub_source_id_must_match_dataset_url_query() -> None:
    adapter = AIHubOfflineAdapter(
        payload=json.dumps(
            {
                "datasets": [
                    {
                        "dataSetSn": "999999910",
                        "dataSetNm": "식별자 불일치 검증용 합성 데이터",
                        "dataSetUrl": (
                            "https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=999999911"
                        ),
                    }
                ]
            },
            ensure_ascii=False,
        ),
        input_format="json",
    )

    result = collect_catalog_entries(
        adapter,
        create_aihub_normalizer(),
        collected_at=COLLECTED_AT,
    )

    assert result.accepted_count == 0
    assert result.errors[0].code == CollectionErrorCode.NORMALIZATION_ERROR
    assert "source_dataset_id" in result.errors[0].message


def test_aihub_workflow_is_all_or_nothing_unless_partial_is_explicit() -> None:
    path = FIXTURES / "metadata-invalid.synthetic.json"

    with pytest.raises(KODFCError, match="COLLECTION_FAILED"):
        collect_aihub_snapshot_from_file(
            path,
            input_format="json",
            collected_at=COLLECTED_AT,
        )

    partial = collect_aihub_snapshot_from_file(
        path,
        input_format="json",
        collected_at=COLLECTED_AT,
        allow_partial=True,
    )
    assert [entry["dataset_id"] for entry in partial.entries] == ["aihub-999999903"]
    assert len(partial.errors) == 3


def test_aihub_adapter_rejects_unknown_format_and_wrong_json_container() -> None:
    with pytest.raises(ValueError, match="json 또는 csv"):
        AIHubOfflineAdapter(
            payload="",
            input_format=cast(AIHubSnapshotFormat, "xml"),
        )

    adapter = AIHubOfflineAdapter(payload="[]", input_format="json")
    result = collect_catalog_entries(
        adapter,
        create_aihub_normalizer(),
        collected_at=COLLECTED_AT,
    )
    assert result.errors[0].code == CollectionErrorCode.ADAPTER_ERROR
    assert result.processed_count == 0


def test_aihub_cli_uses_fixed_format_without_mapping_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(
        [
            "catalog",
            "collect-aihub",
            str(FIXTURES / "metadata.synthetic.json"),
            "--format",
            "json",
            "--collected-at",
            "2026-07-31",
        ]
    )

    output = capsys.readouterr()
    entries = [json.loads(line) for line in output.out.splitlines()]
    assert result == 0
    assert [entry["dataset_id"] for entry in entries] == [
        "aihub-999999901",
        "aihub-999999902",
    ]


def test_aihub_documented_example_is_reproducible() -> None:
    first = collect_aihub_snapshot_from_file(
        EXAMPLES / "aihub-metadata.example.json",
        input_format="json",
        collected_at=COLLECTED_AT,
    )
    second = collect_aihub_snapshot_from_file(
        EXAMPLES / "aihub-metadata.example.json",
        input_format="json",
        collected_at=COLLECTED_AT,
    )

    assert first.jsonl == second.jsonl
    assert first.entries[0]["dataset_id"] == "aihub-999999900"
    assert first.entries[0]["access"]["sample_available"] is None
    assert first.entries[0]["license"]["commercial_use"] == "unknown"
