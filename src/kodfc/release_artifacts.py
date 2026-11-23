"""KODFC release artifact checksum and package-layout verifier.

This module intentionally uses only the Python standard library so a built
artifact can be checked before installing the project itself and the release
evidence validator can share the exact same archive checks.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import re
import stat
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from email.parser import BytesParser
from email.policy import compat32
from pathlib import Path
from typing import BinaryIO

MANIFEST_FILENAME = "SHA256SUMS"
UV_DIST_MARKER_FILENAME = ".gitignore"
POST_PUBLICATION_RELEASE_LEDGER_PATH = "evidence/program/release-publications.jsonl"
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ARCHIVE_MEMBERS = 20_000
MAX_ARCHIVE_FILE_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_TOTAL_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_PHYSICAL_BYTES = 512 * 1024 * 1024
MAX_METADATA_BYTES = 1024 * 1024
COPY_CHUNK_BYTES = 1024 * 1024
EXTRACT_DIRECTORY_MODE = 0o755
EXTRACT_FILE_MODE = 0o644

_DIGEST_LINE = re.compile(r"(?P<digest>[0-9a-f]{64})  (?P<name>[A-Za-z0-9][A-Za-z0-9._+!-]*)")
_WHEEL_NAME = re.compile(
    r"kodfc-(?P<version>[0-9A-Za-z][0-9A-Za-z._+!]*)-"
    r"[0-9A-Za-z_.]+-[0-9A-Za-z_.]+-[0-9A-Za-z_.]+\.whl"
)
_SDIST_NAME = re.compile(r"kodfc-(?P<version>[0-9A-Za-z][0-9A-Za-z._+!]*)\.tar\.gz")
_ARCHIVE_SEGMENT = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9._+!-]*|\.[A-Za-z0-9_][A-Za-z0-9._+!-]*)")

_REQUIRED_SDIST_FILES = frozenset(
    {
        "CHANGELOG.md",
        "PKG-INFO",
        "README.md",
        "SECURITY.md",
        "pyproject.toml",
        "acceptance/README.md",
        "acceptance/records.jsonl",
        "cards/README.md",
        "catalog/README.md",
        "catalog/datasets.jsonl",
        "catalog/sources.yaml",
        "catalog/taxonomy.yaml",
        "docs/program-evidence.md",
        "docs/end-to-end-tutorial.md",
        "docs/release-evidence.md",
        "docs/roadmap-readiness.md",
        "examples/end-to-end/nia-aihub-catalog.synthetic.csv",
        "examples/pytorch/README.md",
        "evidence/program/README.md",
        "docs/known-limitations.md",
        "docs/maintenance-security-policy.md",
        "docs/release-checklist.md",
        "reports/README.md",
        "schemas/acceptance-record.schema.json",
        "schemas/adapter-approval-record.schema.json",
        "schemas/dataset-catalog.schema.json",
        "schemas/external-user-session.schema.json",
        "schemas/fitness-card.schema.json",
        "schemas/monthly-gate-manifest.schema.json",
        "schemas/profile-report.schema.json",
        "schemas/pytorch-run-report.schema.json",
        "schemas/release-publication-record.schema.json",
        "schemas/remote-ci-matrix-record.schema.json",
        "schemas/analysis-candidate-record.schema.json",
        "schemas/local-input.schema.json",
        "schemas/cpu-baseline.schema.json",
        "docs/local-input-contract.md",
        "docs/local-workflow.md",
        "scripts/poc_workflow_agent.py",
        "src/kodfc/local_input.py",
        "src/kodfc/local_workflow.py",
        "src/kodfc/cpu_baseline.py",
        "scripts/release_artifacts.py",
        "scripts/smoke_installed_mcp.py",
        "src/kodfc/release_artifacts.py",
        "src/kodfc/program/release_evidence.py",
        "src/kodfc/program/evidence_references.py",
        "src/kodfc/program/git_evidence.py",
        "src/kodfc/json_safety.py",
        "src/kodfc/program/remote_ci.py",
        "src/kodfc/program/roadmap_readiness.py",
        "src/kodfc/timestamps.py",
    }
)
_REQUIRED_WHEEL_FILES = frozenset(
    {
        "kodfc/__init__.py",
        "kodfc/cli.py",
        "kodfc/catalog_links.py",
        "kodfc/program/execution_evidence.py",
        "kodfc/program/evidence_references.py",
        "kodfc/program/git_evidence.py",
        "kodfc/json_safety.py",
        "kodfc/mcp_server.py",
        "kodfc/program/program_evidence.py",
        "kodfc/pytorch_run_invariants.py",
        "kodfc/release_artifacts.py",
        "kodfc/program/release_evidence.py",
        "kodfc/program/remote_ci.py",
        "kodfc/program/roadmap_readiness.py",
        "kodfc/timestamps.py",
        "kodfc/schemas/acceptance-record.schema.json",
        "kodfc/schemas/adapter-approval-record.schema.json",
        "kodfc/schemas/dataset-catalog.schema.json",
        "kodfc/schemas/external-user-session.schema.json",
        "kodfc/schemas/fitness-card.schema.json",
        "kodfc/schemas/monthly-gate-manifest.schema.json",
        "kodfc/schemas/profile-report.schema.json",
        "kodfc/schemas/pytorch-run-report.schema.json",
        "kodfc/schemas/release-publication-record.schema.json",
        "kodfc/schemas/remote-ci-matrix-record.schema.json",
        "kodfc/schemas/analysis-candidate-record.schema.json",
        "kodfc/schemas/local-input.schema.json",
        "kodfc/schemas/cpu-baseline.schema.json",
        "kodfc/local_input.py",
        "kodfc/local_workflow.py",
        "kodfc/cpu_baseline.py",
    }
)


class ReleaseArtifactError(ValueError):
    """Raised when release artifacts are incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class ArtifactInspection:
    """One immutable archive descriptor's identity, digest, and verified layout."""

    kind: str
    version: str
    sha256: str
    size_bytes: int
    extracted_root: Path | None = None
    contains_post_publication_release_ledger: bool = False


