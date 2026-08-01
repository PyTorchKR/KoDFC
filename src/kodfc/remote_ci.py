"""고정 경로의 원격 tested matrix 증거를 보수적으로 검증한다."""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, cast
from urllib.parse import SplitResult, unquote, urlsplit

from jsonschema import Draft202012Validator, FormatChecker

from kodfc.acceptance import looks_automated_reviewer
from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import validate_public_url
from kodfc.evidence_references import canonical_repository_reference
from kodfc.json_safety import loads_finite_json
from kodfc.schema_store import load_schema
from kodfc.validation import ValidationIssue

REMOTE_CI_MATRIX_PATH: Final = "evidence/program/remote-ci-matrix.json"
MAX_REMOTE_CI_MATRIX_BYTES: Final = 2 * 1024 * 1024
MAX_REMOTE_CI_DOCUMENT_DEPTH: Final = 32

EXPECTED_MATRIX_CELLS: Final = frozenset(
    {
        ("linux", "3.12"),
        ("linux", "3.13"),
        ("macos", "3.12"),
        ("macos", "3.13"),
    }
)
REQUIRED_QUALITY_COMMANDS: Final[dict[str, str]] = {
    "ruff_check": "uv run ruff check .",
    "ruff_format": "uv run ruff format --check .",
    "mypy": "uv run mypy",
    "pytest": (
        "uv run pytest --cov=kodfc --cov-branch --cov-report=term-missing --cov-fail-under=80"
    ),
    "uv_lock": "uv lock --check",
}

_AUTOMATION_IDENTITY_TOKENS: Final = frozenset(
    {
        "agent",
        "assistant",
        "bot",
        "chatgpt",
        "ci",
        "claude",
        "codex",
        "copilot",
        "dependabot",
        "gemini",
        "gpt",
        "llm",
        "renovate",
    }
)
_RESERVED_HOSTS: Final = frozenset({"example.com", "example.net", "example.org", "localhost"})
_GENERIC_PATHS: Final = frozenset(
    {
        "/example",
        "/example-org",
        "/example-owner",
        "/owner/project",
        "/owner/repository",
    }
)
_CI_JOB_PATHS: Final = (
    re.compile(r"/actions/runs/[1-9][0-9]*/job/[1-9][0-9]*/?$"),
    re.compile(r"/-/jobs/[1-9][0-9]*/?$"),
    re.compile(r"/ci/(?:runs|jobs)/[A-Za-z0-9._-]+/?$"),
)
_PULL_REQUEST_PATH: Final = re.compile(
    r"(?:/(?:pull|pulls)/[1-9][0-9]*|/-/merge_requests/[1-9][0-9]*)/?$"
)


class _DuplicateKeyError(ValueError):
    """JSON 객체에 중복 키가 있을 때 발생한다."""


@dataclass(frozen=True, slots=True)
class RemoteCiMatrixReport:
    """원격 CI matrix 고정 파일의 검증 결과."""

    path: str
    present: bool
    checked_items: int
    record_count: int
    accepted_commit_sha: str | None
    accepted_repository_url: str | None
    file_sha256: str | None
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """파일 부재 또는 완전히 유효한 단일 record이면 참이다."""

        return not self.issues

    @property
    def accepted_count(self) -> int:
        """완전한 4-cell record만 1건으로 인정한다."""

        return self.record_count if self.is_valid else 0

    def as_dict(self) -> dict[str, object]:
        """경로와 판정만 노출하는 결정적 JSON 형태를 반환한다."""

        issues = sorted(self.issues, key=lambda issue: (issue.location, issue.message))
        return {
            "path": self.path,
            "present": self.present,
            "checked_items": self.checked_items,
            "record_count": self.record_count,
            "accepted_count": self.accepted_count,
            "accepted_commit_sha": self.accepted_commit_sha if self.is_valid else None,
            "accepted_repository_url": (self.accepted_repository_url if self.is_valid else None),
            "file_sha256": self.file_sha256 if self.is_valid else None,
            "issue_count": len(issues),
            "is_valid": not issues,
            "issues": [{"location": issue.location, "message": issue.message} for issue in issues],
        }


