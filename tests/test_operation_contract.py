"""기능 문서의 출처 결합과 표시값 보존을 검증한다. 서비스 API는 호출하지 않는다."""

from __future__ import annotations

import json
from typing import Any

import pytest

from kodfc.operation_contract import operation_contract


def inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    entry = {
        "dataset_id": "data-go-kr-1",
        "source": {
            "id": "data-go-kr",
            "source_dataset_id": "1",
            "dataset_url": "https://www.data.go.kr/data/1/openapi.do",
        },
    }
    document = {
        "source_dataset_id": "1",
        "source_url": entry["source"]["dataset_url"],
        "operation_sequence": "42",
        "operation_label": "합성 문서",
        "observed_at": "2026-10-07T00:00:00Z",
        "headings": [
            "합성 기능 설명",
            "요청변수(Request Parameter)",
            "출력결과(Response Element)",
        ],
        "metadata": [{"label": "요청주소", "value": ""}],
        "parameter_tables": [
            {
                "headers": ["항목명(국문)", "항목명(영문)", "항목크기", "항목구분", "항목설명"],
                "rows": [["항목", "field", "100", "필", "합성 항목 설명"]],
            }
            for _ in range(2)
        ],
    }
    card = {
        "dataset_id": entry["dataset_id"],
        "review": {"evidence": [{"id": "doc", "type": "source_documentation"}]},
        "data_profile": {
            "observations": [
                {
                    "name": "official_operation_documentation",
                    "value": json.dumps([document]),
                    "evidence_refs": ["doc"],
                }
            ]
        },
    }
    return entry, card, document


def test_projection_preserves_unknown_address_and_source_displays() -> None:
    entry, card, _ = inputs()
    result = operation_contract(entry, card, "42")
    assert result["request"] == {
        "address_display": "",
        "method": "not_assessed",
        "parameters": [
            {
                "name_ko": "항목",
                "name_en": "field",
                "size_display": "100",
                "requirement_display": "필",
                "description": "합성 항목 설명",
            }
        ],
    }
    assert result["service_execution"] == result["model_execution"] == "not_executed"
    assert result["fitness"] == result["model_input_mapping"] == "not_assessed"


@pytest.mark.parametrize("field", ["source_dataset_id", "source_url"])
def test_foreign_document_identity_is_rejected(field: str) -> None:
    entry, card, doc = inputs()
    doc[field] = "foreign"
    card["data_profile"]["observations"][0]["value"] = json.dumps([doc])
    with pytest.raises(ValueError, match="같은 데이터셋"):
        operation_contract(entry, card, "42")


def test_duplicate_sequence_and_extra_sample_column_are_rejected() -> None:
    entry, card, doc = inputs()
    observation = card["data_profile"]["observations"][0]
    observation["value"] = json.dumps([doc, doc])
    with pytest.raises(ValueError):
        operation_contract(entry, card, "42")
    doc["parameter_tables"][0]["rows"][0].append("sample")
    observation["value"] = json.dumps([doc])
    with pytest.raises(ValueError):
        operation_contract(entry, card, "42")


@pytest.mark.parametrize(
    "payload", ['[{"operation_sequence":"42","operation_sequence":"43"}]', "[NaN]"]
)
def test_ambiguous_or_nonfinite_json_is_rejected(payload: str) -> None:
    entry, card, _ = inputs()
    card["data_profile"]["observations"][0]["value"] = payload
    with pytest.raises(ValueError):
        operation_contract(entry, card, "42")


def test_missing_evidence_or_unknown_operation_is_rejected() -> None:
    entry, card, _ = inputs()
    with pytest.raises(ValueError):
        operation_contract(entry, card, "missing")
    card["review"]["evidence"] = []
    with pytest.raises(ValueError):
        operation_contract(entry, card, "42")


def test_wrong_card_or_unlabeled_table_order_is_rejected() -> None:
    entry, card, doc = inputs()
    card["dataset_id"] = "data-go-kr-other"
    with pytest.raises(ValueError):
        operation_contract(entry, card, "42")
    card["dataset_id"] = entry["dataset_id"]
    doc["headings"].reverse()
    card["data_profile"]["observations"][0]["value"] = json.dumps([doc])
    with pytest.raises(ValueError):
        operation_contract(entry, card, "42")