@dataclass(frozen=True, slots=True)
class ChecksumManifestInspection:
    """One stable SHA256SUMS descriptor and its canonical entries."""

    sha256: str
    size_bytes: int
    entries: tuple[tuple[str, str], ...]


def _snapshot(stat_result: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        stat_result.st_dev,
        stat_result.st_ino,
        stat_result.st_nlink,
        stat_result.st_mode,
        stat_result.st_size,
        stat_result.st_mtime_ns,
        stat_result.st_ctime_ns,
    )


@contextmanager
def _open_regular_file(path: Path) -> Iterator[tuple[BinaryIO, os.stat_result]]:
    no_follow = getattr(os, "O_NOFOLLOW", None)
    non_block = getattr(os, "O_NONBLOCK", None)
    if not isinstance(no_follow, int) or not isinstance(non_block, int):
        raise ReleaseArtifactError("안전한 no-follow 파일 열기를 지원하지 않는 환경입니다")
    try:
        path_before = path.lstat()
    except OSError as error:
        raise ReleaseArtifactError(f"일반 파일 상태를 확인할 수 없습니다: {path.name}") from error
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | no_follow | non_block
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise ReleaseArtifactError(f"일반 파일을 안전하게 열 수 없습니다: {path.name}") from error

    stream = os.fdopen(descriptor, "rb")
    try:
        before = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or _snapshot(path_before) != _snapshot(before)
        ):
            raise ReleaseArtifactError(
                f"hardlink·symlink가 아닌 변경되지 않은 일반 파일만 허용됩니다: {path.name}"
            )
        yield stream, before
        after = os.fstat(stream.fileno())
        if _snapshot(after) != _snapshot(before):
            raise ReleaseArtifactError(f"검사 중 파일이 변경되었습니다: {path.name}")
        try:
            path_after = path.lstat()
        except OSError as error:
            raise ReleaseArtifactError(
                f"검사 중 파일 경로가 변경되었습니다: {path.name}"
            ) from error
        if _snapshot(path_after) != _snapshot(after):
            raise ReleaseArtifactError(f"검사 중 파일 경로가 교체되었습니다: {path.name}")
    finally:
        stream.close()


def _require_directory(path: Path) -> Path:
    try:
        status = path.lstat()
    except OSError as error:
        raise ReleaseArtifactError(f"디렉터리를 찾을 수 없습니다: {path}") from error
    if not stat.S_ISDIR(status.st_mode) or path.is_symlink():
        raise ReleaseArtifactError(f"심볼릭 링크가 아닌 디렉터리여야 합니다: {path}")
    return path


def _require_archive_physical_size(status: os.stat_result, filename: str) -> None:
    if status.st_size <= 0 or status.st_size > MAX_ARCHIVE_PHYSICAL_BYTES:
        raise ReleaseArtifactError(
            f"압축 아티팩트 실제 크기가 허용 범위를 벗어났습니다: {filename}"
        )


def _precheck_archive_path(path: Path) -> None:
    try:
        status = path.lstat()
    except OSError as error:
        raise ReleaseArtifactError(
            f"압축 아티팩트 상태를 확인할 수 없습니다: {path.name}"
        ) from error
    if not stat.S_ISREG(status.st_mode) or path.is_symlink():
        raise ReleaseArtifactError(f"압축 아티팩트는 일반 파일이어야 합니다: {path.name}")
    _require_archive_physical_size(status, path.name)


