from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from kodfc.program.acceptance import AcceptanceDecision
from kodfc.program.execution_evidence import (
    _large_profile_resource_usage_within_limits,
    _profile_aggregate_sha256,
)
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import MAX_PYTORCH_RUN_REPORT_BYTES

FIXTURES = Path(__file__).parent / "fixtures"
DATASET_ID = "example-korean-text"


def _service(repository_root: Path) -> DatasetCatalogService:
    return DatasetCatalogService(RepositoryConfig(repository_root=repository_root))


def _sha256(content: str) -> str:
    return f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


def _write_json(path: Path, document: dict[str, Any]) -> tuple[str, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    path.write_text(content, encoding="utf-8")
    return path.relative_to(path.parents[3]).as_posix(), _sha256(content)


def _load_records(repository_root: Path) -> tuple[Path, list[dict[str, Any]]]:
    path = repository_root / "acceptance" / "records.jsonl"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return path, cast(list[dict[str, Any]], records)


def _write_records(path: Path, records: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


def _profile_document(
    *,
    large_input: bool = False,
    large_record_count: bool = False,
    declared_limit_overrun: str | None = None,
) -> dict[str, Any]:
    document = json.loads(
        (FIXTURES / "profile-report-v0.1-legacy.json").read_text(encoding="utf-8")
    )
    document["dataset_id"] = DATASET_ID
    document["input_path"] = "sample data; literal$(name).csv"
    document["execution_environment"] = {
        "python_implementation": "CPython",
        "python_version": "3.12.11",
        "platform_system": "Linux",
        "platform_release": "6.8.0",
        "platform_machine": "x86_64",
    }
    if large_input:
        document["total_size_bytes"] = 1024 * 1024 * 1024
        document["files"][0]["size_bytes"] = document["total_size_bytes"]
        document["limits"]["max_total_bytes"] = 2 * 1024 * 1024 * 1024
        document["limits"]["max_file_bytes"] = 2 * 1024 * 1024 * 1024
    if large_record_count:
        document["record_count"] = 1_000_000
        document["files"][0]["record_count"] = 1_000_000
        document["duplicate_signal"]["unique_record_count"] = 999_999
        document["duplicate_signal"]["duplicate_record_count"] = 1
        document["duplicate_signal"]["duplicate_ratio"] = 0.000001
    if declared_limit_overrun == "max_total_bytes":
        document["limits"]["max_total_bytes"] = document["total_size_bytes"] - 1
    elif declared_limit_overrun == "max_records":
        document["limits"]["max_records"] = document["record_count"] - 1
    elif declared_limit_overrun is not None:
        raise AssertionError(f"지원하지 않는 테스트 한도: {declared_limit_overrun}")
    command = shlex.split(document["reproduction_command"])
    command[-1] = document["input_path"]
    for option, field in (
        ("--max-files", "max_files"),
        ("--max-total-bytes", "max_total_bytes"),
        ("--max-file-bytes", "max_file_bytes"),
        ("--max-records", "max_records"),
    ):
        command[command.index(option) + 1] = str(document["limits"][field])
    separator = command.index("--")
    command[separator:separator] = ["--dataset-id", DATASET_ID]
    document["reproduction_command"] = shlex.join(command)
    return cast(dict[str, Any], document)


def _pytorch_document(
    *,
    run_scope: str,
    executed_at: str,
    dataset_sha256: str,
    dataloader_sha256: str,
    ci_reference: str,
    commit_sha: str,
) -> dict[str, Any]:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    document["run_scope"] = run_scope
    document["executed_at"] = executed_at
    document["artifacts"]["dataset"]["sha256"] = dataset_sha256
    document["artifacts"]["dataloader"]["sha256"] = dataloader_sha256
    document["ci_reference"] = ci_reference
    document["commit_sha"] = commit_sha
    if run_scope in {"authorized_local_sample", "authorized_full_dataset"}:
        document["input"]["fingerprint"] = "sha256:" + "4" * 64
        document["authorization"] = {
            "confirmed": True,
            "approving_authority": "pytorch-review-owner",
            "approval_reference": "https://github.com/pytorchkr/KoDFC/pull/321",
            "input_fingerprint": document["input"]["fingerprint"],
        }
        document["redaction"]["label_values"] = "redacted"
    return cast(dict[str, Any], document)


def _commit_pytorch_sources(repository_root: Path, source_dir: Path) -> str:
    subprocess.run(["git", "init", "--quiet", str(repository_root)], check=True)
    relative_source = source_dir.relative_to(repository_root).as_posix()
    subprocess.run(
        ["git", "-C", str(repository_root), "add", "--", relative_source],
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(repository_root),
            "-c",
            "user.name=KODFC Test",
            "-c",
            "user.email=kodfc-test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "--quiet",
            "-m",
            "test: add synthetic pytorch sources",
        ],
        check=True,
    )
    result = subprocess.run(
        ["git", "-C", str(repository_root), "rev-parse", "HEAD"],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def _commit_profile_evidence(
    repository_root: Path,
    *,
    card_path: Path,
    report_paths: tuple[Path, Path],
) -> str:
    relative_paths = [
        card_path.relative_to(repository_root).as_posix(),
        *(path.relative_to(repository_root).as_posix() for path in report_paths),
    ]
    subprocess.run(
        ["git", "-C", str(repository_root), "add", "--", *relative_paths],
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(repository_root),
            "-c",
            "user.name=KODFC Test",
            "-c",
            "user.email=kodfc-test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "--quiet",
            "-m",
            "test: attest profile reports and card",
        ],
        check=True,
    )
    result = subprocess.run(
        ["git", "-C", str(repository_root), "rev-parse", "HEAD"],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def _approval(owner: str, approved_at: str) -> dict[str, Any]:
    return {
        "owner": owner,
        "approved_at": approved_at,
        "evidence": {
            "kind": "pull_request",
            "reference": "https://github.com/pytorchkr/KoDFC/pull/321",
            "description": "공개 가능한 실행 증거와 현재 artifact 대조 승인",
        },
    }


def _prepare_execution_repository(
    repository_root: Path,
    *,
    authorized_scope: str = "authorized_local_sample",
    include_large_profile: bool = False,
    large_input: bool = False,
    large_record_count: bool = False,
    declared_limit_overrun: str | None = None,
) -> dict[str, Path]:
    card_path = repository_root / "cards" / "community" / f"{DATASET_ID}.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["review"]["status"] = "published"
    card["review"]["level"] = "local_profile"
    card["review"]["reviewers"] = ["human-card-reviewer"]
    card["data_profile"]["scope"] = "local_sample"
    profile_relative = f"reports/profiles/{DATASET_ID}/run-1.json"
    second_profile_relative = f"reports/profiles/{DATASET_ID}/run-2.json"
    card["review"]["evidence"].append(
        {
            "id": "local-profile-run-1",
            "type": "local_profile",
            "description": "동일 입력 재현성 검토의 첫 번째 집계 보고서",
            "uri": profile_relative,
            "sha256": "a" * 64,
        }
    )
    card["review"]["evidence"].append(
        {
            "id": "local-profile-run-2",
            "type": "local_profile",
            "description": "동일 입력 재현성 검토의 두 번째 집계 보고서",
            "uri": second_profile_relative,
            "sha256": "b" * 64,
        }
    )

    source_dir = repository_root / "examples" / "pytorch" / DATASET_ID
    source_dir.mkdir(parents=True)
    dataset_content = "class ExampleDataset:\n    pass\n"
    dataloader_content = "def build_dataloader():\n    return None\n"
    dataset_path = source_dir / "dataset.py"
    dataloader_path = source_dir / "dataloader.py"
    dataset_path.write_text(dataset_content, encoding="utf-8")
    dataloader_path.write_text(dataloader_content, encoding="utf-8")
    commit_sha = _commit_pytorch_sources(repository_root, source_dir)
    dataset_digest = _sha256(dataset_content)
    dataloader_digest = _sha256(dataloader_content)
    card["pytorch"] = {
        "status": "loader_verified",
        "supported_tasks": ["classification"],
        "tested_environments": [{"python": "3.12.11", "pytorch": "2.7.1", "device": "cpu"}],
        "artifacts": [
            {
                "kind": "dataset",
                "path": f"examples/pytorch/{DATASET_ID}/dataset.py",
            },
            {
                "kind": "dataloader",
                "path": f"examples/pytorch/{DATASET_ID}/dataloader.py",
            },
        ],
        "notes": ["실행 보고서는 원본 레코드와 stdout을 포함하지 않습니다."],
    }
    card_path.write_text(
        yaml.safe_dump(card, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    profile = _profile_document(
        large_input=large_input,
        large_record_count=large_record_count,
        declared_limit_overrun=declared_limit_overrun,
    )
    profile_dir = repository_root / "reports" / "profiles" / DATASET_ID
    first_profile_path = profile_dir / "run-1.json"
    second_profile_path = profile_dir / "run-2.json"
    first_profile_relative, first_profile_digest = _write_json(first_profile_path, profile)
    second_profile_relative, second_profile_digest = _write_json(second_profile_path, profile)
    card["review"]["evidence"][-2]["sha256"] = first_profile_digest.removeprefix("sha256:")
    card["review"]["evidence"][-1]["sha256"] = second_profile_digest.removeprefix("sha256:")
    card_path.write_text(
        yaml.safe_dump(card, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    aggregate_digest = _profile_aggregate_sha256(profile)
    profile_commit_sha = _commit_profile_evidence(
        repository_root,
        card_path=card_path,
        report_paths=(first_profile_path, second_profile_path),
    )

    pytorch_dir = repository_root / "reports" / "pytorch-runs" / DATASET_ID
    synthetic_ci = "https://github.com/pytorchkr/KoDFC/actions/runs/1001"
    authorized_ci = "https://github.com/pytorchkr/KoDFC/actions/runs/1002"
    synthetic = _pytorch_document(
        run_scope="synthetic_fixture",
        executed_at="2026-08-01T09:00:00+09:00",
        dataset_sha256=dataset_digest,
        dataloader_sha256=dataloader_digest,
        ci_reference=synthetic_ci,
        commit_sha=commit_sha,
    )
    authorized = _pytorch_document(
        run_scope=authorized_scope,
        executed_at="2026-08-01T10:00:00+09:00",
        dataset_sha256=dataset_digest,
        dataloader_sha256=dataloader_digest,
        ci_reference=authorized_ci,
        commit_sha=commit_sha,
    )
    synthetic_path = pytorch_dir / "synthetic.json"
    authorized_path = pytorch_dir / "authorized.json"
    synthetic_relative, synthetic_digest = _write_json(synthetic_path, synthetic)
    authorized_relative, authorized_digest = _write_json(authorized_path, authorized)

    environment = profile["execution_environment"]
    command = profile["reproduction_command"]
    fingerprint = profile["input_fingerprint"]
    records = [
        {
            "schema_version": "0.1.0",
            "dataset_id": DATASET_ID,
            "scope": "fitness_card",
            "assertions": {
                "status": "published",
                "reviewer": "human-card-reviewer",
                "reviewed_at": card["review"]["reviewed_at"],
            },
            "provenance": _approval("card-review-owner", "2026-07-26T09:00:00+09:00"),
        },
        {
            "schema_version": "0.1.0",
            "dataset_id": DATASET_ID,
            "scope": "profile_execution",
            "assertions": {
                "reviewer": "human-profile-reviewer",
                "reviewed_at": "2026-08-02",
                "repository_url": "https://github.com/pytorchkr/KoDFC",
                "source_commit_sha": profile_commit_sha,
                "runs": [
                    {
                        "report_path": first_profile_relative,
                        "report_sha256": first_profile_digest,
                        "executed_at": "2026-08-01T09:00:00+09:00",
                        "command": command,
                        "environment": environment,
                        "input_fingerprint": fingerprint,
                        "aggregate_sha256": aggregate_digest,
                        "resource_usage": {
                            "duration_seconds": 120.5,
                            "peak_memory_bytes": 1024 * 1024 * 1024,
                            "temporary_disk_bytes": 512 * 1024 * 1024,
                        },
                    },
                    {
                        "report_path": second_profile_relative,
                        "report_sha256": second_profile_digest,
                        "executed_at": "2026-08-01T10:00:00+09:00",
                        "command": command,
                        "environment": environment,
                        "input_fingerprint": fingerprint,
                        "aggregate_sha256": aggregate_digest,
                        "resource_usage": {
                            "duration_seconds": 125.25,
                            "peak_memory_bytes": 1024 * 1024 * 1024,
                            "temporary_disk_bytes": 512 * 1024 * 1024,
                        },
                    },
                ],
            },
            "provenance": _approval("profile-review-owner", "2026-08-03T09:00:00+09:00"),
        },
        {
            "schema_version": "0.1.0",
            "dataset_id": DATASET_ID,
            "scope": "pytorch_execution",
            "assertions": {
                "reviewer": "human-pytorch-reviewer",
                "reviewed_at": "2026-08-02",
                "repository_url": "https://github.com/pytorchkr/KoDFC",
                "runs": [
                    {
                        "report_path": synthetic_relative,
                        "report_sha256": synthetic_digest,
                        "ci_reference": synthetic_ci,
                        "commit_sha": commit_sha,
                    },
                    {
                        "report_path": authorized_relative,
                        "report_sha256": authorized_digest,
                        "ci_reference": authorized_ci,
                        "commit_sha": commit_sha,
                    },
                ],
            },
            "provenance": _approval("pytorch-review-owner", "2026-08-03T10:00:00+09:00"),
        },
    ]
    if include_large_profile:
        large_record = json.loads(json.dumps(records[1]))
        large_record["scope"] = "large_profile_execution"
        large_record["assertions"]["reviewer"] = "human-large-profile-reviewer"
        for run in large_record["assertions"]["runs"]:
            run["resource_usage"] = {
                "duration_seconds": 3600,
                "peak_memory_bytes": 8 * 1024 * 1024 * 1024,
                "temporary_disk_bytes": 8 * 1024 * 1024 * 1024,
            }
        large_record["provenance"] = _approval(
            "large-profile-review-owner", "2026-08-03T11:00:00+09:00"
        )
        records.append(large_record)
    acceptance_dir = repository_root / "acceptance"
    acceptance_dir.mkdir()
    (acceptance_dir / "records.jsonl").write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )
    return {
        "synthetic_report": synthetic_path,
        "authorized_report": authorized_path,
        "dataset": dataset_path,
        "dataloader": dataloader_path,
        "profile_run_1": first_profile_path,
        "profile_run_2": second_profile_path,
    }


def _statuses(decision: AcceptanceDecision) -> dict[str, str]:
    return {check.code: check.status for check in decision.checks}


def test_repository_audit_accepts_reproducible_profile_and_authorized_cpu_evidence(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)

    report = _service(repository_root).audit_repository()
    payload = report.as_dict()

    assert report.is_valid
    assert report.execution_evidence.profile_execution.as_dict()["accepted_ids"] == [DATASET_ID]
    assert report.execution_evidence.pytorch_execution.as_dict()["accepted_ids"] == [DATASET_ID]
    assert payload["final_goal_intersections"]["profile_cards"]["accepted_ids"] == [DATASET_ID]
    assert payload["final_goal_intersections"]["pytorch_cpu_examples"]["accepted_ids"] == [
        DATASET_ID
    ]
    assert payload["final_goal_intersections"]["profile_cards"]["target_count"] == 3
    assert payload["acceptance"]["large_profile_execution"]["accepted_count"] == 0
    assert payload["final_goal_intersections"]["large_profile_executions"]["target_count"] == 1
    assert payload["final_goal_intersections"]["large_profile_executions"]["accepted_count"] == 0
    assert payload["final_goal_intersections"]["pytorch_cpu_examples"]["target_count"] == 2
    source_commit = json.loads(paths["synthetic_report"].read_text(encoding="utf-8"))["commit_sha"]
    profile_record = next(
        record
        for record in _load_records(repository_root)[1]
        if record["scope"] == "profile_execution"
    )
    profile_commit = profile_record["assertions"]["source_commit_sha"]
    assert payload["acceptance"]["profile_execution_source_commits"] == {DATASET_ID: profile_commit}
    assert payload["acceptance"]["profile_execution_repository_urls"] == {
        DATASET_ID: "https://github.com/pytorchkr/KoDFC"
    }
    assert payload["acceptance"]["pytorch_execution_source_commits"] == {DATASET_ID: source_commit}
    assert payload["acceptance"]["pytorch_execution_repository_urls"] == {
        DATASET_ID: "https://github.com/pytorchkr/KoDFC"
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("python_implementation", "PyPy"),
        ("python_version", "3.11.9"),
        ("python_version", "3.13.0"),
    ],
)
def test_repository_audit_does_not_accept_non_cpython_312_pytorch_runs(
    repository_root: Path,
    field: str,
    value: str,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    pytorch_record = next(record for record in records if record["scope"] == "pytorch_execution")
    for index, key in enumerate(("synthetic_report", "authorized_report")):
        document = json.loads(paths[key].read_text(encoding="utf-8"))
        document["environment"][field] = value
        content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        paths[key].write_text(content, encoding="utf-8")
        pytorch_record["assertions"]["runs"][index]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert _statuses(decision)["PYTORCH_EXECUTION_REPORT_SCHEMA"] == "failed"
    assert report.execution_evidence.pytorch_execution.as_dict()["accepted_count"] == 0


@pytest.mark.parametrize(
    ("large_input", "large_record_count"),
    [(True, False), (False, True)],
)
def test_repository_audit_accepts_bounded_large_profile_execution_separately(
    repository_root: Path,
    large_input: bool,
    large_record_count: bool,
) -> None:
    _prepare_execution_repository(
        repository_root,
        include_large_profile=True,
        large_input=large_input,
        large_record_count=large_record_count,
    )

    report = _service(repository_root).audit_repository()
    payload = report.as_dict()

    assert report.is_valid
    assert report.execution_evidence.large_profile_execution.as_dict()["accepted_ids"] == [
        DATASET_ID
    ]
    assert payload["acceptance"]["profile_execution"]["accepted_count"] == 1
    assert payload["acceptance"]["large_profile_execution"]["accepted_count"] == 1
    assert payload["acceptance"]["large_profile_execution_source_commits"] == {
        DATASET_ID: next(
            record["assertions"]["source_commit_sha"]
            for record in _load_records(repository_root)[1]
            if record["scope"] == "large_profile_execution"
        )
    }
    assert payload["final_goal_intersections"]["profile_cards"]["target_count"] == 3
    assert payload["final_goal_intersections"]["large_profile_executions"] == {
        "target_count": 1,
        "accepted_count": 1,
        "remaining_count": 0,
        "accepted_ids": [DATASET_ID],
        "intersection": {
            "fitness_card_acceptance": [DATASET_ID],
            "published_cards": [DATASET_ID],
            "static_profile_artifacts": [DATASET_ID],
            "bounded_large_profile_execution": [DATASET_ID],
        },
    }


@pytest.mark.parametrize(
    ("large_input", "large_record_count", "declared_limit_overrun"),
    [
        (True, False, "max_total_bytes"),
        (False, True, "max_records"),
    ],
)
def test_repository_audit_rejects_large_profile_scale_outside_declared_limits(
    repository_root: Path,
    large_input: bool,
    large_record_count: bool,
    declared_limit_overrun: str,
) -> None:
    _prepare_execution_repository(
        repository_root,
        include_large_profile=True,
        large_input=large_input,
        large_record_count=large_record_count,
        declared_limit_overrun=declared_limit_overrun,
    )

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.large_profile_execution.excluded[0]

    assert _statuses(decision)["PROFILE_EXECUTION_REPORT_SCHEMA"] == "failed"
    assert report.execution_evidence.large_profile_execution.accepted == ()
    assert (
        report.as_dict()["final_goal_intersections"]["large_profile_executions"]["accepted_count"]
        == 0
    )


def test_repository_audit_rejects_large_profile_claim_below_actual_scale(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root, include_large_profile=True)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.large_profile_execution.excluded[0]

    assert _statuses(decision)["LARGE_PROFILE_EXECUTION_INPUT_SCALE"] == "failed"
    assert (
        report.as_dict()["final_goal_intersections"]["large_profile_executions"]["accepted_count"]
        == 0
    )


def test_repository_audit_requires_resource_usage_on_every_profile_run(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    del profile_record["assertions"]["runs"][0]["resource_usage"]
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()

    assert not report.acceptance_records.is_valid
    assert any(
        "스키마와 일치하지 않습니다" in issue.message for issue in report.acceptance_records.issues
    )


@pytest.mark.parametrize("field", ["repository_url", "source_commit_sha"])
def test_repository_audit_requires_profile_source_attestation_fields(
    repository_root: Path,
    field: str,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    del profile_record["assertions"][field]
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()

    assert not report.acceptance_records.is_valid
    assert report.execution_evidence.profile_execution.accepted == ()
    assert any(
        "스키마와 일치하지 않습니다" in issue.message for issue in report.acceptance_records.issues
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration_seconds", 3600.001),
        ("peak_memory_bytes", 8 * 1024 * 1024 * 1024 + 1),
        ("temporary_disk_bytes", 8 * 1024 * 1024 * 1024 + 1),
    ],
)
def test_repository_audit_rejects_large_profile_resource_limit_overrun(
    repository_root: Path,
    field: str,
    value: int | float,
) -> None:
    _prepare_execution_repository(
        repository_root,
        include_large_profile=True,
        large_input=True,
    )
    ledger_path, records = _load_records(repository_root)
    large_record = next(
        record for record in records if record["scope"] == "large_profile_execution"
    )
    large_record["assertions"]["runs"][0]["resource_usage"][field] = value
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.large_profile_execution.excluded[0]

    assert _statuses(decision)["LARGE_PROFILE_EXECUTION_RESOURCE_LIMITS"] == "failed"


def test_repository_audit_accepts_canonically_quoted_profile_input(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    document = json.loads(paths["profile_run_1"].read_text(encoding="utf-8"))

    assert document["input_path"] == "sample data; literal$(name).csv"
    assert shlex.split(document["reproduction_command"])[-1] == document["input_path"]
    assert _service(repository_root).audit_repository().is_valid


def test_repository_audit_rejects_hardlinked_profile_run_reports(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    paths["profile_run_2"].unlink()
    os.link(paths["profile_run_1"], paths["profile_run_2"])

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]

    assert _statuses(decision)["PROFILE_EXECUTION_DISTINCT_FILES"] == "failed"
    assert not report.acceptance_records.is_valid


def test_repository_audit_requires_both_profile_reports_in_card_evidence(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    card_path = repository_root / "cards" / "community" / f"{DATASET_ID}.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    second_uri = f"reports/profiles/{DATASET_ID}/run-2.json"
    card["review"]["evidence"] = [
        evidence for evidence in card["review"]["evidence"] if evidence.get("uri") != second_uri
    ]
    card_path.write_text(
        yaml.safe_dump(card, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]

    assert _statuses(decision)["PROFILE_EXECUTION_CARD_LINK"] == "failed"


def test_repository_audit_rejects_profile_report_changed_after_attested_commit(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    document = json.loads(paths["profile_run_1"].read_text(encoding="utf-8"))
    document["tool_version"] = "0.1.1"
    content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    paths["profile_run_1"].write_text(content, encoding="utf-8")
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    profile_record["assertions"]["runs"][0]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    decision = (
        _service(repository_root)
        .audit_repository()
        .execution_evidence.profile_execution.excluded[0]
    )
    statuses = _statuses(decision)

    assert statuses["PROFILE_EXECUTION_METADATA_MATCH"] == "passed"
    assert statuses["PROFILE_EXECUTION_COMMIT_REPORT_DIGESTS"] == "failed"
    assert statuses["PROFILE_EXECUTION_COMMIT_CARD_DIGEST"] == "passed"


def test_repository_audit_rejects_profile_card_changed_after_attested_commit(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    card_path = repository_root / "cards" / "community" / f"{DATASET_ID}.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["review"]["limitations"].append("commit 이후 카드 변경")
    card_path.write_text(
        yaml.safe_dump(card, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    decision = (
        _service(repository_root)
        .audit_repository()
        .execution_evidence.profile_execution.excluded[0]
    )
    statuses = _statuses(decision)

    assert statuses["PROFILE_EXECUTION_COMMIT_REPORT_DIGESTS"] == "passed"
    assert statuses["PROFILE_EXECUTION_COMMIT_CARD_DIGEST"] == "failed"


def test_repository_audit_rejects_profile_artifacts_untracked_at_source_commit(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    current_commit = profile_record["assertions"]["source_commit_sha"]
    parent = subprocess.run(
        ["git", "-C", str(repository_root), "rev-parse", f"{current_commit}^"],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout.strip()
    profile_record["assertions"]["source_commit_sha"] = parent
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]
    statuses = _statuses(decision)

    assert statuses["PROFILE_EXECUTION_GIT_COMMIT"] == "passed"
    assert statuses["PROFILE_EXECUTION_COMMIT_REPORT_DIGESTS"] == "failed"
    assert statuses["PROFILE_EXECUTION_COMMIT_CARD_DIGEST"] == "failed"
    assert report.as_dict()["acceptance"]["profile_execution_source_commits"] == {}


def test_repository_audit_rejects_profile_approval_from_unrelated_repository(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    profile_record["assertions"]["repository_url"] = "https://github.com/another-org/another-repo"
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]

    assert _statuses(decision)["PROFILE_EXECUTION_REPOSITORY_LINK"] == "failed"
    assert report.as_dict()["acceptance"]["profile_execution_repository_urls"] == {}


@pytest.mark.parametrize("mismatch", ["command", "environment"])
def test_repository_audit_requires_identical_profile_execution_context(
    repository_root: Path,
    mismatch: str,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    document = json.loads(paths["profile_run_1"].read_text(encoding="utf-8"))
    ledger_path, records = _load_records(repository_root)
    execution_record = next(record for record in records if record["scope"] == "profile_execution")
    first_run = execution_record["assertions"]["runs"][0]
    if mismatch == "command":
        document["input_path"] = "other-data.csv"
        tokens = shlex.split(document["reproduction_command"])
        tokens[-1] = document["input_path"]
        document["reproduction_command"] = shlex.join(tokens)
        first_run["command"] = document["reproduction_command"]
    else:
        document["execution_environment"]["platform_release"] = "6.9.0"
        first_run["environment"] = document["execution_environment"]
    content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    paths["profile_run_1"].write_text(content, encoding="utf-8")
    first_run["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]
    statuses = _statuses(decision)

    assert statuses["PROFILE_EXECUTION_METADATA_MATCH"] == "passed"
    assert statuses["PROFILE_EXECUTION_CONSISTENT_CONTEXT"] == "failed"


def test_repository_audit_accepts_lowercase_rfc3339_execution_times(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    profile_record["assertions"]["runs"][0]["executed_at"] = "2026-08-01t00:00:00z"
    profile_record["assertions"]["runs"][1]["executed_at"] = "2026-08-01t01:00:00z"
    pytorch_record = next(record for record in records if record["scope"] == "pytorch_execution")
    for index, (key, executed_at) in enumerate(
        (
            ("synthetic_report", "2026-08-01t00:00:00z"),
            ("authorized_report", "2026-08-01t01:00:00z"),
        )
    ):
        document = json.loads(paths[key].read_text(encoding="utf-8"))
        document["executed_at"] = executed_at
        content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        paths[key].write_text(content, encoding="utf-8")
        pytorch_record["assertions"]["runs"][index]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    assert _service(repository_root).audit_repository().is_valid


def test_repository_audit_rejects_profile_runs_at_same_utc_instant(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    profile_record = next(record for record in records if record["scope"] == "profile_execution")
    profile_record["assertions"]["runs"][0]["executed_at"] = "2026-08-01T09:00:00+09:00"
    profile_record["assertions"]["runs"][1]["executed_at"] = "2026-08-01T00:00:00Z"
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]

    assert _statuses(decision)["PROFILE_EXECUTION_TWO_RUNS"] == "failed"
    assert not report.acceptance_records.is_valid


def test_repository_audit_rejects_pytorch_runs_at_same_utc_instant(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    pytorch_record = next(record for record in records if record["scope"] == "pytorch_execution")
    authorized = json.loads(paths["authorized_report"].read_text(encoding="utf-8"))
    authorized["executed_at"] = "2026-08-01T00:00:00Z"
    content = json.dumps(authorized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    paths["authorized_report"].write_text(content, encoding="utf-8")
    pytorch_record["assertions"]["runs"][1]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert _statuses(decision)["PYTORCH_EXECUTION_DISTINCT_INSTANTS"] == "failed"
    assert not report.acceptance_records.is_valid


def test_repository_audit_rejects_nonexistent_but_equal_source_commit(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    pytorch_record = next(record for record in records if record["scope"] == "pytorch_execution")
    nonexistent_commit = "f" * 40
    for index, key in enumerate(("synthetic_report", "authorized_report")):
        document = json.loads(paths[key].read_text(encoding="utf-8"))
        document["commit_sha"] = nonexistent_commit
        content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        paths[key].write_text(content, encoding="utf-8")
        pytorch_record["assertions"]["runs"][index]["commit_sha"] = nonexistent_commit
        pytorch_record["assertions"]["runs"][index]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]
    statuses = _statuses(decision)

    assert statuses["PYTORCH_EXECUTION_COMMIT_LINK"] == "passed"
    assert statuses["PYTORCH_EXECUTION_GIT_COMMIT"] == "failed"
    assert report.as_dict()["acceptance"]["pytorch_execution_source_commits"] == {}


def test_repository_audit_rejects_all_zero_ledger_commit(repository_root: Path) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    pytorch_record = next(record for record in records if record["scope"] == "pytorch_execution")
    for run in pytorch_record["assertions"]["runs"]:
        run["commit_sha"] = "0" * 40
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()

    assert not report.acceptance_records.is_valid
    assert report.execution_evidence.pytorch_execution.as_dict()["accepted_count"] == 0
    assert any(
        "스키마와 일치하지 않습니다" in issue.message for issue in report.acceptance_records.issues
    )


def test_repository_audit_rejects_source_changed_after_attested_commit(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    pytorch_record = next(record for record in records if record["scope"] == "pytorch_execution")
    changed_content = "class ChangedAfterCommitDataset:\n    pass\n"
    paths["dataset"].write_text(changed_content, encoding="utf-8")
    changed_digest = _sha256(changed_content)
    for index, key in enumerate(("synthetic_report", "authorized_report")):
        document = json.loads(paths[key].read_text(encoding="utf-8"))
        document["artifacts"]["dataset"]["sha256"] = changed_digest
        content = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        paths[key].write_text(content, encoding="utf-8")
        pytorch_record["assertions"]["runs"][index]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]
    statuses = _statuses(decision)

    assert statuses["PYTORCH_EXECUTION_ARTIFACT_DIGESTS"] == "passed"
    assert statuses["PYTORCH_EXECUTION_COMMIT_ARTIFACT_DIGESTS"] == "failed"


def test_repository_audit_without_local_git_keeps_structure_valid_and_cpu_zero(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    (repository_root / ".git").rename(repository_root / ".git-unavailable")

    report = _service(repository_root).audit_repository()
    payload = report.as_dict()

    assert report.is_structurally_valid
    assert payload["acceptance"]["pytorch_execution"]["accepted_count"] == 0
    assert payload["final_goal_intersections"]["pytorch_cpu_examples"]["accepted_count"] == 0


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), float("-inf")])
def test_large_profile_resource_guard_rejects_non_finite_duration(duration: float) -> None:
    assert not _large_profile_resource_usage_within_limits(
        {
            "duration_seconds": duration,
            "peak_memory_bytes": 1,
            "temporary_disk_bytes": 1,
        }
    )


def test_repository_audit_does_not_count_two_fixture_only_pytorch_runs(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root, authorized_scope="redistributable_fixture")

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert _statuses(decision)["PYTORCH_EXECUTION_SCOPES"] == "failed"
    assert (
        report.as_dict()["final_goal_intersections"]["pytorch_cpu_examples"]["accepted_count"] == 0
    )


@pytest.mark.parametrize(
    ("mutation", "failed_check"),
    [
        ("authority", "PYTORCH_EXECUTION_AUTHORIZATION"),
        ("approval_reference", "PYTORCH_EXECUTION_AUTHORIZATION"),
        ("report_commit", "PYTORCH_EXECUTION_COMMIT_LINK"),
        ("ledger_commit", "PYTORCH_EXECUTION_COMMIT_LINK"),
        ("duplicate_ci", "PYTORCH_EXECUTION_CI"),
        ("label_mapping", "PYTORCH_EXECUTION_LABEL_MAPPING"),
    ],
)
def test_repository_audit_rejects_broken_pytorch_evidence_links(
    repository_root: Path,
    mutation: str,
    failed_check: str,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    ledger_path, records = _load_records(repository_root)
    execution_record = next(record for record in records if record["scope"] == "pytorch_execution")
    authorized = json.loads(paths["authorized_report"].read_text(encoding="utf-8"))
    if mutation == "authority":
        authorized["authorization"]["approving_authority"] = "different-human-owner"
    elif mutation == "approval_reference":
        authorized["authorization"]["approval_reference"] = (
            "https://github.com/pytorchkr/KoDFC/pull/999"
        )
    elif mutation == "report_commit":
        authorized["commit_sha"] = "b" * 40
    elif mutation == "ledger_commit":
        execution_record["assertions"]["runs"][1]["commit_sha"] = "b" * 40
    elif mutation == "duplicate_ci":
        ci_reference = execution_record["assertions"]["runs"][0]["ci_reference"]
        authorized["ci_reference"] = ci_reference
        execution_record["assertions"]["runs"][1]["ci_reference"] = ci_reference
    else:
        authorized["label_mapping"]["tasks"][0]["labels"][0]["name"] = "renamed-negative"

    content = json.dumps(authorized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    paths["authorized_report"].write_text(content, encoding="utf-8")
    execution_record["assertions"]["runs"][1]["report_sha256"] = _sha256(content)
    _write_records(ledger_path, records)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert _statuses(decision)[failed_check] == "failed"
    assert not report.acceptance_records.is_valid


@pytest.mark.parametrize("mutation", ["environment", "supported_tasks"])
def test_repository_audit_links_pytorch_report_contract_to_card(
    repository_root: Path,
    mutation: str,
) -> None:
    _prepare_execution_repository(repository_root)
    card_path = repository_root / "cards" / "community" / f"{DATASET_ID}.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    if mutation == "environment":
        card["pytorch"]["tested_environments"][0]["pytorch"] = "2.8.0"
        failed_check = "PYTORCH_EXECUTION_CARD_ENVIRONMENT"
    else:
        card["pytorch"]["supported_tasks"] = ["sequence_labeling"]
        failed_check = "PYTORCH_EXECUTION_LABEL_MAPPING"
    card_path.write_text(
        yaml.safe_dump(card, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert _statuses(decision)[failed_check] == "failed"


@pytest.mark.parametrize(
    ("field", "value", "failed_check"),
    [
        ("aggregate_sha256", "sha256:" + "8" * 64, "PROFILE_EXECUTION_SAME_AGGREGATE"),
        (
            "command",
            "kodfc profile --allowed-root /private/restricted -- sample.csv",
            "PROFILE_EXECUTION_METADATA_MATCH",
        ),
        (
            "command",
            "kodfc profile --allowed-root . --unknown-option value -- sample.csv",
            "PROFILE_EXECUTION_METADATA_MATCH",
        ),
        (
            "command",
            "kodfc profile --allowed-root . -- ../restricted/sample.csv",
            "PROFILE_EXECUTION_METADATA_MATCH",
        ),
        (
            "command",
            "kodfc profile --allowed-root . -- sample.csv; touch injected",
            "PROFILE_EXECUTION_METADATA_MATCH",
        ),
    ],
)
def test_repository_audit_rejects_profile_reproducibility_mismatch(
    repository_root: Path,
    field: str,
    value: str,
    failed_check: str,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path = repository_root / "acceptance" / "records.jsonl"
    records = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines()]
    execution_record = next(record for record in records if record["scope"] == "profile_execution")
    execution_record["assertions"]["runs"][0][field] = value
    ledger_path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.profile_execution.excluded[0]

    assert not report.acceptance_records.is_valid
    assert _statuses(decision)[failed_check] == "failed"
    assert value not in json.dumps(report.as_dict(), ensure_ascii=False)


def test_repository_audit_rejects_changed_pytorch_source_digest(
    repository_root: Path,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    paths["dataset"].write_text("class ChangedDataset:\n    pass\n", encoding="utf-8")

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert not report.acceptance_records.is_valid
    assert _statuses(decision)["PYTORCH_EXECUTION_ARTIFACT_DIGESTS"] == "failed"
    assert (
        report.as_dict()["final_goal_intersections"]["pytorch_cpu_examples"]["accepted_ids"] == []
    )


def test_repository_audit_rejects_pytorch_run_report_digest_mismatch(
    repository_root: Path,
) -> None:
    _prepare_execution_repository(repository_root)
    ledger_path = repository_root / "acceptance" / "records.jsonl"
    records = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines()]
    execution_record = next(record for record in records if record["scope"] == "pytorch_execution")
    execution_record["assertions"]["runs"][0]["report_sha256"] = "sha256:" + "9" * 64
    ledger_path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert not report.acceptance_records.is_valid
    assert _statuses(decision)["PYTORCH_EXECUTION_METADATA_MATCH"] == "failed"


@pytest.mark.parametrize("unsafe_kind", ["symlink", "fifo", "oversize"])
def test_repository_audit_rejects_unsafe_pytorch_run_report_without_leaking(
    repository_root: Path,
    unsafe_kind: str,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    report_path = paths["synthetic_report"]
    report_path.unlink()
    secret = "PYTORCH-RUN-REPORT-SECRET"
    if unsafe_kind == "symlink":
        external = repository_root.parent / "restricted-run-report.json"
        external.write_text(secret, encoding="utf-8")
        report_path.symlink_to(external)
    elif unsafe_kind == "fifo":
        os.mkfifo(report_path)
    else:
        with report_path.open("wb") as handle:
            handle.truncate(MAX_PYTORCH_RUN_REPORT_BYTES + 1)

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.as_dict(), ensure_ascii=False)
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert _statuses(decision)["PYTORCH_EXECUTION_STABLE_FILES"] == "failed"
    assert secret not in rendered


def test_repository_audit_rejects_pytorch_report_rename_race(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = _prepare_execution_repository(repository_root)
    target = ("reports", "pytorch-runs", DATASET_ID, "synthetic.json")
    original_reader = DatasetCatalogService._read_audit_artifact
    target_reads = 0

    def replace_before_second_read(
        service: DatasetCatalogService,
        parts: tuple[str, ...],
        max_bytes: int,
    ) -> object:
        nonlocal target_reads
        if parts == target:
            target_reads += 1
            if target_reads == 2:
                content = paths["synthetic_report"].read_text(encoding="utf-8")
                replacement = paths["synthetic_report"].with_suffix(".replacement.json")
                replacement.write_text(content, encoding="utf-8")
                os.replace(replacement, paths["synthetic_report"])
        return original_reader(service, parts, max_bytes)

    monkeypatch.setattr(DatasetCatalogService, "_read_audit_artifact", replace_before_second_read)

    report = _service(repository_root).audit_repository()
    decision = report.execution_evidence.pytorch_execution.excluded[0]

    assert target_reads == 2
    assert _statuses(decision)["PYTORCH_EXECUTION_STABLE_FILES"] == "failed"


def test_empty_repository_ledger_keeps_execution_and_final_counts_zero(
    repository_root: Path,
) -> None:
    payload = _service(repository_root).audit_repository().as_dict()

    assert payload["acceptance"]["profile_execution"]["total_count"] == 0
    assert payload["acceptance"]["profile_execution"]["accepted_count"] == 0
    assert payload["acceptance"]["large_profile_execution"]["total_count"] == 0
    assert payload["acceptance"]["large_profile_execution"]["accepted_count"] == 0
    assert payload["acceptance"]["pytorch_execution"]["total_count"] == 0
    assert payload["acceptance"]["pytorch_execution"]["accepted_count"] == 0
    assert payload["final_goal_intersections"]["profile_cards"]["accepted_count"] == 0
    assert payload["final_goal_intersections"]["large_profile_executions"]["accepted_count"] == 0
    assert payload["final_goal_intersections"]["pytorch_cpu_examples"]["accepted_count"] == 0
