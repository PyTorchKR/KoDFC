from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

import kodfc.program.artifact_audit as artifact_audit_module
from kodfc import validate_profile_report_file
from kodfc.program.acceptance import AcceptanceDecision
from kodfc.program.artifact_audit import (
    MAX_PROFILE_REPORT_REFERENCES,
    MAX_PYTORCH_ARTIFACT_REFERENCES,
    ArtifactFileSnapshot,
    ArtifactTextSnapshot,
    AuditableCard,
    audit_card_artifacts,
)
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import MAX_PROFILE_REPORT_BYTES

FIXTURES = Path(__file__).parent / "fixtures"


def _service(repository_root: Path) -> DatasetCatalogService:
    return DatasetCatalogService(RepositoryConfig(repository_root=repository_root))


def _load_card(repository_root: Path, dataset_id: str = "example-korean-text") -> dict[str, Any]:
    path = repository_root / "cards" / "community" / f"{dataset_id}.yaml"
    return cast(dict[str, Any], yaml.safe_load(path.read_text(encoding="utf-8")))


def _write_card(
    repository_root: Path,
    card: dict[str, Any],
    dataset_id: str = "example-korean-text",
) -> None:
    path = repository_root / "cards" / "community" / f"{dataset_id}.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _profile_document(dataset_id: str = "example-korean-text") -> dict[str, Any]:
    document = json.loads(
        (FIXTURES / "profile-report-v0.1-legacy.json").read_text(encoding="utf-8")
    )
    document["dataset_id"] = dataset_id
    document["execution_environment"] = {
        "python_implementation": "CPython",
        "python_version": "3.12.13",
        "platform_system": "Darwin",
        "platform_release": "25.0",
        "platform_machine": "arm64",
    }
    return cast(dict[str, Any], document)


def _link_profile(card: dict[str, Any], uri: object) -> None:
    card["review"]["status"] = "in_review"
    card["review"]["level"] = "local_profile"
    card["data_profile"]["scope"] = "local_sample"
    card["review"]["evidence"].append(
        {
            "id": "local-profile-report",
            "type": "local_profile",
            "description": "공개 가능한 집계 프로파일 보고서",
            "uri": uri,
            "sha256": "a" * 64,
        }
    )


def _write_profile(
    repository_root: Path,
    document: dict[str, Any],
    *,
    dataset_id: str = "example-korean-text",
    suffix: str = ".json",
) -> Path:
    directory = repository_root / "reports" / "profiles" / dataset_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"profile{suffix}"
    if suffix == ".json":
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    else:
        path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")
    card_path = repository_root / "cards" / "community" / f"{dataset_id}.yaml"
    if card_path.is_file():
        card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
        for evidence in card.get("review", {}).get("evidence", []):
            if evidence.get("type") == "local_profile" and evidence.get("uri") == (
                path.relative_to(repository_root).as_posix()
            ):
                evidence["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        card_path.write_text(
            yaml.safe_dump(card, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    return path


def _decision_statuses(decision: AcceptanceDecision) -> dict[str, str]:
    return {check.code: check.status for check in decision.checks}


@pytest.mark.parametrize("suffix", [".json", ".yaml", ".yml"])
def test_repository_audit_accepts_safe_profile_reports(
    repository_root: Path,
    suffix: str,
) -> None:
    card = _load_card(repository_root)
    uri = f"reports/profiles/example-korean-text/profile{suffix}"
    _link_profile(card, uri)
    _write_card(repository_root, card)
    report_path = _write_profile(repository_root, _profile_document(), suffix=suffix)

    report = _service(repository_root).audit_repository()
    profiles = report.artifacts.profile_reports

    assert profiles.as_dict()["accepted_ids"] == ["example-korean-text"]
    assert profiles.excluded == ()
    assert all(check.status == "passed" for check in profiles.accepted[0].checks)
    assert validate_profile_report_file(report_path).is_valid


def test_repository_audit_does_not_count_draft_profile_claim(
    repository_root: Path,
) -> None:
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    card["review"]["status"] = "draft"
    _write_card(repository_root, card)
    _write_profile(repository_root, _profile_document())

    decision = _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]

    assert _decision_statuses(decision)["PROFILE_REVIEW_STATUS"] == "failed"


def test_repository_audit_excludes_profile_replaced_after_card_fingerprint(
    repository_root: Path,
) -> None:
    card = _load_card(repository_root)
    uri = "reports/profiles/example-korean-text/profile.json"
    _link_profile(card, uri)
    _write_card(repository_root, card)
    report_path = _write_profile(repository_root, _profile_document())
    replacement = _profile_document()
    replacement["warnings"] = ["카드 생성 뒤 교체된 유효한 보고서"]
    report_path.write_text(json.dumps(replacement, ensure_ascii=False), encoding="utf-8")

    decision = _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]

    statuses = _decision_statuses(decision)
    assert statuses["PROFILE_REPORT_SCHEMA"] == "passed"
    assert statuses["PROFILE_REPORT_SHA256"] == "failed"