def _artifact_kind_and_version(filename: str) -> tuple[str, str]:
    wheel_match = _WHEEL_NAME.fullmatch(filename)
    if wheel_match is not None:
        return "wheel", wheel_match.group("version")
    sdist_match = _SDIST_NAME.fullmatch(filename)
    if sdist_match is not None:
        return "sdist", sdist_match.group("version")
    raise ReleaseArtifactError(
        f"dist에는 KODFC wheel, sdist, uv .gitignore와 SHA256SUMS만 허용됩니다: {filename!r}"
    )


def _discover_artifacts(dist_dir: Path) -> tuple[Path, ...]:
    directory = _require_directory(dist_dir)
    artifacts: list[Path] = []
    kinds: set[str] = set()
    versions: set[str] = set()

    try:
        children = sorted(directory.iterdir(), key=lambda path: path.name)
    except OSError as error:
        raise ReleaseArtifactError(f"dist 디렉터리를 읽을 수 없습니다: {directory}") from error

    for child in children:
        if child.name == UV_DIST_MARKER_FILENAME:
            with _open_regular_file(child) as (stream, status):
                if status.st_size != 1 or stream.read(2) != b"*":
                    raise ReleaseArtifactError("uv dist .gitignore의 내용이 예상값과 다릅니다")
            continue
        if child.name == MANIFEST_FILENAME:
            try:
                manifest_status = child.lstat()
            except OSError as error:
                raise ReleaseArtifactError("SHA256SUMS 상태를 확인할 수 없습니다") from error
            if not stat.S_ISREG(manifest_status.st_mode) or child.is_symlink():
                raise ReleaseArtifactError("SHA256SUMS는 심볼릭 링크가 아닌 일반 파일이어야 합니다")
            continue

        kind, version = _artifact_kind_and_version(child.name)
        try:
            child_status = child.lstat()
        except OSError as error:
            raise ReleaseArtifactError(
                f"아티팩트 상태를 확인할 수 없습니다: {child.name}"
            ) from error
        if not stat.S_ISREG(child_status.st_mode) or child.is_symlink():
            raise ReleaseArtifactError(f"아티팩트는 일반 파일이어야 합니다: {child.name}")
        _require_archive_physical_size(child_status, child.name)
        artifacts.append(child)
        kinds.add(kind)
        versions.add(version)

    missing_kinds = {"wheel", "sdist"} - kinds
    if missing_kinds:
        rendered = ", ".join(sorted(missing_kinds))
        raise ReleaseArtifactError(f"필수 배포 아티팩트가 없습니다: {rendered}")
    if len(versions) != 1:
        raise ReleaseArtifactError("dist의 wheel과 sdist 버전이 서로 다릅니다")
    return tuple(artifacts)


def _sha256(path: Path) -> str:
    digest, _ = hash_regular_file(path, max_bytes=MAX_ARCHIVE_PHYSICAL_BYTES)
    return digest


def hash_regular_file(path: Path, *, max_bytes: int) -> tuple[str, int]:
    """Return a streaming SHA-256 and size for one stable, unlinked regular file."""

    digest = hashlib.sha256()
    with _open_regular_file(path) as (stream, status):
        if status.st_size <= 0 or status.st_size > max_bytes:
            raise ReleaseArtifactError(f"파일 크기가 허용 범위를 벗어났습니다: {path.name}")
        total = 0
        while chunk := stream.read(COPY_CHUNK_BYTES):
            total += len(chunk)
            if total > max_bytes or total > status.st_size:
                raise ReleaseArtifactError(f"파일 크기가 검사 중 한도를 벗어났습니다: {path.name}")
            digest.update(chunk)
        if total != status.st_size:
            raise ReleaseArtifactError(f"파일 크기가 선언과 다릅니다: {path.name}")
    return digest.hexdigest(), total


def _hash_open_stream(
    stream: BinaryIO,
    status: os.stat_result,
    *,
    max_bytes: int,
    filename: str,
) -> tuple[str, int]:
    digest = hashlib.sha256()
    if status.st_size <= 0 or status.st_size > max_bytes:
        raise ReleaseArtifactError(f"파일 크기가 허용 범위를 벗어났습니다: {filename}")
    total = 0
    while chunk := stream.read(COPY_CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes or total > status.st_size:
            raise ReleaseArtifactError(f"파일 크기가 검사 중 한도를 벗어났습니다: {filename}")
        digest.update(chunk)
    if total != status.st_size:
        raise ReleaseArtifactError(f"파일 크기가 선언과 다릅니다: {filename}")
    stream.seek(0)
    return digest.hexdigest(), total


def write_checksums(dist_dir: Path) -> Path:
    """Write a deterministic SHA256SUMS for every artifact in *dist_dir*."""

    directory = _require_directory(dist_dir)
    artifacts = _discover_artifacts(directory)
    lines = [f"{_sha256(path)}  {path.name}\n" for path in artifacts]
    manifest_path = directory / MANIFEST_FILENAME

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{MANIFEST_FILENAME}.", suffix=".tmp", dir=directory
    )
    temporary_path = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o644)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write("".join(lines).encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, manifest_path)
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        temporary_path.unlink(missing_ok=True)
        raise
    return manifest_path


