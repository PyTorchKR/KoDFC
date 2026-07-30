from __future__ import annotations

from datetime import date
from pathlib import Path

from jsonschema import Draft202012Validator

from kodfc.collector_workflow import collect_from_files
from kodfc.profile_output import build_profile_document
from kodfc.profilers import ProfileConfig, profile_path
from kodfc.schema_store import load_schema

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_collection_example_is_reproducible_and_schema_valid() -> None:
    examples = PROJECT_ROOT / "examples" / "collectors"

    result = collect_from_files(
        examples / "metadata.example.json",
        examples / "mapping.example.yaml",
        collected_at=date(2026, 7, 30),
    )

    assert result.collection.is_success
    assert len(result.entries) == 1
    assert result.entries[0]["dataset_id"] == "community-sample-001"
    assert result.entries[0]["license"]["redistribution"] == "unknown"
    assert result.entries[0]["provenance"]["collected_at"] == "2026-07-30"


def test_profile_example_is_reproducible_redacted_and_schema_valid() -> None:
    examples = PROJECT_ROOT / "examples" / "profiling"
    config = ProfileConfig(
        allowed_root=examples,
        sample_size=10,
        label_column="label",
    )

    first = profile_path(Path("sample.csv"), config=config)
    second = profile_path(Path("sample.csv"), config=config)
    document = build_profile_document(first, config=config)

    assert first.to_dict() == second.to_dict()
    assert first.record_count == 3
    assert first.duplicate_signal.duplicate_record_count == 1
    assert first.label_value_mode == "sha256"
    assert "positive" not in first.to_json()
    assert Draft202012Validator(load_schema("profile-report")).is_valid(document)