@pytest.mark.parametrize(
    ("mutation", "failed_code"),
    [
        ("dataset_id", "PROFILE_DATASET_ID"),
        ("execution_environment", "PROFILE_EXECUTION_ENVIRONMENT"),
        ("redaction", "PROFILE_PUBLIC_REDACTION"),
        ("schema", "PROFILE_REPORT_SCHEMA"),
    ],
)
def test_repository_audit_explains_invalid_profile_reports(
    repository_root: Path,
    mutation: str,
    failed_code: str,
) -> None:
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    _write_card(repository_root, card)
    document = _profile_document()
    if mutation == "dataset_id":
        document["dataset_id"] = "another-dataset"
    elif mutation == "execution_environment":
        document.pop("execution_environment")
    elif mutation == "redaction":
        document["column_name_mode"] = "plain"
    else:
        document.pop("tool_version")
    _write_profile(repository_root, document)

    decision = _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]

    assert _decision_statuses(decision)[failed_code] == "failed"


@pytest.mark.parametrize(
    ("mutation", "location"),
    [
        ("aggregate", "file_count"),
        ("sampling", "sampling.analyzed_size"),
        ("duplicate", "duplicate_signal.duplicate_ratio"),
    ],
)
def test_repository_audit_rejects_profile_cross_field_inconsistency(
    repository_root: Path,
    mutation: str,
    location: str,
) -> None:
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    _write_card(repository_root, card)
    document = _profile_document()
    if mutation == "aggregate":
        document["file_count"] += 1
    elif mutation == "sampling":
        document["sampling"]["analyzed_size"] -= 1
    else:
        document["duplicate_signal"]["duplicate_ratio"] = 0.5
    report_path = _write_profile(repository_root, document)

    validation = validate_profile_report_file(report_path)
    decision = _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]

    assert not validation.is_valid
    assert any(issue.location == location for issue in validation.issues)
    assert _decision_statuses(decision)["PROFILE_REPORT_SCHEMA"] == "failed"


@pytest.mark.parametrize("scope", ["not_assessed", "metadata_only", "public_sample"])
def test_repository_audit_requires_local_data_profile_scope(
    repository_root: Path,
    scope: str,
) -> None:
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    card["data_profile"]["scope"] = scope
    _write_card(repository_root, card)
    _write_profile(repository_root, _profile_document())

    decision = _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]

    assert _decision_statuses(decision)["PROFILE_DATA_PROFILE_SCOPE"] == "failed"


@pytest.mark.parametrize(
    ("uri", "failed_code"),
    [
        ("/private/restricted.json", "PROFILE_REPORT_PATH"),
        ("reports/profiles/example-korean-text/../restricted.json", "PROFILE_REPORT_PATH"),
        (r"reports\profiles\example-korean-text\profile.json", "PROFILE_REPORT_PATH"),
        ("reports/profiles/example-korean-text//profile.json", "PROFILE_REPORT_PATH"),
        ("reports/profiles/another-dataset/profile.json", "PROFILE_REPORT_PATH"),
        ("reports/profiles/example-korean-text/profile.txt", "PROFILE_REPORT_SUFFIX"),
    ],
)
def test_repository_audit_rejects_unsafe_profile_paths(
    repository_root: Path,
    uri: str,
    failed_code: str,
) -> None:
    card = _load_card(repository_root)
    _link_profile(card, uri)
    _write_card(repository_root, card)

    report = _service(repository_root).audit_repository()
    decision = report.artifacts.profile_reports.excluded[0]

    assert _decision_statuses(decision)[failed_code] == "failed"
    assert uri not in json.dumps(report.as_dict(), ensure_ascii=False)


