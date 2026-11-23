from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import tarfile
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

import kodfc.program.release_evidence as release_module
import kodfc.release_artifacts as artifact_module
import kodfc.secure_io as secure_io_module
from kodfc.cli import main
from kodfc.program.release_evidence import (
    MAX_RELEASE_ARTIFACT_BYTES,
    MAX_RELEASE_LEDGER_BYTES,
    RELEASE_PUBLICATION_PATH,
    REMOTE_CI_MATRIX_PATH,
    validate_release_evidence,
)

REPOSITORY_URL = "https://github.com/pytorchkr/KoDFC"
TAG = "v0.1.0"
REMOTE_FIXTURE = Path(__file__).parent / "fixtures/remote-ci-matrix.valid.synthetic.json"
PROJECT_ROOT = Path(__file__).parents[1]


def _run_git(root: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ("git", "-C", str(root), *arguments),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _prepare_git(root: Path, *, tag: str = TAG) -> str:
    _run_git(root, "init", "--quiet")
    for relative_path in sorted(artifact_module._REQUIRED_SDIST_FILES - {"PKG-INFO"}):
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative_path in {"catalog/datasets.jsonl", "acceptance/records.jsonl"}:
            payload = b""
        elif relative_path in {"catalog/sources.yaml", "catalog/taxonomy.yaml"}:
            payload = (PROJECT_ROOT / relative_path).read_bytes()
        else:
            payload = b"fixture\n"
        target.write_bytes(payload)
    (root / ".gitignore").write_text("dist/\n", encoding="utf-8")
    _run_git(root, "add", ".")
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
    _run_git(root, "tag", tag)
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


def _commit_post_publication_evidence(root: Path) -> str:
    _run_git(
        root,
        "add",
        REMOTE_CI_MATRIX_PATH,
        RELEASE_PUBLICATION_PATH,
    )
    _run_git(
        root,
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release-test@invalid.test",
        "commit",
        "--quiet",
        "-m",
        "record post-publication evidence",
    )
    return _run_git(root, "rev-parse", "HEAD")


def _matrix(commit_sha: str) -> dict[str, Any]:
    record = json.loads(REMOTE_FIXTURE.read_text(encoding="utf-8"))
    record["commit_sha"] = commit_sha
    record["repository_url"] = REPOSITORY_URL
    for cell in record["cells"]:
        cell["commit_sha"] = commit_sha
    return record


def _write_wheel(path: Path, *, version: str = "0.1.0") -> None:
    metadata = f"Metadata-Version: 2.4\nName: kodfc\nVersion: {version}\n\n".encode()
    dist_info = f"kodfc-{version}.dist-info"
    members = set(artifact_module._REQUIRED_WHEEL_FILES)
    members.update(
        {
            f"{dist_info}/METADATA",
            f"{dist_info}/RECORD",
            f"{dist_info}/WHEEL",
            f"{dist_info}/entry_points.txt",
        }
    )
    with zipfile.ZipFile(path, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(members):
            archive.writestr(name, metadata if name.endswith("/METADATA") else b"fixture\n")


def _write_sdist(
    path: Path,
    *,
    version: str = "0.1.0",
    include_release_ledger: bool = False,
    overrides: dict[str, bytes] | None = None,
) -> None:
    metadata = f"Metadata-Version: 2.4\nName: kodfc\nVersion: {version}\n\n".encode()
    source_root = path.parents[1]
    members = set(artifact_module._REQUIRED_SDIST_FILES) | {".gitignore"}
    if include_release_ledger:
        members.add(RELEASE_PUBLICATION_PATH)
    with tarfile.open(path, mode="w:gz", format=tarfile.PAX_FORMAT) as archive:
        for relative_path in sorted(members):
            if overrides is not None and relative_path in overrides:
                payload = overrides[relative_path]
            elif relative_path == "PKG-INFO":
                payload = metadata
            elif (
                relative_path == RELEASE_PUBLICATION_PATH
                and not (source_root / relative_path).exists()
            ):
                payload = b"fixture\n"
            else:
                payload = (source_root / relative_path).read_bytes()
            info = tarfile.TarInfo(f"kodfc-{version}/{relative_path}")
            info.size = len(payload)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(payload))


def _artifact(filename: str, payload: bytes) -> dict[str, Any]:
    return {
        "filename": filename,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size_bytes": len(payload),
    }


def _prepare_release_root(root: Path, *, tag: str = TAG) -> dict[str, Any]:
    version = tag[1:]
    commit_sha = _prepare_git(root, tag=tag)
    matrix_path = _write_json(root, REMOTE_CI_MATRIX_PATH, _matrix(commit_sha))
    dist = root / "dist"
    dist.mkdir()
    wheel_name = f"kodfc-{version}-py3-none-any.whl"
    sdist_name = f"kodfc-{version}.tar.gz"
    _write_wheel(dist / wheel_name, version=version)
    _write_sdist(dist / sdist_name, version=version)
    wheel_payload = (dist / wheel_name).read_bytes()
    sdist_payload = (dist / sdist_name).read_bytes()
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
        "tag": tag,
        "commit_sha": commit_sha,
        "repository_url": REPOSITORY_URL,
        "tag_url": f"{REPOSITORY_URL}/tree/{tag}",
        "release_url": f"{REPOSITORY_URL}/releases/tag/{tag}",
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


def _refresh_artifact_declarations(root: Path, record: dict[str, Any]) -> None:
    wheel_name = record["artifacts"]["wheel"]["filename"]
    sdist_name = record["artifacts"]["sdist"]["filename"]
    wheel_payload = (root / "dist" / wheel_name).read_bytes()
    sdist_payload = (root / "dist" / sdist_name).read_bytes()
    wheel = _artifact(wheel_name, wheel_payload)
    sdist = _artifact(sdist_name, sdist_payload)
    checksum_payload = (
        f"{wheel['sha256']}  {wheel_name}\n{sdist['sha256']}  {sdist_name}\n"
    ).encode()
    (root / "dist/SHA256SUMS").write_bytes(checksum_payload)
    artifacts = {
        "wheel": wheel,
        "sdist": sdist,
        "checksums": _artifact("SHA256SUMS", checksum_payload),
    }
    record["artifacts"] = artifacts
    record["redownload_verification"]["artifacts"] = deepcopy(artifacts)


def test_missing_release_ledger_is_valid_but_unready(tmp_path: Path) -> None:
    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.accepted_count == 0
    assert report.accepted_tags == ()
    assert report.accepted_commits == ()
    assert report.as_dict()["is_ready"] is False


def test_release_cli_separates_structural_and_strict_modes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["evidence", "release", "--repository-root", str(tmp_path)]) == 0
    structural = json.loads(capsys.readouterr().out)
    assert structural["is_valid"] is True
    assert structural["strict_publication_success"] is False

    assert (
        main(
            [
                "evidence",
                "release",
                "--repository-root",
                str(tmp_path),
                "--strict-publication",
            ]
        )
        == 1
    )
    capsys.readouterr()

    record = _prepare_release_root(tmp_path)
    _write_ledger(tmp_path, [record])
    _commit_post_publication_evidence(tmp_path)
    assert (
        main(
            [
                "evidence",
                "release",
                "--repository-root",
                str(tmp_path),
                "--strict-publication",
            ]
        )
        == 0
    )