def validate_remote_ci_matrix(repository_root: Path) -> RemoteCiMatrixReport:
    """고정 JSON 파일을 읽고 4-cell tested matrix와 사람 승인을 검증한다."""

    present, payload, read_issue = _read_fixed_matrix(repository_root)
    if read_issue is not None:
        return RemoteCiMatrixReport(
            REMOTE_CI_MATRIX_PATH,
            present,
            0,
            0,
            None,
            None,
            None,
            (read_issue,),
        )
    if payload is None:
        return RemoteCiMatrixReport(
            REMOTE_CI_MATRIX_PATH,
            False,
            0,
            0,
            None,
            None,
            None,
            (),
        )

    issues: list[ValidationIssue] = []
    try:
        document = loads_finite_json(payload.decode("utf-8"), object_pairs_hook=_unique_json_object)
        _ensure_document_depth(document)
    except UnicodeDecodeError:
        issues.append(
            ValidationIssue(
                location=REMOTE_CI_MATRIX_PATH,
                message="원격 CI matrix는 UTF-8 JSON이어야 합니다.",
            )
        )
        document = None
    except (_DuplicateKeyError, ValueError, RecursionError) as error:
        issues.append(
            ValidationIssue(
                location=REMOTE_CI_MATRIX_PATH,
                message=f"원격 CI matrix JSON을 안전하게 해석할 수 없습니다: {error}",
            )
        )
        document = None

    if document is not None:
        validator = Draft202012Validator(
            load_schema("remote-ci-matrix-record"),
            format_checker=FormatChecker(),
        )
        schema_errors = sorted(
            validator.iter_errors(document),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
        for schema_error in schema_errors:
            field = ".".join(str(part) for part in schema_error.absolute_path) or "$"
            issues.append(
                ValidationIssue(
                    location=f"{REMOTE_CI_MATRIX_PATH}:{field}",
                    message=(
                        "원격 CI matrix 스키마의 "
                        f"{schema_error.validator!s} 제약을 통과하지 못했습니다."
                    ),
                )
            )
        if not schema_errors and isinstance(document, dict):
            issues.extend(_validate_matrix_semantics(cast(dict[str, Any], document)))

    accepted = not issues and isinstance(document, dict)
    return RemoteCiMatrixReport(
        path=REMOTE_CI_MATRIX_PATH,
        present=True,
        checked_items=1,
        record_count=1 if accepted else 0,
        accepted_commit_sha=(
            cast(str, cast(dict[str, Any], document)["commit_sha"]) if accepted else None
        ),
        accepted_repository_url=(
            canonical_repository_reference(cast(dict[str, Any], document)["repository_url"])
            if accepted
            else None
        ),
        file_sha256=(hashlib.sha256(payload).hexdigest() if accepted else None),
        issues=tuple(issues),
    )


def _validate_matrix_semantics(record: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if record.get("$schema") not in (
        None,
        "../../schemas/remote-ci-matrix-record.schema.json",
    ):
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:$schema",
                message="고정 evidence 위치에 맞는 상대 schema 경로를 사용해야 합니다.",
            )
        )

    repository_url = _validated_reference(
        record["repository_url"],
        location=f"{REMOTE_CI_MATRIX_PATH}:repository_url",
        kind="repository",
        issues=issues,
    )
    commit_sha = cast(str, record["commit_sha"])
    cells = cast(list[dict[str, Any]], record["cells"])
    observed_cells: list[tuple[str, str]] = []
    ci_urls: list[str] = []
    completed_at: list[datetime] = []
    for index, cell in enumerate(cells):
        location = f"{REMOTE_CI_MATRIX_PATH}:cells.{index}"
        combination = (cast(str, cell["os"]), cast(str, cell["python"]))
        observed_cells.append(combination)
        if cell["commit_sha"] != commit_sha:
            issues.append(
                ValidationIssue(
                    location=f"{location}.commit_sha",
                    message="모든 matrix cell은 최상위와 같은 commit SHA를 사용해야 합니다.",
                )
            )
        parsed_ci = _validated_reference(
            cell["ci_url"],
            location=f"{location}.ci_url",
            kind="ci_job",
            issues=issues,
        )
        if parsed_ci is not None:
            ci_urls.append(_reference_identity(parsed_ci))
            _check_repository_reference(
                parsed_ci,
                repository_url,
                location=f"{location}.ci_url",
                issues=issues,
            )
        parsed_completed = _parse_datetime(cell["completed_at"])
        if parsed_completed is not None:
            completed_at.append(parsed_completed)
        else:
            issues.append(
                ValidationIssue(
                    location=f"{location}.completed_at",
                    message="cell 완료 시각은 timezone이 있는 RFC 3339 값이어야 합니다.",
                )
            )

        checks = cast(list[dict[str, Any]], cell["checks"])
        check_ids = [cast(str, check["check_id"]) for check in checks]
        if len(check_ids) != len(set(check_ids)) or set(check_ids) != set(
            REQUIRED_QUALITY_COMMANDS
        ):
            issues.append(
                ValidationIssue(
                    location=f"{location}.checks",
                    message="각 cell에는 다섯 필수 품질 check가 중복 없이 정확히 있어야 합니다.",
                )
            )
        for check_index, check in enumerate(checks):
            check_location = f"{location}.checks.{check_index}"
            check_id = cast(str, check["check_id"])
            expected_command = REQUIRED_QUALITY_COMMANDS.get(check_id)
            if expected_command is not None and check["command"] != expected_command:
                issues.append(
                    ValidationIssue(
                        location=f"{check_location}.command",
                        message=f"{check_id}의 canonical 품질 명령과 일치하지 않습니다.",
                    )
                )
            if check["evidence_url"] != cell["ci_url"]:
                issues.append(
                    ValidationIssue(
                        location=f"{check_location}.evidence_url",
                        message="품질 check 근거는 해당 matrix cell의 CI job URL과 같아야 합니다.",
                    )
                )

    if set(observed_cells) != EXPECTED_MATRIX_CELLS or len(observed_cells) != len(
        set(observed_cells)
    ):
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:cells",
                message="matrix는 Linux/macOS x Python 3.12/3.13의 정확한 4개 조합이어야 합니다.",
            )
        )
    if len(ci_urls) != len(set(ci_urls)):
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:cells",
                message="각 matrix cell에는 서로 다른 CI job URL이 필요합니다.",
            )
        )

    generated_at = _parse_datetime(record["generated_at"])
    review = cast(dict[str, Any], record["review"])
    reviewed_at = _parse_datetime(review["reviewed_at"])
    if generated_at is None or reviewed_at is None:
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:generated_at",
                message="실행·검토 시각은 timezone이 있는 RFC 3339 값이어야 합니다.",
            )
        )
    elif any(run_time > generated_at for run_time in completed_at):
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:generated_at",
                message="generated_at은 모든 matrix cell 완료 시각보다 빠를 수 없습니다.",
            )
        )
    elif reviewed_at < generated_at:
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:review.reviewed_at",
                message="사람 검토 시각은 matrix record 생성 시각보다 빠를 수 없습니다.",
            )
        )

    for role in ("reviewer", "owner"):
        if not _is_human_identity(review[role]):
            issues.append(
                ValidationIssue(
                    location=f"{REMOTE_CI_MATRIX_PATH}:review.{role}",
                    message="빈 값이나 자동화 식별자는 사람 검토·승인 주체로 사용할 수 없습니다.",
                )
            )
    if _normalized_identity(review["reviewer"]) == _normalized_identity(review["owner"]):
        issues.append(
            ValidationIssue(
                location=f"{REMOTE_CI_MATRIX_PATH}:review.reviewer",
                message="원격 CI reviewer는 승인 owner와 다른 사람이어야 합니다.",
            )
        )
    parsed_review = _validated_reference(
        review["pull_request_url"],
        location=f"{REMOTE_CI_MATRIX_PATH}:review.pull_request_url",
        kind="pull_request",
        issues=issues,
    )
    if parsed_review is not None:
        _check_repository_reference(
            parsed_review,
            repository_url,
            location=f"{REMOTE_CI_MATRIX_PATH}:review.pull_request_url",
            issues=issues,
        )
    return issues


