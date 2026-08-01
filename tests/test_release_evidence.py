from __future__ import annotations

import hashlib
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

import kodfc.release_evidence as release_module
from kodfc.release_evidence import (
    MAX_RELEASE_ARTIFACT_BYTES,
    MAX_RELEASE_LEDGER_BYTES,
    RELEASE_PUBLICATION_PATH,
    REMOTE_CI_MATRIX_PATH,
    validate_release_evidence,
)

REPOSITORY_URL = "https://github.com/pytorchkr/kodfc"
TAG = "v0.1.0"


def _run_git(root: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(root), *arguments),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _prepare_git(root: Path) -> str:
    _run_git(root, "init", "--quiet")
    marker = root / "README.md"
    marker.write_text("release fixture\n", encoding="utf-8")
    _run_git(root, "add", "README.md")
    _run_git(
        root,
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release-test@invalid.test",
        "commit",
        "--quiet",
        "-m",
        "release fixture",
    )
    commit_sha = _run_git(root, "rev-parse", "HEAD")
    _run_git(root, "tag", TAG)
    _run_git(root, "remote", "add", "origin", f"{REPOSITORY_URL}.git")
    return commit_sha


def _write_json(root: Path, relative_path: str, value: object) -> Path:
    target = root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def _write_ledger(root: Path, records: list[dict[str, Any]]) -> Path:
    target = root / RELEASE_PUBLICATION_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(f"{json.dumps(record, ensure_ascii=False)}\n" for record in records),
        encoding="utf-8",
    )
    return target


def _matrix(commit_sha: str) -> dict[str, Any]:
    cells: list[dict[str, Any]] = []
    for operating_system in ("linux", "macos"):
        for python_version in ("3.12", "3.13"):
            cells.append(
                {
                    "os": operating_system,
                    "python": python_version,
                    "commit_sha": commit_sha,
                    "status": "passed",
                    "ci_url": "https://github.com/pytorchkr/kodfc/actions/runs/12345",
                    "checks": [{"name": "test", "status": "passed"}],
                }
            )
    return {
        "$schema": "../../schemas/remote-ci-matrix-record.schema.json",
        "schema_version": "0.1.0",
        "commit_sha": commit_sha,
        "generated_at": "2026-08-01T09:00:00Z",
        "repository_url": REPOSITORY_URL,
        "cells": cells,
        "review": {
            "reviewer": "matrix-reviewer-alice",
            "owner": "matrix-owner-bob",
            "reviewed_at": "2026-08-01T09:30:00Z",
            "pull_request_url": "https://github.com/pytorchkr/kodfc/pull/40",
        },
    }


def _artifact(filename: str, payload: bytes) -> dict[str, Any]:
    return {
        "filename": filename,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size_bytes": len(payload),
    }


def _prepare_release_root(root: Path) -> dict[str, Any]:
    commit_sha = _prepare_git(root)
    matrix_path = _write_json(root, REMOTE_CI_MATRIX_PATH, _matrix(commit_sha))
    dist = root / "dist"
    dist.mkdir()
    wheel_payload = b"synthetic wheel archive fixture\n"
    sdist_payload = b"synthetic source archive fixture\n"
    wheel_name = "kodfc-0.1.0-py3-none-any.whl"
    sdist_name = "kodfc-0.1.0.tar.gz"
    (dist / wheel_name).write_bytes(wheel_payload)
    (dist / sdist_name).write_bytes(sdist_payload)
    wheel = _artifact(wheel_name, wheel_payload)
    sdist = _artifact(sdist_name, sdist_payload)
    checksum_payload = (
        f"{wheel['sha256']}  {wheel_name}\n{sdist['sha256']}  {sdist_name}\n"
    ).encode()
    (dist / "SHA256SUMS").write_bytes(checksum_payload)
    artifacts = {
        "wheel": wheel,
        "sdist": sdist,
        "checksums": _artifact("SHA256SUMS", checksum_payload),
    }
    return {
        "$schema": "../../schemas/release-publication-record.schema.json",
        "schema_version": "0.1.0",
        "tag": TAG,
        "commit_sha": commit_sha,
        "repository_url": REPOSITORY_URL,
        "tag_url": f"{REPOSITORY_URL}/tree/{TAG}",
        "release_url": f"{REPOSITORY_URL}/releases/tag/{TAG}",
        "remote_matrix": {
            "path": REMOTE_CI_MATRIX_PATH,
            "sha256": hashlib.sha256(matrix_path.read_bytes()).hexdigest(),
            "commit_sha": commit_sha,
        },
        "artifacts": artifacts,
        "published_at": "2026-08-01T10:00:00Z",
        "redownload_verification": {
            "verified_at": "2026-08-01T10:30:00Z",
            "artifacts": deepcopy(artifacts),
        },
        "approval": {
            "owner": "release-owner-carol",
            "reviewer": "release-reviewer-david",
            "approved_at": "2026-08-01T09:45:00Z",
            "pull_request_url": f"{REPOSITORY_URL}/pull/41",
        },
    }