def test_dedicated_workflow_redownloads_before_strict_publication_check() -> None:
    ordinary_ci = (PROJECT_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    publication_ci = (PROJECT_ROOT / ".github/workflows/release-publication-verify.yml").read_text(
        encoding="utf-8"
    )

    assert "--strict-publication" not in ordinary_ci
    assert "ref: v0.1.0" not in publication_ci
    assert "fetch-depth: 0" in publication_ci
    assert "게시 후 증거 commit checkout" in publication_ci
    assert "gh release download v0.1.0" in publication_ci
    assert publication_ci.count("gh release download v0.1.0") == 3
    assert "evidence release --repository-root . --strict-publication" in publication_ci
    assert "sdist inspect --dist-dir dist --extract-to .sdist-inspect" in publication_ci
    assert 'repository status --repository-root "$SDIST_ROOT"' in publication_ci
    assert 'repository audit --repository-root "$SDIST_ROOT"' in publication_ci
    assert 'evidence status --repository-root "$SDIST_ROOT"' in publication_ci


def test_complete_release_record_requires_real_git_and_artifacts(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    _write_ledger(tmp_path, [record])
    _commit_post_publication_evidence(tmp_path)

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.accepted_count == 1
    assert report.accepted_tags == (TAG,)
    assert report.accepted_commits == (record["commit_sha"],)
    assert report.is_ready
    assert report.strict_publication_success


def test_only_exact_v0_1_0_counts_toward_roadmap_release(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path, tag="v0.2.0")
    _write_ledger(tmp_path, [record])
    _commit_post_publication_evidence(tmp_path)

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.publication_verification_status == "verified"
    assert report.publication_verified_tags == ("v0.2.0",)
    assert report.accepted_count == 0
    assert not report.is_ready
    assert not report.strict_publication_success


def test_strict_publication_rejects_tag_checkout_and_uncommitted_evidence(
    tmp_path: Path,
) -> None:
    record = _prepare_release_root(tmp_path)
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.publication_verification_status == "failed"
    assert report.accepted_count == 0
    messages = " ".join(issue.message for issue in report.publication_issues)
    assert "tag commit" in messages
    assert "변경 사항이 없는" in messages


def test_strict_publication_rejects_non_evidence_change_after_tag(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    _write_ledger(tmp_path, [record])
    _commit_post_publication_evidence(tmp_path)
    (tmp_path / "README.md").write_text("changed after release\n", encoding="utf-8")
    _run_git(tmp_path, "add", "README.md")
    _run_git(
        tmp_path,
        "-c",
        "user.name=Release Test",
        "-c",
        "user.email=release-test@invalid.test",
        "commit",
        "--quiet",
        "-m",
        "change code snapshot",
    )

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.publication_verification_status == "failed"
    assert report.accepted_count == 0
    assert "고정 program evidence 외" in " ".join(
        issue.message for issue in report.publication_issues
    )


def test_strict_publication_rejects_sdist_with_post_publication_ledger(
    tmp_path: Path,
) -> None:
    record = _prepare_release_root(tmp_path)
    sdist_name = record["artifacts"]["sdist"]["filename"]
    _write_sdist(
        tmp_path / "dist" / sdist_name,
        include_release_ledger=True,
    )
    _refresh_artifact_declarations(tmp_path, record)
    _write_ledger(tmp_path, [record])
    _commit_post_publication_evidence(tmp_path)

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.publication_verification_status == "failed"
    assert report.accepted_count == 0
    messages = " ".join(issue.message for issue in report.publication_issues)
    assert "순환 참조" in messages


def test_strict_publication_rejects_sdist_source_different_from_tag(
    tmp_path: Path,
) -> None:
    record = _prepare_release_root(tmp_path)
    sdist_name = record["artifacts"]["sdist"]["filename"]
    _write_sdist(
        tmp_path / "dist" / sdist_name,
        overrides={"README.md": b"tampered source\n"},
    )
    _refresh_artifact_declarations(tmp_path, record)
    _write_ledger(tmp_path, [record])
    _commit_post_publication_evidence(tmp_path)

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.publication_verification_status == "failed"
    assert report.accepted_count == 0
    assert "tag Git tree" in " ".join(issue.message for issue in report.publication_issues)


@pytest.mark.parametrize("kind", ["wheel", "sdist"])
def test_plaintext_archive_cannot_be_accepted_by_matching_hash_and_size(
    tmp_path: Path,
    kind: str,
) -> None:
    record = _prepare_release_root(tmp_path)
    filename = record["artifacts"][kind]["filename"]
    (tmp_path / "dist" / filename).write_bytes(b"plain text with matching declarations")
    _refresh_artifact_declarations(tmp_path, record)
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.accepted_count == 0
    assert report.publication_verification_status == "failed"
    assert "archive" in " ".join(issue.message for issue in report.publication_issues)


def test_self_declared_release_without_local_state_is_not_accepted(tmp_path: Path) -> None:
    source_root = tmp_path / "source"
    source_root.mkdir()
    record = _prepare_release_root(source_root)
    declared_root = tmp_path / "declared"
    declared_root.mkdir()
    matrix_payload = (source_root / REMOTE_CI_MATRIX_PATH).read_bytes()
    matrix_target = declared_root / REMOTE_CI_MATRIX_PATH
    matrix_target.parent.mkdir(parents=True)
    matrix_target.write_bytes(matrix_payload)
    _write_ledger(declared_root, [record])

    report = validate_release_evidence(declared_root)

    assert report.is_valid
    assert report.accepted_count == 0
    assert report.publication_verification_status == "not_verifiable"
    assert not report.strict_publication_success
    messages = " ".join(issue.message for issue in report.unavailable_reasons)
    assert "Git metadata" in messages
    assert "dist snapshot" in messages


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("repository_url", "http://github.com/pytorchkr/kodfc"),
        ("repository_url", "https://example.com/pytorchkr/kodfc"),
        ("repository_url", "https://github.com/example/kodfc"),
        ("tag_url", "https://user:password@github.com/pytorchkr/kodfc/tree/v0.1.0"),
        ("release_url", "https://github.com/pytorchkr/kodfc/releases/tag/v0.1.0#files"),
        ("release_url", "https://github.com/pytorchkr/kodfc/releases/tag/v0.1.0?token=x"),
        ("release_url", "https://github.com/pytorchkr/k%6Fdfc/releases/tag/v0.1.0"),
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


def test_approval_pull_request_must_belong_to_release_repository(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    record["approval"]["pull_request_url"] = "https://github.com/another/project/pull/41"
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    issue = next(issue for issue in report.issues if "approval.pull_request_url" in issue.location)
    assert "동일 repository" in issue.message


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
    assert "공용 remote CI validator" in messages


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
    record["redownload_verification"]["artifacts"]["wheel"]["sha256"] = "0" * 64
    record["artifacts"]["sdist"]["size_bytes"] += 1
    record["redownload_verification"]["artifacts"]["sdist"]["size_bytes"] += 1
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    messages = " ".join(issue.message for issue in report.publication_issues)
    assert "SHA-256" in messages
    assert "size_bytes" in messages
    assert report.publication_verification_status == "failed"

    (tmp_path / "dist/SHA256SUMS").write_text("not a manifest\n", encoding="utf-8")
    report = validate_release_evidence(tmp_path)
    messages = " ".join(issue.message for issue in report.publication_issues)
    assert "SHA256SUMS" in messages


def test_redownload_declaration_must_equal_publication_declaration(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    record["redownload_verification"]["artifacts"]["checksums"]["size_bytes"] += 1
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert "재다운로드" in " ".join(issue.message for issue in report.issues)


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

    assert report.is_valid
    messages = " ".join(issue.message for issue in report.publication_issues)
    assert "게시 tag" in messages
    assert "Git remote" in messages
    assert "archive" in messages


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
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert report.is_valid
    assert report.publication_verification_status == "failed"
    assert "archive" in " ".join(issue.message for issue in report.publication_issues)


def test_release_matrix_hardlink_is_rejected_by_shared_validator(tmp_path: Path) -> None:
    record = _prepare_release_root(tmp_path)
    matrix = tmp_path / REMOTE_CI_MATRIX_PATH
    os.link(matrix, tmp_path / "matrix-copy.json")
    _write_ledger(tmp_path, [record])

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert "공용 remote CI validator" in " ".join(issue.message for issue in report.issues)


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

    assert report.is_valid
    assert report.accepted_count == 0
    assert report.publication_verification_status == "failed"
    assert report.publication_issues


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
    original_read = secure_io_module.os.read
    swapped = False

    def swap_after_read(file_descriptor: int, count: int) -> bytes:
        nonlocal swapped
        payload = original_read(file_descriptor, count)
        if not swapped:
            swapped = True
            target.rename(replaced)
            target.write_text("\n", encoding="utf-8")
        return payload

    monkeypatch.setattr(secure_io_module.os, "read", swap_after_read)

    report = validate_release_evidence(tmp_path)
    rendered = json.dumps(report.as_dict(), ensure_ascii=False)

    assert not report.is_valid
    assert "교체" in rendered or "변경" in rendered
    assert str(tmp_path) not in rendered


def test_git_blob_oid_matches_git_hash_object_without_a_subprocess(tmp_path: Path) -> None:
    target = tmp_path / "payload.bin"
    target.write_bytes(b"kodfc\n" * 1000)
    expected = subprocess.run(
        ["git", "hash-object", "--no-filters", "--", str(target)],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout.strip()

    assert release_module._git_blob_oid(target, expected_oid=expected) == expected
    assert release_module._git_blob_oid(target, expected_oid="0" * 40) != "0" * 40
    assert release_module._git_blob_oid(target, expected_oid="abc") is None
    assert release_module._git_blob_oid(tmp_path / "missing", expected_oid=expected) is None