def inspect_checksum_manifest(path: Path) -> ChecksumManifestInspection:
    """Hash and parse one canonical SHA256SUMS through the same descriptor."""

    with _open_regular_file(path) as (stream, status):
        if status.st_size <= 0 or status.st_size > MAX_MANIFEST_BYTES:
            raise ReleaseArtifactError("SHA256SUMS 크기가 허용 범위를 벗어났습니다")
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) != status.st_size:
            raise ReleaseArtifactError("SHA256SUMS 크기가 선언과 다릅니다")

    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as error:
        raise ReleaseArtifactError("SHA256SUMS는 ASCII 텍스트여야 합니다") from error
    if not text.endswith("\n") or "\r" in text:
        raise ReleaseArtifactError("SHA256SUMS는 LF로 끝나는 정규 형식이어야 합니다")

    parsed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        match = _DIGEST_LINE.fullmatch(line)
        if match is None:
            raise ReleaseArtifactError("SHA256SUMS 행 형식이 올바르지 않습니다")
        digest = match.group("digest")
        filename = match.group("name")
        _artifact_kind_and_version(filename)
        if filename in seen:
            raise ReleaseArtifactError(f"SHA256SUMS에 중복 파일명이 있습니다: {filename}")
        seen.add(filename)
        parsed.append((filename, digest))

    if [name for name, _ in parsed] != sorted(seen):
        raise ReleaseArtifactError("SHA256SUMS 파일명은 오름차순이어야 합니다")
    canonical = "".join(f"{digest}  {name}\n" for name, digest in parsed)
    if text != canonical:
        raise ReleaseArtifactError("SHA256SUMS가 결정적 정규 형식이 아닙니다")
    return ChecksumManifestInspection(
        sha256=hashlib.sha256(raw).hexdigest(),
        size_bytes=len(raw),
        entries=tuple(parsed),
    )


def _read_manifest(path: Path) -> tuple[tuple[str, str], ...]:
    return inspect_checksum_manifest(path).entries


def verify_checksums(dist_dir: Path) -> None:
    """Strictly verify SHA256SUMS and reject missing or extra artifacts."""

    directory = _require_directory(dist_dir)
    artifacts = _discover_artifacts(directory)
    manifest_path = directory / MANIFEST_FILENAME
    if not manifest_path.exists():
        raise ReleaseArtifactError("SHA256SUMS가 없습니다")
    entries = _read_manifest(manifest_path)

    actual_names = {path.name for path in artifacts}
    recorded_names = {name for name, _ in entries}
    missing = sorted(recorded_names - actual_names)
    extra = sorted(actual_names - recorded_names)
    if missing:
        raise ReleaseArtifactError(f"SHA256SUMS에만 있는 아티팩트: {', '.join(missing)}")
    if extra:
        raise ReleaseArtifactError(f"SHA256SUMS에 없는 아티팩트: {', '.join(extra)}")

    paths_by_name = {path.name: path for path in artifacts}
    for filename, expected_digest in entries:
        actual_digest = _sha256(paths_by_name[filename])
        if not hmac.compare_digest(actual_digest, expected_digest):
            raise ReleaseArtifactError(f"SHA-256 불일치: {filename}")


def _safe_archive_name(raw_name: str, *, directory: bool) -> tuple[str, ...]:
    name = raw_name[:-1] if directory and raw_name.endswith("/") else raw_name
    if not name or name.startswith("/") or "\\" in name or "//" in name:
        raise ReleaseArtifactError(f"안전하지 않은 아카이브 경로: {raw_name!r}")
    if any(ord(character) < 32 or ord(character) == 127 for character in name):
        raise ReleaseArtifactError(f"제어 문자가 있는 아카이브 경로: {raw_name!r}")
    segments = tuple(name.split("/"))
    if any(segment in {"", ".", ".."} for segment in segments):
        raise ReleaseArtifactError(f"경로 이탈 가능성이 있는 아카이브 경로: {raw_name!r}")
    if any(_ARCHIVE_SEGMENT.fullmatch(segment) is None for segment in segments):
        raise ReleaseArtifactError(f"허용되지 않은 아카이브 경로 문자: {raw_name!r}")
    return segments


