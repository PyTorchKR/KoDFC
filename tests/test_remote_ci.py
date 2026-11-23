from __future__ import annotations

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

import kodfc.secure_io as secure_io_module
from kodfc.cli import main
from kodfc.program.remote_ci import (
    MAX_REMOTE_CI_MATRIX_BYTES,
    REMOTE_CI_MATRIX_PATH,
    REQUIRED_QUALITY_COMMANDS,
    validate_remote_ci_matrix,
)

FIXTURE = Path(__file__).parent / "fixtures" / "remote-ci-matrix.valid.synthetic.json"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _record() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _write(root: Path, record: dict[str, Any]) -> Path:
    target = root / REMOTE_CI_MATRIX_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return target


def test_missing_remote_matrix_is_valid_zero_evidence(tmp_path: Path) -> None:
    report = validate_remote_ci_matrix(tmp_path)

    assert report.is_valid
    assert report.accepted_count == 0
    assert report.as_dict()["present"] is False
    assert report.accepted_commit_sha is None
    assert report.accepted_repository_url is None
    assert report.file_sha256 is None


def test_exact_four_cell_matrix_is_accepted_and_fingerprinted(tmp_path: Path) -> None:
    target = _write(tmp_path, _record())

    first = validate_remote_ci_matrix(tmp_path)
    second = validate_remote_ci_matrix(tmp_path)

    assert first == second
    assert first.is_valid
    assert first.accepted_count == 1
    assert first.accepted_commit_sha == "a" * 40
    assert first.accepted_repository_url == "https://github.com/pytorchkr/KoDFC"
    assert first.file_sha256 is not None
    assert len(first.file_sha256) == 64
    assert first.file_sha256 == hashlib.sha256(target.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "mutation",
    [
        "duplicate_cell",
        "commit_mismatch",
        "duplicate_job",
        "canonical_duplicate_job",
        "missing_check",
        "wrong_command",
        "wrong_check_url",
    ],
)
def test_matrix_rejects_incomplete_or_unlinked_cells(tmp_path: Path, mutation: str) -> None:
    record = _record()
    if mutation == "duplicate_cell":
        record["cells"][3]["os"] = "linux"
    elif mutation == "commit_mismatch":
        record["cells"][0]["commit_sha"] = "b" * 40
    elif mutation in {"duplicate_job", "canonical_duplicate_job"}:
        duplicate_url = record["cells"][0]["ci_url"]
        if mutation == "canonical_duplicate_job":
            duplicate_url = f"{duplicate_url}/"
        record["cells"][1]["ci_url"] = duplicate_url
        for check in record["cells"][1]["checks"]:
            check["evidence_url"] = duplicate_url
    elif mutation == "missing_check":
        record["cells"][0]["checks"][4] = deepcopy(record["cells"][0]["checks"][0])
    elif mutation == "wrong_command":
        record["cells"][0]["checks"][0]["command"] = "true"
    else:
        record["cells"][0]["checks"][0]["evidence_url"] = record["cells"][1]["ci_url"]
    _write(tmp_path, record)

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert report.accepted_commit_sha is None
    assert report.accepted_repository_url is None
    assert report.file_sha256 is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("repository_url", "https://example.com/owner/repository"),
        ("repository_url", "http://github.com/pytorchkr/KoDFC"),
        ("repository_url", "https://127.0.0.1/pytorchkr/KoDFC"),
        ("repository_url", "https://github.com/%6fwner/project"),
        ("repository_url", "https://github.com/pytorchkr//KoDFC"),
        ("ci_url", "https://github.com/pytorchkr/KoDFC/actions/runs/101"),
        ("ci_url", "https://github.com:444/pytorchkr/KoDFC/actions/runs/101/job/1001"),
        ("ci_url", "https://github.com/example-owner/KoDFC/actions/runs/101/job/1001"),
        (
            "ci_url",
            "https://github.com/pytorchkr/KoDFC/actions/runs/101/job/1001?token=SECRET",
        ),
        ("pull_request_url", "https://github.com/pytorchkr/KoDFC/issues/123"),
    ],
)
def test_matrix_rejects_non_actual_or_cross_repository_urls(
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    record = _record()
    if field == "repository_url":
        record[field] = value
    elif field == "ci_url":
        record["cells"][0][field] = value
        for check in record["cells"][0]["checks"]:
            check["evidence_url"] = value
    else:
        record["review"][field] = value
    _write(tmp_path, record)

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    rendered = json.dumps(report.as_dict(), ensure_ascii=False)
    assert "SECRET" not in rendered


@pytest.mark.parametrize("identity", ["release-bot", "ChatGPT", " CI "])
def test_matrix_requires_human_reviewer_and_owner(tmp_path: Path, identity: str) -> None:
    record = _record()
    record["review"]["reviewer"] = identity
    _write(tmp_path, record)

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    assert any("사람 검토" in issue.message for issue in report.issues)


def test_matrix_requires_distinct_human_reviewer_and_owner(tmp_path: Path) -> None:
    record = _record()
    record["review"]["reviewer"] = "MATRIX OWNER BOB"
    record["review"]["owner"] = "matrix owner bob"
    _write(tmp_path, record)

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    assert any("다른 사람" in issue.message for issue in report.issues)


def test_ci_workflow_runs_every_canonical_quality_command() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    for command in REQUIRED_QUALITY_COMMANDS.values():
        assert command in workflow
    assert "uv run kodfc evidence remote-ci --repository-root ." in workflow


@pytest.mark.parametrize(
    "repository_url",
    [
        "https://github.com/owner/project",
        "https://github.com/owner/project/",
        "https://github.com/owner/project/releases",
    ],
)
def test_matrix_rejects_exact_or_nested_generic_repository_path(
    tmp_path: Path,
    repository_url: str,
) -> None:
    record = _record()
    record["repository_url"] = repository_url
    _write(tmp_path, record)

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid


def test_matrix_rejects_nonstandard_json_constants(tmp_path: Path) -> None:
    target = tmp_path / REMOTE_CI_MATRIX_PATH
    target.parent.mkdir(parents=True)
    target.write_text('{"generated_at": NaN}', encoding="utf-8")

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    assert any("비표준 JSON" in issue.message for issue in report.issues)


def test_matrix_rejects_duplicate_keys_and_oversize(tmp_path: Path) -> None:
    target = tmp_path / REMOTE_CI_MATRIX_PATH
    target.parent.mkdir(parents=True)
    target.write_text('{"schema_version":"0.1.0","schema_version":"0.1.0"}', encoding="utf-8")
    duplicate = validate_remote_ci_matrix(tmp_path)
    target.write_bytes(b"{" + b" " * MAX_REMOTE_CI_MATRIX_BYTES + b"}")
    oversized = validate_remote_ci_matrix(tmp_path)

    assert not duplicate.is_valid
    assert "중복 JSON 키" in duplicate.issues[0].message
    assert not oversized.is_valid
    assert "안전한 일반 파일" in oversized.issues[0].message


def test_matrix_rejects_symlink_and_fifo_without_reading_target(tmp_path: Path) -> None:
    target = tmp_path / REMOTE_CI_MATRIX_PATH
    target.parent.mkdir(parents=True)
    outside = tmp_path / "restricted.json"
    secret = "REMOTE-MATRIX-MUST-NOT-BE-READ"
    outside.write_text(secret, encoding="utf-8")
    target.symlink_to(outside)

    symlink_report = validate_remote_ci_matrix(tmp_path)
    target.unlink()
    os.mkfifo(target)
    fifo_report = validate_remote_ci_matrix(tmp_path)

    assert not symlink_report.is_valid
    assert secret not in json.dumps(symlink_report.as_dict(), ensure_ascii=False)
    assert not fifo_report.is_valid


def test_matrix_rejects_hardlink(tmp_path: Path) -> None:
    target = _write(tmp_path, _record())
    hardlink = tmp_path / "remote-ci-matrix-copy.json"
    os.link(target, hardlink)

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert any("안전한 일반 파일" in issue.message for issue in report.issues)


def test_matrix_rejects_fixed_path_replacement_during_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _write(tmp_path, _record())
    original_read = secure_io_module.os.read
    replaced = False

    def replace_after_read(descriptor: int, size: int) -> bytes:
        nonlocal replaced
        payload = original_read(descriptor, size)
        if not replaced:
            replaced = True
            old = target.with_name("remote-ci-matrix.old.json")
            target.rename(old)
            target.write_bytes(old.read_bytes())
        return payload

    monkeypatch.setattr(secure_io_module.os, "read", replace_after_read)

    report = validate_remote_ci_matrix(tmp_path)

    assert replaced
    assert not report.is_valid
    assert "안전한 일반 파일" in report.issues[0].message


def test_remote_ci_cli_reports_missing_as_valid_zero(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(["evidence", "remote-ci", "--repository-root", str(repository_root)])
    payload = json.loads(capsys.readouterr().out)

    assert result == 0
    assert payload["accepted_count"] == 0
    assert payload["is_valid"] is True