def _validated_reference(
    value: object,
    *,
    location: str,
    kind: str,
    issues: list[ValidationIssue],
) -> SplitResult | None:
    if not isinstance(value, str):
        return None
    try:
        normalized = validate_public_url(value, field=location)
    except NormalizationError as error:
        issues.append(ValidationIssue(location=location, message=str(error)))
        return None
    parsed = urlsplit(normalized)
    hostname = (parsed.hostname or "").casefold().rstrip(".")
    if (
        normalized != value
        or parsed.scheme.casefold() != "https"
        or parsed.query
        or parsed.fragment
        or unquote(parsed.path) != parsed.path
        or "//" in parsed.path
        or "\\" in parsed.path
        or _is_reserved_host(hostname)
        or _is_generic_path(parsed.path)
    ):
        issues.append(
            ValidationIssue(
                location=location,
                message="예시·예약 주소가 아닌 query 없는 실제 HTTPS 근거 URL이어야 합니다.",
            )
        )
        return None
    if kind == "repository" and not _is_repository_path(parsed.path):
        issues.append(
            ValidationIssue(
                location=location,
                message="repository URL은 owner와 repository를 나타내는 HTTPS 경로여야 합니다.",
            )
        )
        return None
    if kind == "ci_job" and not any(pattern.search(parsed.path) for pattern in _CI_JOB_PATHS):
        issues.append(
            ValidationIssue(
                location=location,
                message="matrix cell에는 개별 원격 CI job 식별 URL이 필요합니다.",
            )
        )
        return None
    if kind == "pull_request" and _PULL_REQUEST_PATH.search(parsed.path) is None:
        issues.append(
            ValidationIssue(
                location=location,
                message="사람 검토 근거는 pull 또는 merge request URL이어야 합니다.",
            )
        )
        return None
    return parsed