def test_repository_audit_rejects_profile_symlink_and_oversize_without_leaking(
    repository_root: Path,
) -> None:
    secret = "PROFILE-SECRET-MUST-NOT-APPEAR"
    external = repository_root.parent / "restricted-profile.json"
    external.write_text(secret, encoding="utf-8")
    profile_path = repository_root / "reports" / "profiles" / "example-korean-text" / "profile.json"
    profile_path.parent.mkdir(parents=True)
    profile_path.symlink_to(external)
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    _write_card(repository_root, card)

    symlink_report = _service(repository_root).audit_repository()
    symlink_decision = symlink_report.artifacts.profile_reports.excluded[0]

    assert _decision_statuses(symlink_decision)["PROFILE_REPORT_FILE"] == "failed"
    assert secret not in json.dumps(symlink_report.as_dict(), ensure_ascii=False)
    profile_path.unlink()
    with profile_path.open("wb") as handle:
        handle.truncate(MAX_PROFILE_REPORT_BYTES + 1)

    oversize_decision = (
        _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]
    )
    assert _decision_statuses(oversize_decision)["PROFILE_REPORT_FILE"] == "failed"


def test_repository_audit_rejects_profile_fifo_without_blocking(
    repository_root: Path,
) -> None:
    profile_path = repository_root / "reports" / "profiles" / "example-korean-text" / "profile.json"
    profile_path.parent.mkdir(parents=True)
    os.mkfifo(profile_path)
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    _write_card(repository_root, card)

    decision = _service(repository_root).audit_repository().artifacts.profile_reports.excluded[0]

    assert _decision_statuses(decision)["PROFILE_REPORT_FILE"] == "failed"


def test_repository_audit_excludes_all_cards_sharing_one_profile_inode(
    repository_root: Path,
) -> None:
    first_id = "example-korean-text"
    second_id = "example-korean-text-2"
    catalog_path = repository_root / "catalog" / "datasets.jsonl"
    first_entry = json.loads(catalog_path.read_text(encoding="utf-8"))
    second_entry = deepcopy(first_entry)
    second_entry["dataset_id"] = second_id
    second_entry["card_path"] = f"cards/community/{second_id}.yaml"
    second_entry["source"]["source_dataset_id"] = "EXAMPLE-002"
    catalog_path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in (first_entry, second_entry))
        + "\n",
        encoding="utf-8",
    )

    first_card = _load_card(repository_root)
    _link_profile(first_card, f"reports/profiles/{first_id}/profile.json")
    _write_card(repository_root, first_card)
    second_card = deepcopy(first_card)
    second_card["dataset_id"] = second_id
    second_card["card_id"] = second_id
    second_card["review"]["evidence"][-1]["uri"] = f"reports/profiles/{second_id}/profile.json"
    _write_card(repository_root, second_card, second_id)

    first_report = _write_profile(repository_root, _profile_document(first_id), dataset_id=first_id)
    second_report = repository_root / "reports" / "profiles" / second_id / "profile.json"
    second_report.parent.mkdir(parents=True)
    os.link(first_report, second_report)

    profiles = _service(repository_root).audit_repository().artifacts.profile_reports

    assert profiles.as_dict()["accepted_ids"] == []
    assert profiles.as_dict()["excluded_ids"] == [first_id, second_id]
    assert all(
        _decision_statuses(decision)["PROFILE_REPORT_UNIQUE"] == "failed"
        for decision in profiles.excluded
    )


def test_repository_audit_excludes_copied_reports_with_same_input_fingerprint(
    repository_root: Path,
) -> None:
    first_id = "example-korean-text"
    second_id = "example-korean-text-2"
    catalog_path = repository_root / "catalog" / "datasets.jsonl"
    first_entry = json.loads(catalog_path.read_text(encoding="utf-8"))
    second_entry = deepcopy(first_entry)
    second_entry["dataset_id"] = second_id
    second_entry["card_path"] = f"cards/community/{second_id}.yaml"
    second_entry["source"]["source_dataset_id"] = "EXAMPLE-002"
    catalog_path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in (first_entry, second_entry))
        + "\n",
        encoding="utf-8",
    )
    first_card = _load_card(repository_root)
    _link_profile(first_card, f"reports/profiles/{first_id}/profile.json")
    _write_card(repository_root, first_card)
    second_card = deepcopy(first_card)
    second_card["dataset_id"] = second_id
    second_card["card_id"] = second_id
    second_card["review"]["evidence"][-1]["uri"] = f"reports/profiles/{second_id}/profile.json"
    _write_card(repository_root, second_card, second_id)
    first_report = _write_profile(repository_root, _profile_document(first_id), dataset_id=first_id)
    second_report = _write_profile(
        repository_root, _profile_document(second_id), dataset_id=second_id
    )
    assert first_report.stat().st_ino != second_report.stat().st_ino

    profiles = _service(repository_root).audit_repository().artifacts.profile_reports

    assert profiles.as_dict()["excluded_ids"] == [first_id, second_id]
    assert all(
        _decision_statuses(decision)["PROFILE_REPORT_UNIQUE"] == "failed"
        for decision in profiles.excluded
    )