def _validate_tree(entries: dict[str, bool]) -> None:
    casefold_paths: dict[str, str] = {}
    for path in entries:
        segments = path.split("/")
        for index in range(1, len(segments) + 1):
            prefix = "/".join(segments[:index])
            folded = prefix.casefold()
            previous = casefold_paths.setdefault(folded, prefix)
            if previous != prefix:
                raise ReleaseArtifactError(
                    f"대소문자 비구분 파일시스템에서 충돌하는 아카이브 경로: {previous}, {prefix}"
                )

    file_paths = {path for path, is_directory in entries.items() if not is_directory}
    for path in entries:
        segments = path.split("/")
        for index in range(1, len(segments)):
            ancestor = "/".join(segments[:index])
            if ancestor in file_paths:
                raise ReleaseArtifactError(f"파일 아래에 멤버가 있는 아카이브입니다: {ancestor}")


def _inspect_tar_members(
    archive: tarfile.TarFile, *, expected_version: str
) -> tuple[str, tuple[tarfile.TarInfo, ...], bool]:
    entries: dict[str, bool] = {}
    members: list[tarfile.TarInfo] = []
    total_size = 0
    roots: set[str] = set()

    for member in archive:
        if len(members) >= MAX_ARCHIVE_MEMBERS:
            raise ReleaseArtifactError("sdist 멤버 수가 허용 한도를 넘었습니다")
        if not (member.isdir() or member.isreg()):
            raise ReleaseArtifactError(
                f"sdist에는 일반 파일과 디렉터리만 허용됩니다: {member.name}"
            )
        segments = _safe_archive_name(member.name, directory=member.isdir())
        normalized = "/".join(segments)
        if normalized in entries:
            raise ReleaseArtifactError(f"sdist에 중복 경로가 있습니다: {normalized}")
        if member.size < 0 or member.size > MAX_ARCHIVE_FILE_BYTES:
            raise ReleaseArtifactError(f"sdist 멤버 크기가 허용 범위를 벗어났습니다: {normalized}")
        total_size += member.size
        if total_size > MAX_ARCHIVE_TOTAL_BYTES:
            raise ReleaseArtifactError("sdist 전체 압축 해제 크기가 허용 한도를 넘었습니다")
        entries[normalized] = member.isdir()
        members.append(member)
        roots.add(segments[0])

    if len(roots) != 1:
        raise ReleaseArtifactError("sdist는 하나의 최상위 디렉터리만 가져야 합니다")
    root = next(iter(roots))
    if root != f"kodfc-{expected_version}":
        raise ReleaseArtifactError("sdist 최상위 디렉터리가 아티팩트 버전과 일치하지 않습니다")
    _validate_tree(entries)

    relative_files = {
        path.removeprefix(f"{root}/")
        for path, is_directory in entries.items()
        if not is_directory and path.startswith(f"{root}/")
    }
    missing = sorted(_REQUIRED_SDIST_FILES - relative_files)
    if missing:
        raise ReleaseArtifactError(f"sdist 필수 파일이 없습니다: {', '.join(missing)}")
    return (
        root,
        tuple(members),
        POST_PUBLICATION_RELEASE_LEDGER_PATH in relative_files,
    )


def _validate_package_metadata(
    payload: bytes,
    *,
    expected_version: str,
    source: str,
) -> None:
    """Require a single exact project name and version in core metadata."""

    if len(payload) > MAX_METADATA_BYTES:
        raise ReleaseArtifactError(f"{source} metadata가 허용 크기를 초과합니다")
    try:
        message = BytesParser(policy=compat32).parsebytes(payload)
    except (ValueError, UnicodeError) as error:
        raise ReleaseArtifactError(f"{source} metadata를 해석할 수 없습니다") from error
    names = message.get_all("Name", [])
    versions = message.get_all("Version", [])
    if names != ["kodfc"]:
        raise ReleaseArtifactError(f"{source} metadata Name은 정확히 'kodfc'여야 합니다")
    if versions != [expected_version]:
        raise ReleaseArtifactError(
            f"{source} metadata Version은 아티팩트 버전 {expected_version!r}과 같아야 합니다"
        )


def _read_tar_metadata(archive: tarfile.TarFile, member: tarfile.TarInfo) -> bytes:
    if member.size > MAX_METADATA_BYTES:
        raise ReleaseArtifactError("sdist PKG-INFO가 허용 크기를 초과합니다")
    source = archive.extractfile(member)
    if source is None:
        raise ReleaseArtifactError("sdist PKG-INFO를 읽을 수 없습니다")
    try:
        payload = source.read(MAX_METADATA_BYTES + 1)
        if len(payload) != member.size:
            raise ReleaseArtifactError("sdist PKG-INFO 크기가 선언과 다릅니다")
        return payload
    finally:
        source.close()


