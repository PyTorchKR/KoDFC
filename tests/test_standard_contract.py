"""문서의 출처·입출력 구역 검사와 표시값 보존을 검증한다."""

from __future__ import annotations

import json
from typing import Any

import pytest

from kodfc.standard_contract import standard_contract


def inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    entry = {
        "dataset_id": "data-go-kr-1",
        "source": {
            "source_dataset_id": "1",
            "dataset_url": "https://www.data.go.kr/data/1/standard.do",
        },
    }
    document = {
        "dataset_id": entry["dataset_id"],
        "source_dataset_id": "1",
        "source_url": entry["source"]["dataset_url"],
        "title": "합성 표준",
        "observed_at": "2026-10-09T00:00:00Z",
        "request_address_display": "",
        "parameter_tables": [
            {
                "headers": ["항목명(국문)", "항목설명"],
                "section_headings": [heading],
                "discarded_headers": ["샘플데이터"],
                "rows": [{"item_display": "FIELD_CODE", "description": "합성 설명"}],
            }
            for heading in ["요청변수(Request Parameter)", "출력결과(Response Element)"]
        ],
    }
    card = {
        "dataset_id": entry["dataset_id"],
        "review": {"evidence": [{"id": "standard-doc"}]},
        "data_profile": {
            "observations": [
                {
                    "name": "official_standard_parameter_documentation",
                    "value": json.dumps(document),
                    "evidence_refs": ["standard-doc"],
                }
            ]
        },
    }
    return entry, card, document


def test_source_heading_does_not_override_item_display_or_infer_types() -> None:
    entry, card, _ = inputs()
    result = standard_contract(entry, card)
    assert result["item_column_label"] == "항목명(국문)"
    assert result["request"] == {
        "address_display": "",
        "method": "not_assessed",
        "parameters": [{"item_display": "FIELD_CODE", "description": "합성 설명"}],
    }
    assert result["fitness"] == result["model_input_mapping"] == "not_assessed"
    assert result["service_execution"] == result["model_execution"] == "not_executed"


@pytest.mark.parametrize("field", ["source_dataset_id", "source_url"])
def test_foreign_document_identity_is_rejected(field: str) -> None:
    entry, card, document = inputs()
    document[field] = "foreign"
    card["data_profile"]["observations"][0]["value"] = json.dumps(document)
    with pytest.raises(ValueError, match="같은 데이터셋"):
        standard_contract(entry, card)


def test_sample_values_and_reversed_sections_are_rejected() -> None:
    entry, card, document = inputs()
    observation = card["data_profile"]["observations"][0]
    document["parameter_tables"].reverse()
    observation["value"] = json.dumps(document)
    with pytest.raises(ValueError):
        standard_contract(entry, card)
    document["parameter_tables"].reverse()
    document["parameter_tables"][0]["rows"][0]["sample"] = "synthetic"
    observation["value"] = json.dumps(document)
    with pytest.raises(ValueError):
        standard_contract(entry, card)


def test_missing_evidence_and_wrong_card_are_rejected() -> None:
    entry, card, _ = inputs()
    card["dataset_id"] = "other"
    with pytest.raises(ValueError):
        standard_contract(entry, card)
    card["dataset_id"] = entry["dataset_id"]
    card["review"]["evidence"] = []
    with pytest.raises(ValueError):
        standard_contract(entry, card)


@pytest.mark.parametrize("payload", ["NaN", '{"dataset_id":"a","dataset_id":"b"}'])
def test_nonfinite_or_ambiguous_json_is_rejected(payload: str) -> None:
    entry, card, _ = inputs()
    card["data_profile"]["observations"][0]["value"] = payload
    with pytest.raises(ValueError):
        standard_contract(entry, card)