def test_repository_audit_detects_card_path_replacement_after_profile_read(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    card = _load_card(repository_root)
    _link_profile(card, "reports/profiles/example-korean-text/profile.json")
    _write_card(repository_root, card)
    _write_profile(repository_root, _profile_document())
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    original_parser = artifact_audit_module.parse_and_validate_profile_content
    swapped = False

    def replace_card_after_profile_parse(
        content: str,
        *,
        suffix: str,
        error_location: str = "$",
    ) -> tuple[object | None, Any]:
        nonlocal swapped
        result = original_parser(content, suffix=suffix, error_location=error_location)
        if not swapped:
            swapped = True
            replacement = deepcopy(card)
            replacement["review"]["limitations"].append("검사 중 교체된 카드")
            replacement_path = card_path.with_suffix(".replacement.yaml")
            replacement_path.write_text(
                yaml.safe_dump(replacement, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            os.replace(replacement_path, card_path)
        return result

    monkeypatch.setattr(
        artifact_audit_module,
        "parse_and_validate_profile_content",
        replace_card_after_profile_parse,
    )

    report = _service(repository_root).audit_repository()
    decision = report.artifacts.profile_reports.excluded[0]

    assert report.structural_status.is_valid
    assert _decision_statuses(decision)["PROFILE_CARD_SNAPSHOT_STABILITY"] == "failed"


def test_repository_audit_checks_pytorch_files_without_importing_or_running(
    repository_root: Path,
) -> None:
    marker = repository_root / "python-artifact-was-executed"
    artifact_dir = repository_root / "examples" / "pytorch" / "example-korean-text"
    artifact_dir.mkdir(parents=True)
    payload = (
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('executed', encoding='utf-8')\n"
    )
    (artifact_dir / "dataset.py").write_text(payload, encoding="utf-8")
    (artifact_dir / "dataloader.py").write_text(payload, encoding="utf-8")
    card = _load_card(repository_root)
    card["pytorch"] = {
        "status": "loader_verified",
        "supported_tasks": ["classification"],
        "tested_environments": [{"python": "3.12", "pytorch": "2.x", "device": "cpu"}],
        "artifacts": [
            {
                "kind": "dataset",
                "path": "examples/pytorch/example-korean-text/dataset.py",
            },
            {
                "kind": "dataloader",
                "path": "examples/pytorch/example-korean-text/dataloader.py",
            },
        ],
        "notes": ["정적 fixture"],
    }
    _write_card(repository_root, card)

    pytorch = _service(repository_root).audit_repository().artifacts.pytorch_artifacts
    decision = pytorch.excluded[0]
    statuses = _decision_statuses(decision)

    assert not marker.exists()
    assert pytorch.as_dict()["accepted_ids"] == []
    assert set(decision.reasons) == {
        next(check for check in decision.checks if check.code == "PYTORCH_CPU_EXECUTION")
    }
    assert statuses["PYTORCH_ARTIFACT_FILE"] == "passed"
    assert statuses["PYTORCH_CPU_EXECUTION"] == "not_verifiable"


def test_repository_audit_rejects_unsafe_pytorch_artifacts_without_reading_raw_data(
    repository_root: Path,
) -> None:
    artifact_dir = repository_root / "examples" / "pytorch" / "example-korean-text"
    artifact_dir.mkdir(parents=True)
    (artifact_dir / "dataset.csv").write_text("RAW-DATA-MUST-NOT-READ", encoding="utf-8")
    external = repository_root.parent / "restricted-loader.py"
    external.write_text("PYTHON-SECRET-MUST-NOT-READ", encoding="utf-8")
    (artifact_dir / "dataloader.py").symlink_to(external)
    card = _load_card(repository_root)
    card["pytorch"]["status"] = "loader_verified"
    card["pytorch"]["tested_environments"] = []
    card["pytorch"]["artifacts"] = [
        {
            "kind": "dataset",
            "path": "examples/pytorch/example-korean-text/dataset.csv",
        },
        {
            "kind": "dataloader",
            "path": "examples/pytorch/example-korean-text/dataloader.py",
        },
    ]
    _write_card(repository_root, card)

    report = _service(repository_root).audit_repository()
    decision = report.artifacts.pytorch_artifacts.excluded[0]
    rendered = json.dumps(report.as_dict(), ensure_ascii=False)
    statuses = _decision_statuses(decision)

    assert statuses["PYTORCH_ARTIFACT_SUFFIX"] == "failed"
    assert statuses["PYTORCH_ARTIFACT_FILE"] == "failed"
    assert statuses["PYTORCH_CPU_ENVIRONMENT_DECLARED"] == "failed"
    assert "RAW-DATA-MUST-NOT-READ" not in rendered
    assert "PYTHON-SECRET-MUST-NOT-READ" not in rendered


def test_repository_audit_checks_planned_pytorch_artifact_existence_without_counting(
    repository_root: Path,
) -> None:
    artifact_dir = repository_root / "examples" / "pytorch" / "example-korean-text"
    artifact_dir.mkdir(parents=True)
    (artifact_dir / "dataset.py").write_text(
        "raise RuntimeError('do not execute')\n", encoding="utf-8"
    )
    card = _load_card(repository_root)
    card["pytorch"]["status"] = "planned"
    card["pytorch"]["artifacts"] = [
        {
            "kind": "dataset",
            "path": "examples/pytorch/example-korean-text/dataset.py",
        },
        {
            "kind": "dataloader",
            "path": "examples/pytorch/example-korean-text/missing-dataloader.py",
        },
    ]
    _write_card(repository_root, card)

    pytorch = _service(repository_root).audit_repository().artifacts.pytorch_artifacts
    decision = pytorch.excluded[0]
    statuses = _decision_statuses(decision)

    assert pytorch.as_dict()["accepted_ids"] == []
    assert statuses["PYTORCH_VERIFIED_STATUS"] == "failed"
    assert statuses["PYTORCH_ARTIFACT_PATH"] == "passed"
    assert statuses["PYTORCH_ARTIFACT_FILE"] == "failed"


def test_artifact_module_never_inspects_wrong_suffix() -> None:
    inspected: list[tuple[str, ...]] = []
    card = AuditableCard(
        dataset_id="example-korean-text",
        repository_integrity=True,
        card_path_parts=("cards", "community", "example-korean-text.yaml"),
        snapshot_identity=(9, 9),
        card={
            "pytorch": {
                "status": "loader_verified",
                "tested_environments": [{"device": "cpu"}],
                "artifacts": [
                    {
                        "kind": "dataset",
                        "path": "examples/pytorch/example-korean-text/raw.csv",
                    }
                ],
            }
        },
    )

    report = audit_card_artifacts(
        [card],
        read_text=lambda _parts, _limit: ArtifactTextSnapshot("", (1, 1)),
        inspect_file=lambda parts: (
            inspected.append(parts)
            or ArtifactFileSnapshot((9, 9) if parts[0] == "cards" else (1, 1))
        ),
    )

    assert inspected == [("cards", "community", "example-korean-text.yaml")]
    assert report.pytorch_artifacts.as_dict()["excluded_ids"] == ["example-korean-text"]


@pytest.mark.parametrize(
    ("kind", "count", "failed_code"),
    [
        ("profile", MAX_PROFILE_REPORT_REFERENCES + 1, "PROFILE_EVIDENCE_LIMIT"),
        ("pytorch", MAX_PYTORCH_ARTIFACT_REFERENCES + 1, "PYTORCH_ARTIFACT_LIMIT"),
    ],
)
def test_artifact_reference_limits_fail_before_callbacks(
    kind: str,
    count: int,
    failed_code: str,
) -> None:
    callbacks: list[tuple[str, ...]] = []
    if kind == "profile":
        card_document: dict[str, Any] = {
            "review": {
                "status": "in_review",
                "level": "local_profile",
                "evidence": [
                    {
                        "type": "local_profile",
                        "uri": f"reports/profiles/example-korean-text/profile-{index}.json",
                    }
                    for index in range(count)
                ],
            }
        }
    else:
        card_document = {
            "pytorch": {
                "status": "loader_verified",
                "tested_environments": [{"device": "cpu"}],
                "artifacts": [
                    {
                        "kind": "dataset",
                        "path": f"examples/pytorch/example-korean-text/dataset-{index}.py",
                    }
                    for index in range(count)
                ],
            }
        }
    card = AuditableCard(
        dataset_id="example-korean-text",
        repository_integrity=True,
        card_path_parts=("cards", "community", "example-korean-text.yaml"),
        snapshot_identity=(9, 9),
        card=card_document,
    )

    report = audit_card_artifacts(
        [card],
        read_text=lambda parts, _limit: callbacks.append(parts) or ArtifactTextSnapshot("", (1, 1)),
        inspect_file=lambda parts: (
            ArtifactFileSnapshot((9, 9))
            if parts[0] == "cards"
            else callbacks.append(parts) or ArtifactFileSnapshot((1, 1))
        ),
    )
    category = report.profile_reports if kind == "profile" else report.pytorch_artifacts

    assert callbacks == []
    assert _decision_statuses(category.excluded[0])[failed_code] == "failed"