@contextmanager
def _open_safe_directory_chain(base: Path, segments: tuple[str, ...]) -> Iterator[int]:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_DIRECTORY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(base, flags)
    except OSError as error:
        raise ReleaseArtifactError(f"추출 디렉터리를 안전하게 열 수 없습니다: {base}") from error

    try:
        for segment in segments:
            try:
                os.mkdir(segment, EXTRACT_DIRECTORY_MODE, dir_fd=descriptor)
            except FileExistsError:
                pass
            try:
                child_descriptor = os.open(segment, flags, dir_fd=descriptor)
            except OSError as error:
                raise ReleaseArtifactError(
                    f"추출 경로의 디렉터리가 안전하지 않습니다: {segment}"
                ) from error
            child_status = os.fstat(child_descriptor)
            if not stat.S_ISDIR(child_status.st_mode):
                os.close(child_descriptor)
                raise ReleaseArtifactError("추출 경로에 디렉터리가 아닌 항목이 있습니다")
            os.fchmod(child_descriptor, EXTRACT_DIRECTORY_MODE)
            os.close(descriptor)
            descriptor = child_descriptor
        status = os.fstat(descriptor)
        if not stat.S_ISDIR(status.st_mode):
            raise ReleaseArtifactError("추출 경로에 디렉터리가 아닌 항목이 있습니다")
        os.fchmod(descriptor, EXTRACT_DIRECTORY_MODE)
        yield descriptor
    finally:
        os.close(descriptor)


def _copy_tar_file(
    archive: tarfile.TarFile,
    member: tarfile.TarInfo,
    *,
    filename: str,
    parent_descriptor: int,
) -> None:
    source = archive.extractfile(member)
    if source is None:
        raise ReleaseArtifactError(f"sdist 파일을 읽을 수 없습니다: {member.name}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(
            filename,
            flags,
            EXTRACT_FILE_MODE,
            dir_fd=parent_descriptor,
        )
    except OSError as error:
        raise ReleaseArtifactError(
            f"sdist 파일을 안전하게 만들 수 없습니다: {member.name}"
        ) from error

    written = 0
    descriptor_open = True
    try:
        os.fchmod(descriptor, EXTRACT_FILE_MODE)
        destination_stream = os.fdopen(descriptor, "wb")
        descriptor_open = False
        with destination_stream as destination:
            while chunk := source.read(COPY_CHUNK_BYTES):
                written += len(chunk)
                if written > member.size:
                    raise ReleaseArtifactError(f"sdist 멤버 크기가 선언과 다릅니다: {member.name}")
                destination.write(chunk)
        if written != member.size:
            raise ReleaseArtifactError(f"sdist 멤버 크기가 선언과 다릅니다: {member.name}")
    finally:
        if descriptor_open:
            os.close(descriptor)
        source.close()


def _extract_validated_sdist(
    archive: tarfile.TarFile,
    members: tuple[tarfile.TarInfo, ...],
    *,
    root: str,
    extract_to: Path,
) -> Path:
    if extract_to.exists() or extract_to.is_symlink():
        raise ReleaseArtifactError(f"추출 대상은 존재하지 않아야 합니다: {extract_to}")
    try:
        extract_to.mkdir(parents=True, exist_ok=False, mode=EXTRACT_DIRECTORY_MODE)
    except OSError as error:
        raise ReleaseArtifactError(f"추출 디렉터리를 만들 수 없습니다: {extract_to}") from error

    with _open_safe_directory_chain(extract_to, ()):
        pass

    for member in sorted(members, key=lambda item: (item.name.count("/"), item.name)):
        segments = _safe_archive_name(member.name, directory=member.isdir())
        if member.isdir():
            with _open_safe_directory_chain(extract_to, segments):
                pass
            continue
        with _open_safe_directory_chain(extract_to, segments[:-1]) as parent_descriptor:
            _copy_tar_file(
                archive,
                member,
                filename=segments[-1],
                parent_descriptor=parent_descriptor,
            )
    return extract_to / root


def _inspect_sdist_stream(
    stream: BinaryIO,
    *,
    filename: str,
    version: str,
    extract_to: Path | None,
) -> tuple[Path | None, bool]:
    try:
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            root, members, contains_release_ledger = _inspect_tar_members(
                archive,
                expected_version=version,
            )
            pkg_info = next(
                (member for member in members if member.name == f"{root}/PKG-INFO"),
                None,
            )
            if pkg_info is None:
                raise ReleaseArtifactError("sdist PKG-INFO가 없습니다")
            _validate_package_metadata(
                _read_tar_metadata(archive, pkg_info),
                expected_version=version,
                source="sdist PKG-INFO",
            )
            if extract_to is not None:
                return (
                    _extract_validated_sdist(
                        archive,
                        members,
                        root=root,
                        extract_to=extract_to,
                    ),
                    contains_release_ledger,
                )
    except (tarfile.TarError, EOFError, OSError) as error:
        raise ReleaseArtifactError(f"sdist를 안전하게 검사할 수 없습니다: {filename}") from error
    return None, contains_release_ledger