def _check_repository_reference(
    reference: SplitResult,
    repository: SplitResult | None,
    *,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    if repository is None:
        return
    repository_path = repository.path.rstrip("/")
    if repository_path.endswith(".git"):
        repository_path = repository_path[:-4]
    if (
        _reference_authority(reference) is None
        or _reference_authority(reference) != _reference_authority(repository)
        or not reference.path.startswith(f"{repository_path}/")
    ):
        issues.append(
            ValidationIssue(
                location=location,
                message="근거 URL이 선언한 repository와 같은 프로젝트를 가리키지 않습니다.",
            )
        )


def _is_reserved_host(hostname: str) -> bool:
    if (
        not hostname
        or hostname in _RESERVED_HOSTS
        or hostname.endswith((".example", ".invalid", ".localhost", ".test"))
        or hostname.startswith("example.")
    ):
        return True
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return "." not in hostname
    return not address.is_global


def _is_generic_path(path: str) -> bool:
    lowered = path.casefold().rstrip("/") or "/"
    return any(
        lowered == generic or lowered.startswith(f"{generic}/") for generic in _GENERIC_PATHS
    )


def _is_repository_path(path: str) -> bool:
    parts = tuple(part for part in path.split("/") if part)
    reserved = {"actions", "jobs", "pipelines", "pull", "pulls", "merge_requests"}
    return (
        len(parts) >= 2
        and all(part not in {".", ".."} for part in parts)
        and not any(part.casefold() in reserved for part in parts)
    )


def _reference_identity(reference: SplitResult) -> str:
    authority = _reference_authority(reference) or ""
    return f"https://{authority}{reference.path.rstrip('/')}"


def _reference_authority(reference: SplitResult) -> str | None:
    hostname = reference.hostname
    if hostname is None:
        return None
    normalized_hostname = hostname.casefold().rstrip(".")
    try:
        port = reference.port
    except ValueError:
        return None
    return normalized_hostname if port in {None, 443} else f"{normalized_hostname}:{port}"


def _is_human_identity(value: object) -> bool:
    if not isinstance(value, str) or not value or value != value.strip():
        return False
    tokens = set(re.findall(r"[a-z0-9]+", value.casefold()))
    return not looks_automated_reviewer(value) and not bool(tokens & _AUTOMATION_IDENTITY_TOKENS)


def _normalized_identity(value: object) -> str:
    if not isinstance(value, str):
        return ""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(normalized.split())


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    normalized = value
    if value[-1:].casefold() == "z":
        normalized = f"{value[:-1]}+00:00"
    if len(normalized) > 10 and normalized[10] in {"t", "T"}:
        normalized = f"{normalized[:10]}T{normalized[11:]}"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _read_fixed_matrix(
    repository_root: Path,
) -> tuple[bool, bytes | None, ValidationIssue | None]:
    descriptors: list[int] = []
    present = False
    try:
        initial = repository_root.lstat()
        root_descriptor = os.open(repository_root, _secure_open_flags(directory=True))
        descriptors.append(root_descriptor)
        root_opened = os.fstat(root_descriptor)
        if not stat.S_ISDIR(root_opened.st_mode) or _identity(initial) != _identity(root_opened):
            raise OSError
        try:
            evidence_descriptor = os.open(
                "evidence",
                _secure_open_flags(directory=True),
                dir_fd=root_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        descriptors.append(evidence_descriptor)
        evidence_opened = os.fstat(evidence_descriptor)
        if not stat.S_ISDIR(evidence_opened.st_mode):
            raise OSError
        try:
            program_descriptor = os.open(
                "program",
                _secure_open_flags(directory=True),
                dir_fd=evidence_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        descriptors.append(program_descriptor)
        program_opened = os.fstat(program_descriptor)
        if not stat.S_ISDIR(program_opened.st_mode):
            raise OSError
        try:
            matrix_descriptor = os.open(
                "remote-ci-matrix.json",
                _secure_open_flags(),
                dir_fd=program_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        present = True
        descriptors.append(matrix_descriptor)
        before = os.fstat(matrix_descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise OSError
        if before.st_size > MAX_REMOTE_CI_MATRIX_BYTES:
            raise OverflowError
        chunks: list[bytes] = []
        total_bytes = 0
        while total_bytes <= MAX_REMOTE_CI_MATRIX_BYTES:
            chunk = os.read(
                matrix_descriptor,
                min(64 * 1024, MAX_REMOTE_CI_MATRIX_BYTES + 1 - total_bytes),
            )
            if not chunk:
                break
            chunks.append(chunk)
            total_bytes += len(chunk)
        after = os.fstat(matrix_descriptor)
        if total_bytes > MAX_REMOTE_CI_MATRIX_BYTES:
            raise OverflowError
        if _identity(before) != _identity(after) or _state(before) != _state(after):
            raise OSError

        current_matrix = os.open(
            "remote-ci-matrix.json",
            _secure_open_flags(),
            dir_fd=program_descriptor,
        )
        try:
            current_matrix_status = os.fstat(current_matrix)
            if (
                current_matrix_status.st_nlink != 1
                or _identity(after) != _identity(current_matrix_status)
                or _state(after) != _state(current_matrix_status)
            ):
                raise OSError
        finally:
            os.close(current_matrix)
        current_program = os.open(
            "program",
            _secure_open_flags(directory=True),
            dir_fd=evidence_descriptor,
        )
        try:
            if _identity(program_opened) != _identity(os.fstat(current_program)):
                raise OSError
        finally:
            os.close(current_program)
        current_evidence = os.open(
            "evidence",
            _secure_open_flags(directory=True),
            dir_fd=root_descriptor,
        )
        try:
            if _identity(evidence_opened) != _identity(os.fstat(current_evidence)):
                raise OSError
        finally:
            os.close(current_evidence)
        if _identity(root_opened) != _identity(repository_root.lstat()):
            raise OSError
        return True, b"".join(chunks), None
    except (OSError, OverflowError):
        return (
            present,
            None,
            ValidationIssue(
                location=REMOTE_CI_MATRIX_PATH,
                message=(
                    "원격 CI matrix를 안전한 일반 파일 snapshot으로 읽을 수 없습니다. "
                    f"파일 크기는 {MAX_REMOTE_CI_MATRIX_BYTES}바이트 이하여야 합니다."
                ),
            ),
        )
    finally:
        for descriptor in reversed(descriptors):
            try:
                os.close(descriptor)
            except OSError:
                pass


def _secure_open_flags(*, directory: bool = False) -> int:
    no_follow = getattr(os, "O_NOFOLLOW", None)
    directory_flag = getattr(os, "O_DIRECTORY", None)
    non_block = getattr(os, "O_NONBLOCK", None)
    if (
        not isinstance(no_follow, int)
        or not isinstance(directory_flag, int)
        or not isinstance(non_block, int)
        or os.open not in os.supports_dir_fd
    ):
        raise OSError
    flags = os.O_RDONLY | no_follow | getattr(os, "O_CLOEXEC", 0)
    return flags | directory_flag if directory else flags | non_block


def _identity(status_result: os.stat_result) -> tuple[int, int]:
    return status_result.st_dev, status_result.st_ino


def _state(status_result: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        status_result.st_mode,
        status_result.st_nlink,
        status_result.st_size,
        status_result.st_mtime_ns,
        status_result.st_ctime_ns,
    )


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(f"중복 JSON 키: {key}")
        result[key] = value
    return result


def _ensure_document_depth(value: object) -> None:
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > MAX_REMOTE_CI_DOCUMENT_DEPTH:
            raise ValueError(
                f"문서 중첩 깊이는 {MAX_REMOTE_CI_DOCUMENT_DEPTH}단계를 초과할 수 없습니다."
            )
        if isinstance(current, dict):
            stack.extend((child, depth + 1) for child in current.values())
        elif isinstance(current, list):
            stack.extend((child, depth + 1) for child in current)
