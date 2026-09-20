"""실행 증거의 commit과 source blob을 로컬 Git object로 읽기 전용 확인한다."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Final

COMMIT_SHA_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(?!0{40}$)[a-f0-9]{40}$")
# 차가운 CI 디스크의 ``git status --untracked-files=all``도 끝날 수 있는 상한이다.
GIT_COMMAND_TIMEOUT_SECONDS: Final = 10
MAX_GIT_SIZE_OUTPUT_BYTES: Final = 128
MAX_UNIQUE_COMMITS_PER_AUDIT: Final = 16
MAX_UNIQUE_BLOBS_PER_AUDIT: Final = 64
MAX_GIT_PATH_LIST_BYTES: Final = 1024 * 1024
type FileState = tuple[int, int, int, int, int, int, int]


@dataclass(slots=True)
class LocalGitEvidence:
    """명시된 저장소 루트의 Git object만 조회하는 제한된 verifier."""

    repository_root: Path
    _root_state: FileState | None = field(init=False, repr=False)
    _metadata_state: FileState | None = field(init=False, repr=False)
    _commit_cache: dict[str, bool] = field(default_factory=dict, init=False, repr=False)
    _blob_cache: dict[tuple[str, str, int], str | None] = field(
        default_factory=dict,
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        self._root_state, self._metadata_state = self._snapshot_local_metadata()

    def commit_exists(self, commit_sha: str) -> bool:
        """40자리 SHA가 실제 local commit object인지 확인한다."""

        if not self._metadata_is_stable() or COMMIT_SHA_PATTERN.fullmatch(commit_sha) is None:
            return False
        if commit_sha in self._commit_cache:
            return self._commit_cache[commit_sha]
        if len(self._commit_cache) >= MAX_UNIQUE_COMMITS_PER_AUDIT:
            return False
        result = self._run_git(("cat-file", "-t", commit_sha))
        verified = (
            result is not None and result.stdout == b"commit\n" and self._metadata_is_stable()
        )
        self._commit_cache[commit_sha] = verified
        return verified

    def blob_sha256(
        self,
        commit_sha: str,
        artifact_path: str,
        *,
        max_bytes: int,
    ) -> str | None:
        """commit의 상대경로 blob을 제한 크기로 읽어 SHA-256을 반환한다."""

        if (
            not self._metadata_is_stable()
            or COMMIT_SHA_PATTERN.fullmatch(commit_sha) is None
            or not _is_safe_git_path(artifact_path)
            or max_bytes < 0
        ):
            return None
        cache_key = (commit_sha, artifact_path, max_bytes)
        if cache_key in self._blob_cache:
            return self._blob_cache[cache_key]
        if len(self._blob_cache) >= MAX_UNIQUE_BLOBS_PER_AUDIT:
            return None
        object_name = f"{commit_sha}:{artifact_path}"
        size_result = self._run_git(("cat-file", "-s", object_name))
        if size_result is None or len(size_result.stdout) > MAX_GIT_SIZE_OUTPUT_BYTES:
            self._blob_cache[cache_key] = None
            return None
        try:
            size = int(size_result.stdout.strip())
        except ValueError:
            self._blob_cache[cache_key] = None
            return None
        if size < 0 or size > max_bytes:
            self._blob_cache[cache_key] = None
            return None
        blob_result = self._run_git(("cat-file", "blob", object_name))
        if blob_result is None or len(blob_result.stdout) != size or not self._metadata_is_stable():
            self._blob_cache[cache_key] = None
            return None
        digest = f"sha256:{hashlib.sha256(blob_result.stdout).hexdigest()}"
        self._blob_cache[cache_key] = digest
        return digest

    def attestation_snapshot_matches(
        self,
        target_commit_sha: str,
        *,
        allowed_changed_paths: frozenset[str],
        required_changed_path: str,
    ) -> bool:
        """Verify a clean post-target commit that changes only fixed attestations."""

        if (
            not self.commit_exists(target_commit_sha)
            or required_changed_path not in allowed_changed_paths
            or any(not _is_safe_git_path(path) for path in allowed_changed_paths)
        ):
            return False
        head = self._run_git(("rev-parse", "--verify", "HEAD"))
        if head is None or head.stdout.strip() == target_commit_sha.encode("ascii"):
            return False
        if self._run_git(("merge-base", "--is-ancestor", target_commit_sha, "HEAD")) is None:
            return False
        status = self._run_git(("status", "--porcelain=v1", "-z", "--untracked-files=all"))
        if status is None or status.stdout:
            return False
        changed = self._run_git(
            (
                "diff",
                "--name-only",
                "-z",
                "--no-renames",
                f"{target_commit_sha}..HEAD",
                "--",
            )
        )
        if changed is None or len(changed.stdout) > MAX_GIT_PATH_LIST_BYTES:
            return False
        try:
            changed_paths = frozenset(
                path.decode("utf-8") for path in changed.stdout.split(b"\0") if path
            )
        except UnicodeDecodeError:
            return False
        # 디렉터리 identity는 같은 ``.git`` 안에서 HEAD가 움직인 것을 잡지 못한다. 여러 git
        # 명령이 같은 HEAD를 보았는지 끝에서 다시 읽어 확인한다.
        head_after = self._run_git(("rev-parse", "--verify", "HEAD"))
        return (
            head_after is not None
            and head_after.stdout == head.stdout
            and required_changed_path in changed_paths
            and changed_paths.issubset(allowed_changed_paths)
            and all(_is_safe_git_path(path) for path in changed_paths)
            and self._metadata_is_stable()
        )

    def _snapshot_local_metadata(self) -> tuple[FileState | None, FileState | None]:
        try:
            root = self.repository_root.lstat()
            metadata = (self.repository_root / ".git").lstat()
        except OSError:
            return None, None
        if (
            not stat.S_ISDIR(root.st_mode)
            or stat.S_ISLNK(metadata.st_mode)
            or not (stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode))
        ):
            return None, None
        return _file_state(root), _file_state(metadata)

    def _metadata_is_stable(self) -> bool:
        if self._root_state is None or self._metadata_state is None:
            return False
        root_state, metadata_state = self._snapshot_local_metadata()
        return root_state == self._root_state and metadata_state == self._metadata_state

    def _run_git(self, arguments: tuple[str, ...]) -> subprocess.CompletedProcess[bytes] | None:
        if not self._metadata_is_stable():
            return None
        environment = {
            key: value for key, value in os.environ.items() if not key.startswith("GIT_")
        }
        environment.update(
            {
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_NO_LAZY_FETCH": "1",
                "GIT_OPTIONAL_LOCKS": "0",
                "GIT_TERMINAL_PROMPT": "0",
                "LC_ALL": "C",
            }
        )
        command = (
            "git",
            "--no-pager",
            "--no-replace-objects",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(self.repository_root),
            *arguments,
        )
        try:
            result = subprocess.run(
                command,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=GIT_COMMAND_TIMEOUT_SECONDS,
                env=environment,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result if result.returncode == 0 and self._metadata_is_stable() else None


def _is_safe_git_path(value: str) -> bool:
    if not value or len(value) > 4096 or "\\" in value or ":" in value:
        return False
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return False
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and path.parts not in {(), (".",)}
        and ".." not in path.parts
        and path.as_posix() == value
    )


def _file_state(status_result: os.stat_result) -> FileState:
    """저장소 루트와 ``.git``이 검사 도중 교체되지 않았는지 비교할 상태를 돌려준다.

    디렉터리는 장치·inode·종류만 비교한다. 디렉터리의 link 수·크기·mtime·ctime은 편집기
    임시 파일이나 ``FETCH_HEAD`` 같은 무관한 항목이 생기기만 해도 바뀌므로, 포함하면 실재하는
    commit을 없는 것으로 오판한다. gitfile 같은 일반 파일은 내용 변경까지 비교한다.
    """

    if stat.S_ISDIR(status_result.st_mode):
        return (
            status_result.st_dev,
            status_result.st_ino,
            stat.S_IFMT(status_result.st_mode),
            0,
            0,
            0,
            0,
        )
    return (
        status_result.st_dev,
        status_result.st_ino,
        status_result.st_mode,
        status_result.st_nlink,
        status_result.st_size,
        status_result.st_mtime_ns,
        status_result.st_ctime_ns,
    )