def inspect_sdist(sdist_path: Path, *, extract_to: Path | None = None) -> Path | None:
    """Inspect an sdist layout and optionally extract it without archive links."""

    inspection = inspect_and_hash_artifact(sdist_path, extract_to=extract_to)
    if inspection.kind != "sdist":
        raise ReleaseArtifactError(f"sdist 파일명이 아닙니다: {sdist_path.name}")
    return inspection.extracted_root


def _inspect_wheel_stream(stream: BinaryIO, *, filename: str, version: str) -> None:
    try:
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                raise ReleaseArtifactError("wheel 멤버 수가 허용 한도를 넘었습니다")
            entries: dict[str, bool] = {}
            total_size = 0
            for info in infos:
                is_directory = info.is_dir()
                segments = _safe_archive_name(info.filename, directory=is_directory)
                normalized = "/".join(segments)
                if normalized in entries:
                    raise ReleaseArtifactError(f"wheel에 중복 경로가 있습니다: {normalized}")
                if info.flag_bits & 0x1:
                    raise ReleaseArtifactError(
                        f"암호화된 wheel 멤버는 허용되지 않습니다: {normalized}"
                    )
                unix_mode = (info.external_attr >> 16) & 0xFFFF
                file_type = stat.S_IFMT(unix_mode)
                if file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
                    raise ReleaseArtifactError(
                        f"wheel에는 일반 파일과 디렉터리만 허용됩니다: {normalized}"
                    )
                if info.file_size < 0 or info.file_size > MAX_ARCHIVE_FILE_BYTES:
                    raise ReleaseArtifactError(
                        f"wheel 멤버 크기가 허용 범위를 벗어났습니다: {normalized}"
                    )
                total_size += info.file_size
                if total_size > MAX_ARCHIVE_TOTAL_BYTES:
                    raise ReleaseArtifactError("wheel 압축 해제 크기가 허용 한도를 넘었습니다")
                entries[normalized] = is_directory

            _validate_tree(entries)
            files = {path for path, is_directory in entries.items() if not is_directory}
            missing = sorted(_REQUIRED_WHEEL_FILES - files)
            if missing:
                raise ReleaseArtifactError(f"wheel 필수 파일이 없습니다: {', '.join(missing)}")

            dist_info_roots = {
                path.split("/", maxsplit=1)[0]
                for path in files
                if path.split("/", maxsplit=1)[0].endswith(".dist-info")
            }
            if len(dist_info_roots) != 1:
                raise ReleaseArtifactError("wheel에는 하나의 .dist-info 디렉터리가 필요합니다")
            dist_info = next(iter(dist_info_roots))
            if dist_info != f"kodfc-{version}.dist-info":
                raise ReleaseArtifactError(
                    "wheel .dist-info 디렉터리가 아티팩트 이름·버전과 일치하지 않습니다"
                )
            required_metadata = {
                f"{dist_info}/METADATA",
                f"{dist_info}/RECORD",
                f"{dist_info}/WHEEL",
                f"{dist_info}/entry_points.txt",
            }
            missing_metadata = sorted(required_metadata - files)
            if missing_metadata:
                raise ReleaseArtifactError(
                    f"wheel 메타데이터 파일이 없습니다: {', '.join(missing_metadata)}"
                )

            metadata_info = next(info for info in infos if info.filename == f"{dist_info}/METADATA")
            if metadata_info.file_size > MAX_METADATA_BYTES:
                raise ReleaseArtifactError("wheel METADATA가 허용 크기를 초과합니다")
            with archive.open(metadata_info, mode="r") as metadata_stream:
                metadata_payload = metadata_stream.read(MAX_METADATA_BYTES + 1)
            if len(metadata_payload) != metadata_info.file_size:
                raise ReleaseArtifactError("wheel METADATA 크기가 선언과 다릅니다")
            _validate_package_metadata(
                metadata_payload,
                expected_version=version,
                source="wheel METADATA",
            )

            for info in infos:
                if info.is_dir():
                    continue
                with archive.open(info, mode="r") as member_stream:
                    read_size = 0
                    while chunk := member_stream.read(COPY_CHUNK_BYTES):
                        read_size += len(chunk)
                        if read_size > info.file_size:
                            raise ReleaseArtifactError(
                                f"wheel 멤버 크기가 선언과 다릅니다: {info.filename}"
                            )
                    if read_size != info.file_size:
                        raise ReleaseArtifactError(
                            f"wheel 멤버 크기가 선언과 다릅니다: {info.filename}"
                        )
    except (zipfile.BadZipFile, EOFError, OSError) as error:
        raise ReleaseArtifactError(f"wheel을 안전하게 검사할 수 없습니다: {filename}") from error


