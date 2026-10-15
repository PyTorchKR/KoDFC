from __future__ import annotations

import copy
import json
import runpy
from pathlib import Path

import pytest

poc = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/poc_model_metadata_agent.py")
)


def fixture_entries():
    """공급처 콘텐츠를 포함하지 않는 최소 합성 메타데이터."""
    entries = []
    for kind, source in [("model", "aida-model-metadata"), ("data", "kisti-aida")]:
        service = {
            "id": kind,
            "kind": kind,
            "service_id": kind + "-service",
            "title": kind,
            "url": "https://example.org/" + kind,
            "document": {"sha256": "a" * 64},
            "metadata_fields": [{"id": "Dataset", "value": "data 자료를 사용했다."}],
        }
        payload = {
            "metadata_only": True,
            "record_kind": "public_model_metadata"
            if kind == "model"
            else "public_dataset_metadata",
            "service": service,
            "model_dataset_candidates": [],
        }
        entries.append(
            {
                "dataset_id": source + "-" + kind,
                "name": {"ko": kind},
                "source": {"id": source, "source_dataset_id": kind, "dataset_url": service["url"]},
                "payload": payload,
            }
        )
    candidate = {
        "model_listing_id": "model",
        "model_service_id": "model-service",
        "dataset_listing_id": "data",
        "dataset_service_id": "data-service",
        "target_catalog_dataset_id": "kisti-aida-data",
        "target_source_id": "kisti-aida",
        "dataset_URL": "https://example.org/data",
        "dataset_title": "data",
        "field_id": "Dataset",
        "source_statement": "data 자료를 사용했다.",
        "evidence_document": {"sha256": "a" * 64},
        "relation": "exact_catalog_title_mentioned_in_model_metadata",
        "identity_or_training_version_verified": False,
        "executable_binding_verified": False,
    }
    entries[0]["payload"]["model_dataset_candidates"] = [candidate]
    return entries, candidate


def serialize(entries):
    result = copy.deepcopy(entries)
    for entry in result:
        entry["description"] = {"ko": "설명\n" + json.dumps(entry.pop("payload"))}
    return result


def test_reference_verification_keeps_execution_and_version_unassessed():
    entries, candidate = fixture_entries()
    model, data = serialize(entries)
    result = poc["verify_reference"](model, candidate, data)
    assert result["candidate_metadata_reference_verified"] is True
    assert result["input_version_match"] == result["model_input_mapping"] == "not_assessed"
    assert result["candidate"]["identity_or_training_version_verified"] is False
    assert result["usage_permission"] == "not_assessed"


@pytest.mark.parametrize(
    "field",
    [
        "model_listing_id",
        "model_service_id",
        "dataset_listing_id",
        "dataset_service_id",
        "target_catalog_dataset_id",
        "target_source_id",
        "dataset_URL",
        "dataset_title",
        "field_id",
        "source_statement",
        "evidence_document",
        "relation",
        "identity_or_training_version_verified",
        "executable_binding_verified",
    ],
)
def test_inconsistent_embedded_candidate_is_rejected(field):
    entries, candidate = fixture_entries()
    candidate[field] = "wrong"
    model, data = serialize(entries)
    with pytest.raises(ValueError, match="참조 후보"):
        poc["verify_reference"](model, candidate, data)


@pytest.mark.parametrize("change", ["source", "native", "id", "URL", "title", "duplicate_field"])
def test_mismatched_catalog_identity_is_rejected(change):
    entries, _ = fixture_entries()
    entry = entries[0]
    if change in {"source", "native", "URL"}:
        key = {"source": "id", "native": "source_dataset_id", "URL": "dataset_url"}[change]
        entry["source"][key] = "wrong"
    elif change == "id":
        entry["dataset_id"] = "wrong"
    elif change == "title":
        entry["name"]["ko"] = "wrong"
    else:
        entry["payload"]["service"]["metadata_fields"] *= 2
    with pytest.raises(ValueError, match="식별자"):
        poc["metadata"](serialize(entries)[0], "model")


@pytest.mark.parametrize("description", ["no JSON", "설명\n{}", "설명\nNaN", '설명\n{"a":1,"a":2}'])
def test_invalid_or_ambiguous_payload_is_rejected(description):
    entries, _ = fixture_entries()
    model = serialize(entries)[0]
    model["description"]["ko"] = description
    with pytest.raises(ValueError, match="식별자"):
        poc["metadata"](model, "model")


def test_unlisted_candidate_and_nonmatching_title_are_rejected():
    entries, candidate = fixture_entries()
    entries[0]["payload"]["model_dataset_candidates"] = []
    with pytest.raises(ValueError, match="참조 후보"):
        poc["verify_reference"](*[serialize(entries)[0], candidate, serialize(entries)[1]])
    entries, candidate = fixture_entries()
    candidate["source_statement"] = "해당 자료의 이름은 명시하지 않았다."
    entries[0]["payload"]["service"]["metadata_fields"][0]["value"] = candidate["source_statement"]
    model, data = serialize(entries)
    with pytest.raises(ValueError, match="참조 후보"):
        poc["verify_reference"](model, candidate, data)


def test_catalog_v02_provider_metadata_gives_same_verification():
    entries, candidate = fixture_entries()
    legacy = poc["verify_reference"](*serialize(entries)[:1], candidate, serialize(entries)[1])
    structured = copy.deepcopy(entries)
    for entry in structured:
        entry["description"] = {"ko": "설명"}
        entry["provider_metadata"] = entry.pop("payload")
        entry["schema_version"] = "0.2.0"
        entry["tier"] = "inventory"
    model, data = structured
    assert poc["verify_reference"](model, candidate, data) == legacy