def test_missing_release_ledger_is_valid_but_unready(tmp_path: Path) -> None:
    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.accepted_count == 0
    assert report.accepted_tags == ()
    assert report.accepted_commits == ()
    assert report.as_dict()["is_ready"] is False


def test_complete_release_record_requires_real_git_and_artifacts(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.accepted_count == 1
    assert report.accepted_tags == (TAG,)
    assert report.accepted_commits == (record["commit_sha"],)
    assert report.is_ready


def test_self_declared_release_without_local_state_is_not_accepted(tmp_path: Path) -> None:
    source_root = tmp_path / "source"
    source_root.mkdir()
    record = _prepare_release_root(source_root)
    declared_root = tmp_path / "declared"
    declared_root.mkdir()
    _write_ledger(declared_root, [record])

    report = validate_release_evidence(declared_root)

    assert not report.is_valid
    assert report.accepted_count == 0
    messages = " ".join(issue.message for issue in report.issues)
    assert "로컬 Git tag" in messages
    assert "로컬 Git remote" in messages
    assert "dist artifact" in messages
    assert "remote matrix" in messages


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("repository_url", "http://github.com/pytorchkr/kodfc"),
        ("repository_url", "https://example.com/pytorchkr/kodfc"),
        ("repository_url", "https://github.com/example/kodfc"),
        ("tag_url", "https://user:password@github.com/pytorchkr/kodfc/tree/v0.1.0"),
        ("release_url", "https://github.com/pytorchkr/kodfc/releases/tag/v0.1.0#files"),
        ("release_url", "https://github.com/pytorchkr/kodfc/releases/tag/v0.1.0?token=x"),
    ],
)
def test_release_urls_reject_nonpublic_or_credentialed_values(
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    record = _prepare_release_root(tmp_path)
    record[field] = value
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert any(field in issue.location for issue in report.issues)
    assert "password" not in json.dumps(report.as_dict(), ensure_ascii=False)


def test_release_url_must_belong_to_repository_and_exact_tag(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    record["tag_url"] = "https://github.com/another/project/tree/v0.1.0"
    record["release_url"] = f"{REPOSITORY_URL}/releases/tag/v0.2.0"
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert sum("repository 아래" in issue.message for issue in report.issues) == 2


def test_release_owner_reviewer_and_timestamps_are_cross_checked(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    record["approval"]["reviewer"] = record["approval"]["owner"].upper()
    record["approval"]["approved_at"] = "2026-08-01T11:00:00Z"
    record["redownload_verification"]["verified_at"] = "2026-08-01T09:00:00Z"
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert not report.is_valid
    assert "다른 사람" in messages
    assert "게시 시각보다 늦" in messages
    assert "게시 시각보다 빠" in messages


def test_automated_reviewer_and_non_pr_approval_are_rejected(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    record["approval"]["reviewer"] = "release-bot"
    record["approval"]["pull_request_url"] = f"{REPOSITORY_URL}/issues/41"
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert "자동화" in messages
    assert "pull request" in messages


def test_remote_matrix_hash_commit_and_cells_are_cross_checked(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    matrix_path = tmp_path / REMOTE_CI_MATRIX_PATH
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    matrix["cells"].pop()
    matrix_path.write_text(json.dumps(matrix), encoding="utf-8")
    record["remote_matrix"]["sha256"] = hashlib.sha256(matrix_path.read_bytes()).hexdigest()
    record["remote_matrix"]["commit_sha"] = "f" * 40
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert "reference와 릴리스 commit" in messages
    assert "네 cell" in messages


def test_remote_matrix_digest_mismatch_and_duplicate_keys_are_rejected(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    matrix_path = tmp_path / REMOTE_CI_MATRIX_PATH
    matrix_path.write_text(
        '{"commit_sha":"a","commit_sha":"b"}',
        encoding="utf-8",
    )
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert "SHA-256" in messages
    assert "중복 JSON 키" in messages


def test_artifact_hash_size_redownload_and_checksum_manifest_are_checked(
    tmp_path: Path,
) -> None:
    record = _prepare_release_root(tmp_path)
    record["artifacts"]["wheel"]["sha256"] = "0" * 64
    record["artifacts"]["sdist"]["size_bytes"] += 1
    record["redownload_verification"]["artifacts"]["checksums"]["size_bytes"] += 1
    (tmp_path / "dist/SHA256SUMS").write_text("not a manifest\n", encoding="utf-8")
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert "SHA-256" in messages
    assert "size_bytes" in messages
    assert "재다운로드" in messages
    assert "SHA256SUMS" in messages


def test_artifact_filename_casefold_collision_and_unsafe_path_are_rejected(
    tmp_path: Path,
) -> None:
    record = _prepare_release_root(tmp_path)
    wheel_name = record["artifacts"]["wheel"]["filename"]
    record["artifacts"]["sdist"]["filename"] = wheel_name.upper()
    record["redownload_verification"]["artifacts"]["sdist"]["filename"] = wheel_name.upper()
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(issue.message for issue in report.issues)
    assert "대소문자" in messages

    record["artifacts"]["sdist"]["filename"] = "../escape"
    _write_ledger(tmp_path, [record])
    assert "pattern" in " ".join(
        issue.message for issue in validate_release_evidence(tmp_path).issues
    )


def test_local_tag_remote_and_artifact_must_still_match(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    _run_git(tmp_path, "tag", "--delete", TAG)
    _run_git(tmp_path, "remote", "set-url", "origin", "https://github.com/other/project.git")
    (tmp_path / "dist/kodfc-0.1.0-py3-none-any.whl").write_bytes(b"changed")
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert "로컬 Git tag" in messages
    assert "로컬 Git remote" in messages
    assert "SHA-256" in messages


def test_duplicate_tag_or_commit_invalidates_whole_ledger(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    duplicate = deepcopy(record)
    _write_ledger(tmp_path, [record, duplicate])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert report.record_count == 1
    assert report.accepted_count == 0
    assert "중복" in " ".join(issue.message for issue in report.issues)


def test_duplicate_and_casefold_json_keys_are_rejected(tmp_path: Path) -> None:
    target = tmp_path / RELEASE_PUBLICATION_PATH
    target.parent.mkdir(parents=True)
    target.write_text(
        '{"tag":"v0.1.0","tag":"v0.2.0"}\n{"tag":"v0.1.0","TAG":"v0.2.0"}\n',
        encoding="utf-8",
    )

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(issue.message for issue in report.issues)
    assert "중복 JSON 키" in messages
    assert "대소문자" in messages


@pytest.mark.parametrize("unsafe_kind", ["symlink", "fifo", "hardlink", "oversize"])
def test_release_ledger_rejects_unsafe_file_types(
    tmp_path: Path,
    unsafe_kind: str,
) -> None:
    target = tmp_path / RELEASE_PUBLICATION_PATH
    target.parent.mkdir(parents=True)
    if unsafe_kind == "symlink":
        outside = tmp_path / "outside.jsonl"
        outside.write_text("\n", encoding="utf-8")
        target.symlink_to(outside)
    elif unsafe_kind == "fifo":
        os.mkfifo(target)
    elif unsafe_kind == "hardlink":
        outside = tmp_path / "outside.jsonl"
        outside.write_text("\n", encoding="utf-8")
        os.link(outside, target)
    else:
        with target.open("wb") as handle:
            handle.truncate(MAX_RELEASE_LEDGER_BYTES + 1)

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert report.issues


def test_release_artifact_and_matrix_hardlinks_are_rejected(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    wheel = tmp_path / "dist/kodfc-0.1.0-py3-none-any.whl"
    os.link(wheel, tmp_path / "wheel-copy.whl")
    matrix = tmp_path / REMOTE_CI_MATRIX_PATH
    os.link(matrix, tmp_path / "matrix-copy.json")
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    messages = " ".join(issue.message for issue in report.issues)
    assert messages.count("hardlink") >= 2


@pytest.mark.parametrize("unsafe_kind", ["symlink", "fifo", "oversize"])
def test_release_artifacts_reject_unsafe_file_types_and_size(
    tmp_path: Path,
    unsafe_kind: str,
) -> None:
    record = _prepare_release_root(tmp_path)
    wheel = tmp_path / "dist/kodfc-0.1.0-py3-none-any.whl"
    wheel.unlink()
    if unsafe_kind == "symlink":
        outside = tmp_path / "outside.whl"
        outside.write_bytes(b"outside")
        wheel.symlink_to(outside)
    elif unsafe_kind == "fifo":
        os.mkfifo(wheel)
    else:
        with wheel.open("wb") as handle:
            handle.truncate(MAX_RELEASE_ARTIFACT_BYTES + 1)
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert any("안전하게 읽을 수 없습니다" in issue.message for issue in report.issues)


def test_invalid_utf8_and_deep_document_are_reported(tmp_path: Path) -> None:
    target = tmp_path / RELEASE_PUBLICATION_PATH
    target.parent.mkdir(parents=True)
    target.write_bytes(b"\xff\xfe\n")
    assert "UTF-8" in validate_release_evidence(tmp_path).issues[0].message

    nested: object = "leaf"
    for _ in range(40):
        nested = {"nested": nested}
    target.write_text(json.dumps(nested), encoding="utf-8")
    assert "중첩 깊이" in validate_release_evidence(tmp_path).issues[0].message


def test_rename_race_is_detected_without_absolute_path_leak(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _write_ledger(tmp_path, [])
    replaced = target.with_name("replaced.jsonl")
    original_read = release_module.os.read
    swapped = False

    def swap_after_read(file_descriptor: int, count: int) -> bytes:
        nonlocal swapped
        payload = original_read(file_descriptor, count)
        if not swapped:
            swapped = True
            target.rename(replaced)
            target.write_text("\n", encoding="utf-8")
        return payload

    monkeypatch.setattr(release_module.os, "read", swap_after_read)

    report = validate_release_evidence(tmp_path)
    rendered = json.dumps(report.as_dict(), ensure_ascii=False)

    assert not report.is_valid
    assert "교체" in rendered or "변경" in rendered
    assert str(tmp_path) not in rendered
