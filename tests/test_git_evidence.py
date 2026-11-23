from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import kodfc.program.git_evidence as git_evidence_module
from kodfc.program.git_evidence import LocalGitEvidence

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _head_commit(repository_root: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository_root), "rev-parse", "HEAD"],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def _initialize_repository(repository: Path) -> str:
    subprocess.run(["git", "init", "--quiet", str(repository)], check=True)
    tracked = repository / "tracked.txt"
    tracked.write_text("tracked\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repository), "add", "tracked.txt"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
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
            "test: create git evidence source",
        ],
        check=True,
    )
    return _head_commit(repository)


def _commit_all(repository: Path, message: str) -> str:
    subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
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
            message,
        ],
        check=True,
    )
    return _head_commit(repository)


def test_local_git_evidence_supports_worktree_metadata_file(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    checkout = tmp_path / "checkout"
    _initialize_repository(repository)
    subprocess.run(
        ["git", "-C", str(repository), "worktree", "add", "--quiet", "--detach", str(checkout)],
        check=True,
    )
    assert (checkout / ".git").is_file()

    verifier = LocalGitEvidence(checkout)

    assert verifier.commit_exists(_head_commit(checkout))


def test_local_git_evidence_caches_commit_and_blob_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verifier = LocalGitEvidence(PROJECT_ROOT)
    commit_sha = _head_commit(PROJECT_ROOT)
    original = LocalGitEvidence._run_git
    calls: list[tuple[str, ...]] = []

    def counted(
        instance: LocalGitEvidence,
        arguments: tuple[str, ...],
    ) -> subprocess.CompletedProcess[bytes] | None:
        calls.append(arguments)
        return original(instance, arguments)

    monkeypatch.setattr(LocalGitEvidence, "_run_git", counted)

    assert verifier.commit_exists(commit_sha)
    assert verifier.commit_exists(commit_sha)
    first_digest = verifier.blob_sha256(commit_sha, "pyproject.toml", max_bytes=1024 * 1024)
    second_digest = verifier.blob_sha256(commit_sha, "pyproject.toml", max_bytes=1024 * 1024)

    assert first_digest is not None
    assert second_digest == first_digest
    assert len(calls) == 3


def test_local_git_evidence_rechecks_metadata_before_cached_result(tmp_path: Path) -> None:
    commit_sha = _initialize_repository(tmp_path)
    verifier = LocalGitEvidence(tmp_path)
    assert verifier.commit_exists(commit_sha)
    metadata = tmp_path / ".git"
    original_metadata = tmp_path / ".git-original"
    metadata.rename(original_metadata)
    metadata.symlink_to(original_metadata, target_is_directory=True)

    assert not verifier.commit_exists(commit_sha)


def test_local_git_evidence_ignores_unrelated_files_in_root_and_metadata(
    tmp_path: Path,
) -> None:
    commit_sha = _initialize_repository(tmp_path)
    verifier = LocalGitEvidence(tmp_path)

    (tmp_path / ".coverage").write_text("", encoding="utf-8")
    (tmp_path / "editor.swp").write_text("x", encoding="utf-8")
    (tmp_path / ".git" / "FETCH_HEAD").write_text("", encoding="utf-8")

    assert verifier.commit_exists(commit_sha)


def test_local_git_evidence_rechecks_metadata_after_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commit_sha = _initialize_repository(tmp_path)
    verifier = LocalGitEvidence(tmp_path)
    original_run = git_evidence_module.subprocess.run
    replaced = False

    def replace_after_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        nonlocal replaced
        result = original_run(*args, **kwargs)
        if not replaced:
            replaced = True
            (tmp_path / ".git").rename(tmp_path / ".git-replaced")
            (tmp_path / ".git").mkdir()
        return result

    monkeypatch.setattr(git_evidence_module.subprocess, "run", replace_after_run)

    assert not verifier.commit_exists(commit_sha)
    assert replaced


def test_local_git_evidence_caps_unique_commit_and_blob_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verifier = LocalGitEvidence(PROJECT_ROOT)
    commit_sha = _head_commit(PROJECT_ROOT)
    original = LocalGitEvidence._run_git
    calls: list[tuple[str, ...]] = []

    def counted(
        instance: LocalGitEvidence,
        arguments: tuple[str, ...],
    ) -> subprocess.CompletedProcess[bytes] | None:
        calls.append(arguments)
        return original(instance, arguments)

    monkeypatch.setattr(LocalGitEvidence, "_run_git", counted)
    monkeypatch.setattr(git_evidence_module, "MAX_UNIQUE_COMMITS_PER_AUDIT", 1)
    monkeypatch.setattr(git_evidence_module, "MAX_UNIQUE_BLOBS_PER_AUDIT", 1)

    assert verifier.commit_exists(commit_sha)
    assert not verifier.commit_exists("f" * 40)
    assert verifier.blob_sha256(commit_sha, "pyproject.toml", max_bytes=1024 * 1024)
    assert verifier.blob_sha256(commit_sha, "README.md", max_bytes=1024 * 1024) is None

    assert len(calls) == 3


def test_attestation_snapshot_requires_clean_post_target_evidence_commit(
    tmp_path: Path,
) -> None:
    target_commit = _initialize_repository(tmp_path)
    gate_path = "evidence/program/monthly-gates.jsonl"
    allowed_paths = frozenset({gate_path, "evidence/program/remote-ci-matrix.json"})

    verifier = LocalGitEvidence(tmp_path)
    assert not verifier.attestation_snapshot_matches(
        target_commit,
        allowed_changed_paths=allowed_paths,
        required_changed_path=gate_path,
    )

    gate = tmp_path / gate_path
    gate.parent.mkdir(parents=True)
    gate.write_text("{}\n", encoding="utf-8")
    _commit_all(tmp_path, "test: record gate evidence")

    verifier = LocalGitEvidence(tmp_path)
    assert verifier.attestation_snapshot_matches(
        target_commit,
        allowed_changed_paths=allowed_paths,
        required_changed_path=gate_path,
    )

    (tmp_path / "tracked.txt").write_text("dirty\n", encoding="utf-8")
    assert not verifier.attestation_snapshot_matches(
        target_commit,
        allowed_changed_paths=allowed_paths,
        required_changed_path=gate_path,
    )


def test_attestation_snapshot_rejects_head_moving_during_the_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target_commit = _initialize_repository(tmp_path)
    gate_path = "evidence/program/monthly-gates.jsonl"
    gate = tmp_path / gate_path
    gate.parent.mkdir(parents=True)
    gate.write_text("{}\n", encoding="utf-8")
    _commit_all(tmp_path, "test: record gate evidence")
    verifier = LocalGitEvidence(tmp_path)
    original = LocalGitEvidence._run_git
    moved = False

    def move_head_after_diff(
        instance: LocalGitEvidence,
        arguments: tuple[str, ...],
    ) -> subprocess.CompletedProcess[bytes] | None:
        nonlocal moved
        result = original(instance, arguments)
        if arguments[0] == "diff" and not moved:
            moved = True
            gate.write_text("{}\n{}\n", encoding="utf-8")
            _commit_all(tmp_path, "test: move HEAD inside the same .git directory")
        return result

    monkeypatch.setattr(LocalGitEvidence, "_run_git", move_head_after_diff)

    assert not verifier.attestation_snapshot_matches(
        target_commit,
        allowed_changed_paths=frozenset({gate_path}),
        required_changed_path=gate_path,
    )
    assert moved


def test_attestation_snapshot_rejects_committed_source_change(tmp_path: Path) -> None:
    target_commit = _initialize_repository(tmp_path)
    gate_path = "evidence/program/monthly-gates.jsonl"
    gate = tmp_path / gate_path
    gate.parent.mkdir(parents=True)
    gate.write_text("{}\n", encoding="utf-8")
    (tmp_path / "tracked.txt").write_text("changed\n", encoding="utf-8")
    _commit_all(tmp_path, "test: mix source and evidence")

    assert not LocalGitEvidence(tmp_path).attestation_snapshot_matches(
        target_commit,
        allowed_changed_paths=frozenset({gate_path}),
        required_changed_path=gate_path,
    )