def inspect_and_hash_artifact(
    artifact_path: Path,
    *,
    extract_to: Path | None = None,
) -> ArtifactInspection:
    """Hash and inspect one wheel or sdist through the same stable descriptor."""

    kind, version = _artifact_kind_and_version(artifact_path.name)
    if extract_to is not None and kind != "sdist":
        raise ReleaseArtifactError("wheel은 extract_to 검사를 지원하지 않습니다")
    _precheck_archive_path(artifact_path)
    with _open_regular_file(artifact_path) as (stream, status):
        _require_archive_physical_size(status, artifact_path.name)
        digest, size_bytes = _hash_open_stream(
            stream,
            status,
            max_bytes=MAX_ARCHIVE_PHYSICAL_BYTES,
            filename=artifact_path.name,
        )
        extracted_root = None
        contains_release_ledger = False
        if kind == "wheel":
            _inspect_wheel_stream(stream, filename=artifact_path.name, version=version)
        else:
            extracted_root, contains_release_ledger = _inspect_sdist_stream(
                stream,
                filename=artifact_path.name,
                version=version,
                extract_to=extract_to,
            )
    return ArtifactInspection(
        kind=kind,
        version=version,
        sha256=digest,
        size_bytes=size_bytes,
        extracted_root=extracted_root,
        contains_post_publication_release_ledger=contains_release_ledger,
    )


def inspect_wheel(wheel_path: Path) -> None:
    """Inspect one wheel and bind its metadata name/version to its filename."""

    inspection = inspect_and_hash_artifact(wheel_path)
    if inspection.kind != "wheel":
        raise ReleaseArtifactError(f"wheel 파일명이 아닙니다: {wheel_path.name}")


def inspect_wheels(dist_dir: Path) -> tuple[Path, ...]:
    """Inspect every wheel in *dist_dir* and return the inspected paths."""

    artifacts = _discover_artifacts(dist_dir)
    wheels = tuple(path for path in artifacts if path.name.endswith(".whl"))
    for wheel_path in wheels:
        inspect_wheel(wheel_path)
    return wheels


def _select_sdist(dist_dir: Path) -> Path:
    sdists = tuple(path for path in _discover_artifacts(dist_dir) if path.name.endswith(".tar.gz"))
    if len(sdists) != 1:
        raise ReleaseArtifactError("검사할 sdist는 정확히 하나여야 합니다")
    return sdists[0]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    checksum_parser = commands.add_parser("checksums", help="SHA256SUMS 작성 또는 검증")
    checksum_commands = checksum_parser.add_subparsers(dest="checksum_command", required=True)
    for action in ("write", "verify"):
        action_parser = checksum_commands.add_parser(action)
        action_parser.add_argument("--dist-dir", type=Path, default=Path("dist"))

    sdist_parser = commands.add_parser("sdist", help="sdist 내용과 경로 안전성 검사")
    sdist_commands = sdist_parser.add_subparsers(dest="sdist_command", required=True)
    sdist_inspect = sdist_commands.add_parser("inspect")
    sdist_inspect.add_argument("--dist-dir", type=Path, default=Path("dist"))
    sdist_inspect.add_argument("--extract-to", type=Path)

    wheel_parser = commands.add_parser("wheel", help="wheel 내용과 경로 안전성 검사")
    wheel_commands = wheel_parser.add_subparsers(dest="wheel_command", required=True)
    wheel_inspect = wheel_commands.add_parser("inspect")
    wheel_inspect.add_argument("--dist-dir", type=Path, default=Path("dist"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "checksums" and args.checksum_command == "write":
            manifest = write_checksums(args.dist_dir)
            print(f"SHA256SUMS 작성 완료: {manifest}")
        elif args.command == "checksums" and args.checksum_command == "verify":
            verify_checksums(args.dist_dir)
            print("SHA256SUMS 검증 완료")
        elif args.command == "sdist" and args.sdist_command == "inspect":
            root = inspect_sdist(_select_sdist(args.dist_dir), extract_to=args.extract_to)
            if root is None:
                print("sdist 내용 검사 완료")
            else:
                print(root)
        elif args.command == "wheel" and args.wheel_command == "inspect":
            wheels = inspect_wheels(args.dist_dir)
            print(f"wheel 내용 검사 완료: {len(wheels)}개")
        else:  # pragma: no cover - argparse guarantees a known command
            raise ReleaseArtifactError("지원하지 않는 명령입니다")
    except ReleaseArtifactError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
