from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pytest

import kodfc.collector_workflow as collector_workflow
from kodfc.collector_workflow import (
    MAX_LOCAL_FILE_BYTES,
    collect_from_files,
    load_collection_config,
    write_catalog_jsonl,
)
from kodfc.collectors import CollectionErrorCode
from kodfc.errors import KODFCError
from kodfc.validation import validate_catalog_file


@pytest.fixture
def mapping_config(tmp_path: Path) -> Path:
    path = tmp_path / "mapping.yaml"
    path.write_text(
        """
version: 0.1.0
format: json
source:
  id: community
  name: 커뮤니티 예시
records_path: response.datasets
fields:
  dataset_url: url
  source_dataset_id: id
  name_ko: title
  description_ko: description
  sample_available: sample
  sample_count: count
defaults:
  domains: [general]
  modalities: [text]
  tasks: [classification]
  languages: [ko]
  access_type: open
  redistribution: unknown
  commercial_use: unknown
  status: indexed
""".lstrip(),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def metadata_input(tmp_path: Path) -> Path:
    path = tmp_path / "metadata.json"
    path.write_text(
        json.dumps(
            {
                "response": {
                    "datasets": [
                        {
                            "id": "DATA-1",
                            "title": "첫 번째 데이터셋",
                            "description": "공개 메타데이터",
                            "url": "https://example.com/datasets/1",
                            "sample": True,
                            "count": 100,
                        }
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return path


def test_json_workflow_is_deterministic_and_writes_valid_jsonl(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    first = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    second = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    output = tmp_path / "collected.jsonl"
    write_catalog_jsonl(output, first.jsonl)

    assert first.jsonl == second.jsonl
    assert first.entries == second.entries
    assert first.jsonl.endswith("\n")
    assert validate_catalog_file(output).is_valid
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["schema_version"] == "0.1.0"
    assert document["status"] == "indexed"
    assert document["provenance"]["collected_at"] == "2026-08-03"
    assert "last_verified_at" not in document["provenance"]


def test_csv_workflow_uses_explicit_mapping(tmp_path: Path) -> None:
    config = tmp_path / "csv-mapping.yaml"
    config.write_text(
        """
version: 0.1.0
format: csv
delimiter: ";"
list_separator: "|"
source:
  id: data-go-kr
  name: 공공데이터포털
fields:
  dataset_url: link
  source_dataset_id: dataset_no
  name_ko: title
  domains: domains
  modalities: modalities
  tasks: tasks
  languages: languages
defaults:
  access_type: unknown
""".lstrip(),
        encoding="utf-8",
    )
    metadata = tmp_path / "metadata.csv"
    metadata.write_text(
        "dataset_no;title;link;domains;modalities;tasks;languages\n"
        "10;CSV 데이터셋;https://example.com/10;general|education;text;"
        "classification|retrieval;ko\n",
        encoding="utf-8",
    )

    result = collect_from_files(
        metadata,
        config,
        collected_at=date(2026, 8, 4),
    )

    assert len(result.entries) == 1
    assert result.entries[0]["source"]["id"] == "data-go-kr"
    assert result.entries[0]["tasks"] == ["classification", "retrieval"]
    assert result.entries[0]["access"]["sample_available"] is None
    assert result.entries[0]["status"] == "draft"
    assert "last_verified_at" not in result.entries[0]["provenance"]


def test_failure_is_all_or_nothing_and_does_not_expose_record(
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    secret = "TOP_SECRET_RECORD_VALUE"
    metadata = tmp_path / "partial.json"
    metadata.write_text(
        json.dumps(
            {
                "response": {
                    "datasets": [
                        {
                            "id": "bad",
                            "title": "",
                            "url": "https://example.com/bad",
                            "description": secret,
                        },
                        {
                            "id": "good",
                            "title": "정상 데이터셋",
                            "url": "https://example.com/good",
                        },
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    with pytest.raises(KODFCError, match="COLLECTION_FAILED") as captured:
        collect_from_files(
            metadata,
            mapping_config,
            collected_at=date(2026, 8, 3),
        )

    assert secret not in str(captured.value)


def test_allow_partial_returns_only_valid_records(
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    metadata = tmp_path / "partial.json"
    metadata.write_text(
        json.dumps(
            {
                "response": {
                    "datasets": [
                        {"id": "bad", "title": "", "url": "https://example.com/bad"},
                        {
                            "id": "good",
                            "title": "정상 데이터셋",
                            "url": "https://example.com/good",
                        },
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = collect_from_files(
        metadata,
        mapping_config,
        collected_at=date(2026, 8, 3),
        allow_partial=True,
    )

    assert len(result.entries) == 1
    assert len(result.errors) == 1
    assert result.errors[0].code is CollectionErrorCode.NORMALIZATION_ERROR
    assert "정상 데이터셋" in result.jsonl


def test_empty_collection_is_rejected(
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    metadata = tmp_path / "empty.json"
    metadata.write_text('{"response":{"datasets":[]}}', encoding="utf-8")

    with pytest.raises(KODFCError, match="COLLECTION_EMPTY"):
        collect_from_files(
            metadata,
            mapping_config,
            collected_at=date(2026, 8, 3),
        )


def test_existing_catalog_rejects_duplicate_and_keeps_new_record(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    initial = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    existing = tmp_path / "existing.jsonl"
    write_catalog_jsonl(existing, initial.jsonl)
    metadata_input.write_text(
        json.dumps(
            {
                "response": {
                    "datasets": [
                        {
                            "id": "DATA-1",
                            "title": "중복 데이터셋",
                            "url": "https://example.com/datasets/1",
                        },
                        {
                            "id": "DATA-2",
                            "title": "신규 데이터셋",
                            "url": "https://example.com/datasets/2",
                        },
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
        existing_catalog_path=existing,
        allow_partial=True,
    )

    assert len(result.entries) == 1
    assert result.entries[0]["source"]["source_dataset_id"] == "DATA-2"
    assert result.errors[0].code is CollectionErrorCode.DUPLICATE_DATASET_ID


@pytest.mark.parametrize("target_name", ["input", "config", "existing"])
def test_symlink_input_files_are_rejected(
    target_name: str,
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    initial = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    existing = tmp_path / "existing.jsonl"
    write_catalog_jsonl(existing, initial.jsonl)
    original = {
        "input": metadata_input,
        "config": mapping_config,
        "existing": existing,
    }[target_name]
    link = tmp_path / f"{target_name}-link{original.suffix}"
    link.symlink_to(original)

    with pytest.raises(KODFCError, match="symlink"):
        collect_from_files(
            link if target_name == "input" else metadata_input,
            link if target_name == "config" else mapping_config,
            collected_at=date(2026, 8, 3),
            existing_catalog_path=link if target_name == "existing" else existing,
        )


@pytest.mark.parametrize("target_name", ["input", "config"])
def test_oversized_input_files_are_rejected_before_read(
    target_name: str,
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    oversized = tmp_path / f"oversized-{target_name}"
    with oversized.open("wb") as handle:
        handle.truncate(MAX_LOCAL_FILE_BYTES + 1)

    with pytest.raises(KODFCError, match="TOO_LARGE"):
        collect_from_files(
            oversized if target_name == "input" else metadata_input,
            oversized if target_name == "config" else mapping_config,
            collected_at=date(2026, 8, 3),
        )


@pytest.mark.parametrize("target_name", ["input", "config"])
def test_non_utf8_input_files_are_rejected(
    target_name: str,
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    invalid = tmp_path / f"invalid-{target_name}"
    invalid.write_bytes(b"\xff\xfe\x00")

    with pytest.raises(KODFCError, match="UTF-8"):
        collect_from_files(
            invalid if target_name == "input" else metadata_input,
            invalid if target_name == "config" else mapping_config,
            collected_at=date(2026, 8, 3),
        )


def test_output_refuses_overwrite_and_preserves_original(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    output = tmp_path / "result.jsonl"
    write_catalog_jsonl(output, result.jsonl)
    original = output.read_bytes()

    with pytest.raises(KODFCError, match="OUTPUT_EXISTS"):
        write_catalog_jsonl(output, result.jsonl)

    assert output.read_bytes() == original
    assert not list(tmp_path.glob(".result.jsonl.*.tmp"))


def test_output_symlink_is_refused_and_target_is_preserved(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    victim = tmp_path / "victim.jsonl"
    victim.write_text("KEEP", encoding="utf-8")
    output = tmp_path / "result.jsonl"
    output.symlink_to(victim)

    with pytest.raises(KODFCError, match="OUTPUT_EXISTS"):
        write_catalog_jsonl(output, result.jsonl)

    assert output.is_symlink()
    assert victim.read_text(encoding="utf-8") == "KEEP"


def test_dangling_output_symlink_is_refused(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    missing = tmp_path / "missing.jsonl"
    output = tmp_path / "result.jsonl"
    output.symlink_to(missing)

    with pytest.raises(KODFCError, match="OUTPUT_EXISTS"):
        write_catalog_jsonl(output, result.jsonl)

    assert output.is_symlink()
    assert not missing.exists()


def test_output_parent_symlink_is_rejected(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    real_parent = tmp_path / "real-parent"
    real_parent.mkdir()
    parent_link = tmp_path / "parent-link"
    parent_link.symlink_to(real_parent, target_is_directory=True)

    with pytest.raises(KODFCError, match="OUTPUT_INVALID"):
        write_catalog_jsonl(parent_link / "result.jsonl", result.jsonl)

    assert not (real_parent / "result.jsonl").exists()


def test_output_fails_closed_without_directory_fd_support(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    output = tmp_path / "result.jsonl"
    monkeypatch.setattr(collector_workflow.os, "supports_dir_fd", set())

    with pytest.raises(KODFCError, match="지원하지 않는 환경"):
        write_catalog_jsonl(output, result.jsonl)

    assert not output.exists()


def test_output_parent_replacement_cannot_substitute_published_content(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    parent = tmp_path / "parent"
    moved_parent = tmp_path / "original-parent"
    attacker_parent = tmp_path / "attacker-parent"
    parent.mkdir()
    attacker_parent.mkdir()
    output = parent / "result.jsonl"
    original_create = collector_workflow._create_temporary_file

    def replace_parent(directory_descriptor: int) -> tuple[int, str]:
        descriptor, temporary_name = original_create(directory_descriptor)
        parent.rename(moved_parent)
        parent.symlink_to(attacker_parent, target_is_directory=True)
        (attacker_parent / temporary_name).write_text(
            result.jsonl.replace("첫 번째 데이터셋", "공격자 데이터셋"),
            encoding="utf-8",
        )
        return descriptor, temporary_name

    monkeypatch.setattr(
        collector_workflow,
        "_create_temporary_file",
        replace_parent,
    )

    write_catalog_jsonl(output, result.jsonl)

    assert (moved_parent / "result.jsonl").read_text(encoding="utf-8") == result.jsonl
    assert not (attacker_parent / "result.jsonl").exists()
    assert not list(moved_parent.glob(".kodfc-*.tmp"))


def test_concurrent_output_publish_has_exactly_one_winner(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    output = tmp_path / "result.jsonl"
    barrier = threading.Barrier(2)
    original_create = collector_workflow._create_temporary_file

    def synchronized_create(directory_descriptor: int) -> tuple[int, str]:
        created = original_create(directory_descriptor)
        barrier.wait(timeout=5)
        return created

    monkeypatch.setattr(
        collector_workflow,
        "_create_temporary_file",
        synchronized_create,
    )

    def publish() -> str:
        try:
            write_catalog_jsonl(output, result.jsonl)
        except KODFCError as error:
            return str(error)
        return "success"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = tuple(executor.map(lambda _: publish(), range(2)))

    assert outcomes.count("success") == 1
    assert sum("OUTPUT_EXISTS" in outcome for outcome in outcomes) == 1
    assert output.read_text(encoding="utf-8") == result.jsonl
    assert output.stat().st_mode & 0o777 == 0o600
    assert not list(tmp_path.glob(".kodfc-*.tmp"))


def test_invalid_output_is_rejected_before_file_creation(tmp_path: Path) -> None:
    output = tmp_path / "invalid.jsonl"

    with pytest.raises(KODFCError, match="CATALOG_INVALID"):
        write_catalog_jsonl(output, '{"secret":"must-not-be-written"}\n')

    assert not output.exists()


def test_unsafe_url_output_is_rejected_without_exposing_secret(
    metadata_input: Path,
    mapping_config: Path,
    tmp_path: Path,
) -> None:
    result = collect_from_files(
        metadata_input,
        mapping_config,
        collected_at=date(2026, 8, 3),
    )
    document = json.loads(result.jsonl)
    secret = "OUTPUT-URL-SECRET"
    document["source"]["dataset_url"] = f"https://example.com/data?access_token={secret}"
    output = tmp_path / "unsafe.jsonl"

    with pytest.raises(KODFCError, match="CATALOG_INVALID") as captured:
        write_catalog_jsonl(
            output,
            json.dumps(document, ensure_ascii=False) + "\n",
        )

    assert secret not in str(captured.value)
    assert not output.exists()


@pytest.mark.parametrize(
    "config_text",
    [
        """
version: 0.1.0
format: json
source: {id: community, name: 커뮤니티}
fields: {dataset_url: url, name_ko: title}
secret_config_key: TOP_SECRET_CONFIG_VALUE
""",
        """
version: 0.1.0
format: json
source: &source {id: community, name: 커뮤니티}
fields: {dataset_url: url, name_ko: title}
defaults: *source
""",
    ],
)
def test_config_rejects_unknown_keys_and_yaml_alias_without_secret(
    config_text: str,
    tmp_path: Path,
) -> None:
    config = tmp_path / "invalid.yaml"
    config.write_text(config_text.lstrip(), encoding="utf-8")

    with pytest.raises(KODFCError, match="CONFIG_INVALID") as captured:
        load_collection_config(config)

    assert "TOP_SECRET_CONFIG_VALUE" not in str(captured.value)
