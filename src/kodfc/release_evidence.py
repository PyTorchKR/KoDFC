"""게시 릴리스 증거를 로컬 Git·artifact 상태와 대조해 검증한다."""

from __future__ import annotations

import ipaddress
import os
import re
import stat
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Final, Literal, cast
from urllib.parse import SplitResult, unquote, urlsplit, urlunsplit

from jsonschema import Draft202012Validator, FormatChecker

from kodfc.acceptance import looks_automated_reviewer
from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import canonical_public_url, validate_public_url
from kodfc.errors import KODFCError
from kodfc.evidence_references import reference_matches_repository
from kodfc.json_safety import loads_finite_json
from kodfc.release_artifacts import (
    ReleaseArtifactError,
    inspect_and_hash_artifact,
    inspect_checksum_manifest,
)
from kodfc.remote_ci import (
    REMOTE_CI_MATRIX_PATH,
    RemoteCiMatrixReport,
    validate_remote_ci_matrix,
)
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.schema_store import load_schema
from kodfc.validation import ValidationIssue

RELEASE_PUBLICATION_PATH: Final = "evidence/program/release-publications.jsonl"
TARGET_RELEASE_TAG: Final = "v0.1.0"
POST_TARGET_EVIDENCE_PATHS: Final = frozenset(
    {
        REMOTE_CI_MATRIX_PATH,
        "evidence/program/monthly-gates.jsonl",
        RELEASE_PUBLICATION_PATH,
    }
)
_SDIST_SOURCE_DIRECTORIES: Final = (
    ".github/",
    "acceptance/",
    "cards/",
    "catalog/",
    "docs/",
    "evidence/",
    "examples/",
    "reports/",
    "schemas/",
    "scripts/",
    "src/",
    "tests/",
)
_SDIST_SOURCE_FILES: Final = frozenset(
    {
        ".gitignore",
        "AGENTS.md",
        "CHANGELOG.md",
        "CODE_OF_CONDUCT.md",
        "CONTRIBUTING.md",
        "LICENSE",
        "README.md",
        "SECURITY.md",
        "pyproject.toml",
    }
)

MAX_RELEASE_LEDGER_BYTES: Final = 2 * 1024 * 1024
MAX_RELEASE_ARTIFACT_BYTES: Final = 512 * 1024 * 1024
MAX_CHECKSUM_FILE_BYTES: Final = 64 * 1024
MAX_RELEASE_RECORDS: Final = 100
MAX_DOCUMENT_DEPTH: Final = 32
MAX_PATH_DEPTH: Final = 32
MAX_GIT_OUTPUT_BYTES: Final = 1024 * 1024

_PATH_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,254}$")
_HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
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
_RESERVED_HOSTS: Final = frozenset(
    {
        "example.com",
        "example.net",
        "example.org",
        "localhost",
    }
)
_RESERVED_HOST_SUFFIXES: Final = (".example", ".invalid", ".localhost", ".test")
_PLACEHOLDER_PATH_PARTS: Final = frozenset(
    {
        "changeme",
        "example",
        "example-org",
        "example-repo",
        "organization",
        "owner",
        "placeholder",
        "repo",
        "your-org",
        "your-repo",
    }
)
_ARTIFACT_KINDS: Final = ("wheel", "sdist", "checksums")
PublicationVerificationStatus = Literal[
    "not_applicable",
    "not_verifiable",
    "partially_verified",
    "verified",
    "failed",
]


class _UnsafeJSONError(ValueError):
    """JSON 키 중복이나 대소문자 충돌을 나타낸다."""


@dataclass(frozen=True, slots=True)
class ReleaseEvidenceReport:
    """고정 게시 릴리스 ledger의 검증 결과."""

    path: str
    present: bool
    checked_items: int
    record_count: int
    structurally_valid_tags: tuple[str, ...]
    structurally_valid_commits: tuple[str, ...]
    publication_verified_tags: tuple[str, ...]
    publication_verified_commits: tuple[str, ...]
    validated_tags: tuple[str, ...]
    validated_commits: tuple[str, ...]
    issues: tuple[ValidationIssue, ...]
    publication_issues: tuple[ValidationIssue, ...]
    unavailable_reasons: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """파일 전체에 문제가 없으면 참이다."""

        return not self.issues

    @property
    def accepted_count(self) -> int:
        """구조와 로컬 게시 실재가 모두 유효한 목표 릴리스 수를 반환한다."""

        return (
            len(self.validated_tags)
            if self.is_valid and not self.publication_issues and not self.unavailable_reasons
            else 0
        )

    @property
    def accepted_tags(self) -> tuple[str, ...]:
        """정확한 목표 tag로 게시 실재까지 확인한 항목만 반환한다."""

        return (
            self.validated_tags
            if self.is_valid and not self.publication_issues and not self.unavailable_reasons
            else ()
        )

    @property
    def accepted_commits(self) -> tuple[str, ...]:
        """인정 가능한 게시 commit을 결정적 순서로 반환한다."""

        return (
            self.validated_commits
            if self.is_valid and not self.publication_issues and not self.unavailable_reasons
            else ()
        )

    @property
    def is_ready(self) -> bool:
        """정확한 v0.1.0 게시 릴리스 목표를 충족했는지 반환한다."""

        return self.accepted_tags == (TARGET_RELEASE_TAG,)

    @property
    def publication_verification_status(self) -> PublicationVerificationStatus:
        """구조 검증과 별개인 로컬 게시 실재 검증 상태를 반환한다."""

        if self.record_count == 0:
            return "not_applicable"
        verified_count = len(self.publication_verified_tags)
        if self.publication_issues:
            return "failed"
        if verified_count == self.record_count:
            return "verified"
        if verified_count:
            return "partially_verified"
        return "not_verifiable"

    @property
    def strict_publication_success(self) -> bool:
        """전용 게시 검증 job이 성공해도 되는지 반환한다."""

        return (
            self.is_valid
            and not self.publication_issues
            and not self.unavailable_reasons
            and self.publication_verification_status == "verified"
            and self.is_ready
        )

    def as_dict(self) -> dict[str, object]:
        """경로·비밀 값을 노출하지 않는 결정적 보고서를 반환한다."""

        issues = sorted(self.issues, key=lambda issue: (issue.location, issue.message))
        publication_issues = sorted(
            self.publication_issues,
            key=lambda issue: (issue.location, issue.message),
        )
        unavailable_reasons = sorted(
            self.unavailable_reasons,
            key=lambda issue: (issue.location, issue.message),
        )
        return {
            "path": self.path,
            "present": self.present,
            "checked_items": self.checked_items,
            "record_count": self.record_count,
            "structurally_valid_count": self.record_count,
            "structurally_valid_tags": list(self.structurally_valid_tags),
            "structurally_valid_commits": list(self.structurally_valid_commits),
            "publication_verified_count": len(self.publication_verified_tags),
            "publication_verified_tags": list(self.publication_verified_tags),
            "publication_verified_commits": list(self.publication_verified_commits),
            "accepted_count": self.accepted_count,
            "accepted_tags": list(self.accepted_tags),
            "accepted_commits": list(self.accepted_commits),
            "target_tag": TARGET_RELEASE_TAG,
            "target_count": 1,
            "is_ready": self.is_ready,
            "publication_verification_status": self.publication_verification_status,
            "strict_publication_success": self.strict_publication_success,
            "issue_count": len(issues),
            "is_valid": not issues,
            "issues": [{"location": issue.location, "message": issue.message} for issue in issues],
            "publication_issue_count": len(publication_issues),
            "publication_issues": [
                {"location": issue.location, "message": issue.message}
                for issue in publication_issues
            ],
            "unavailable_reason_count": len(unavailable_reasons),
            "unavailable_reasons": [
                {"location": issue.location, "message": issue.message}
                for issue in unavailable_reasons
            ],
        }


@dataclass(frozen=True, slots=True)
class _LocalPublicationVerification:
    status: Literal["verified", "not_verifiable", "failed"]
    issues: tuple[ValidationIssue, ...]


def _empty_release_report(
    *,
    present: bool,
    checked_items: int = 0,
    issues: tuple[ValidationIssue, ...] = (),
) -> ReleaseEvidenceReport:
    return ReleaseEvidenceReport(
        path=RELEASE_PUBLICATION_PATH,
        present=present,
        checked_items=checked_items,
        record_count=0,
        structurally_valid_tags=(),
        structurally_valid_commits=(),
        publication_verified_tags=(),
        publication_verified_commits=(),
        validated_tags=(),
        validated_commits=(),
        issues=issues,
        publication_issues=(),
        unavailable_reasons=(),
    )


def validate_release_evidence(repository_root: Path) -> ReleaseEvidenceReport:
    """고정 ledger 구조를 검증하고 가능한 경우 게시 snapshot까지 대조한다."""

    present, payload, read_issue = _read_repository_file(
        repository_root,
        RELEASE_PUBLICATION_PATH,
        max_bytes=MAX_RELEASE_LEDGER_BYTES,
    )
    if read_issue is not None:
        return _empty_release_report(present=present, issues=(read_issue,))
    if payload is None:
        return _empty_release_report(present=False)
    try:
        content = payload.decode("utf-8")
    except UnicodeDecodeError:
        return _empty_release_report(
            present=True,
            issues=(
                ValidationIssue(
                    location=RELEASE_PUBLICATION_PATH,
                    message="릴리스 증거 파일은 유효한 UTF-8이어야 합니다.",
                ),
            ),
        )

    validator = Draft202012Validator(
        load_schema("release-publication-record"),
        format_checker=FormatChecker(),
    )
    issues: list[ValidationIssue] = []
    publication_issues: list[ValidationIssue] = []
    unavailable_reasons: list[ValidationIssue] = []
    structurally_valid: list[tuple[str, str]] = []
    publication_verified: list[tuple[str, str]] = []
    target_verified: list[tuple[str, str]] = []
    seen_tags: dict[str, int] = {}
    seen_commits: dict[str, int] = {}
    remote_report: RemoteCiMatrixReport | None = None
    checked_items = 0
    for line_number, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        checked_items += 1
        location = f"{RELEASE_PUBLICATION_PATH}:line {line_number}"
        if checked_items > MAX_RELEASE_RECORDS:
            issues.append(
                ValidationIssue(
                    location=location,
                    message=f"릴리스 증거는 최대 {MAX_RELEASE_RECORDS}개 record만 허용합니다.",
                )
            )
            break
        try:
            instance = loads_finite_json(line, object_pairs_hook=_unique_json_object)
            _ensure_document_depth(instance)
        except (_UnsafeJSONError, ValueError, RecursionError) as error:
            issues.append(
                ValidationIssue(
                    location=location,
                    message=f"릴리스 증거 JSON을 안전하게 해석할 수 없습니다: {error}",
                )
            )
            continue

        schema_errors = sorted(
            validator.iter_errors(instance),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
        for schema_error in schema_errors:
            subpath = ".".join(str(part) for part in schema_error.absolute_path) or "$"
            issues.append(
                ValidationIssue(
                    location=f"{location}:{subpath}",
                    message=(
                        "release-publication-record 스키마의 "
                        f"{schema_error.validator!s} 제약을 통과하지 못했습니다."
                    ),
                )
            )
        if schema_errors or not isinstance(instance, dict):
            continue

        record = cast(dict[str, Any], instance)
        tag = cast(str, record["tag"])
        commit_sha = cast(str, record["commit_sha"])
        duplicate = False
        tag_key = tag.casefold()
        if tag_key in seen_tags:
            issues.append(
                ValidationIssue(
                    location=f"{location}:tag",
                    message=(f"tag가 line {seen_tags[tag_key]}과 대소문자 기준으로 중복됩니다."),
                )
            )
            duplicate = True
        else:
            seen_tags[tag_key] = line_number
        if commit_sha in seen_commits:
            issues.append(
                ValidationIssue(
                    location=f"{location}:commit_sha",
                    message=(
                        f"게시 commit이 line {seen_commits[commit_sha]}과 중복됩니다. "
                        "record를 복제해 릴리스 수량을 늘릴 수 없습니다."
                    ),
                )
            )
            duplicate = True
        else:
            seen_commits[commit_sha] = line_number
        if duplicate:
            continue

        if remote_report is None:
            remote_report = validate_remote_ci_matrix(repository_root)
        semantic_issues = _validate_release_record_structure(
            record,
            location,
            remote_report=remote_report,
        )
        issues.extend(semantic_issues)
        if not semantic_issues:
            structurally_valid.append((tag, commit_sha))
            verification = _verify_local_publication(repository_root, record, location)
            if verification.status == "verified":
                publication_verified.append((tag, commit_sha))
                if tag == TARGET_RELEASE_TAG:
                    target_verified.append((tag, commit_sha))
            elif verification.status == "failed":
                publication_issues.extend(verification.issues)
            else:
                unavailable_reasons.extend(verification.issues)

    structurally_valid.sort()
    publication_verified.sort()
    target_verified.sort()
    return ReleaseEvidenceReport(
        path=RELEASE_PUBLICATION_PATH,
        present=True,
        checked_items=checked_items,
        record_count=len(structurally_valid),
        structurally_valid_tags=tuple(tag for tag, _ in structurally_valid),
        structurally_valid_commits=tuple(commit for _, commit in structurally_valid),
        publication_verified_tags=tuple(tag for tag, _ in publication_verified),
        publication_verified_commits=tuple(commit for _, commit in publication_verified),
        validated_tags=tuple(tag for tag, _ in target_verified),
        validated_commits=tuple(commit for _, commit in target_verified),
        issues=tuple(issues),
        publication_issues=tuple(publication_issues),
        unavailable_reasons=tuple(unavailable_reasons),
    )


def _validate_release_record_structure(
    record: Mapping[str, Any],
    location: str,
    *,
    remote_report: RemoteCiMatrixReport,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    tag = cast(str, record["tag"])
    commit_sha = cast(str, record["commit_sha"])

    repository_parts = _check_release_url(
        record["repository_url"],
        location=f"{location}:repository_url",
        kind="repository",
        tag=tag,
        issues=issues,
    )
    for field, kind in (("tag_url", "tag"), ("release_url", "release")):
        candidate_parts = _check_release_url(
            record[field],
            location=f"{location}:{field}",
            kind=kind,
            tag=tag,
            issues=issues,
        )
        if repository_parts is not None and candidate_parts is not None:
            _check_url_belongs_to_repository(
                repository_parts,
                candidate_parts,
                location=f"{location}:{field}",
                kind=kind,
                tag=tag,
                issues=issues,
            )

    approval = cast(Mapping[str, Any], record["approval"])
    _check_human(approval["owner"], location=f"{location}:approval.owner", issues=issues)
    _check_human(
        approval["reviewer"],
        location=f"{location}:approval.reviewer",
        issues=issues,
    )
    if _normalized_identity(approval["owner"]) == _normalized_identity(approval["reviewer"]):
        issues.append(
            ValidationIssue(
                location=f"{location}:approval.reviewer",
                message="릴리스 reviewer는 release owner와 다른 사람이어야 합니다.",
            )
        )
    approval_url = _check_release_url(
        approval["pull_request_url"],
        location=f"{location}:approval.pull_request_url",
        kind="review",
        tag=tag,
        issues=issues,
    )
    if approval_url is not None and not reference_matches_repository(
        approval["pull_request_url"],
        record["repository_url"],
        kind="pull_request",
    ):
        issues.append(
            ValidationIssue(
                location=f"{location}:approval.pull_request_url",
                message=(
                    "독립 승인 근거는 동일 repository의 정확한 pull request 또는 "
                    "merge request URL이어야 합니다."
                ),
            )
        )

    published_at = _parse_timestamp(cast(str, record["published_at"]))
    approved_at = _parse_timestamp(cast(str, approval["approved_at"]))
    redownload = cast(Mapping[str, Any], record["redownload_verification"])
    verified_at = _parse_timestamp(cast(str, redownload["verified_at"]))
    if published_at is None:
        issues.append(
            ValidationIssue(
                location=f"{location}:published_at",
                message="published_at을 timezone이 있는 RFC 3339 시각으로 해석할 수 없습니다.",
            )
        )
    if approved_at is None:
        issues.append(
            ValidationIssue(
                location=f"{location}:approval.approved_at",
                message="approved_at을 timezone이 있는 RFC 3339 시각으로 해석할 수 없습니다.",
            )
        )
    if verified_at is None:
        issues.append(
            ValidationIssue(
                location=f"{location}:redownload_verification.verified_at",
                message="verified_at을 timezone이 있는 RFC 3339 시각으로 해석할 수 없습니다.",
            )
        )
    if published_at is not None and approved_at is not None and approved_at > published_at:
        issues.append(
            ValidationIssue(
                location=f"{location}:approval.approved_at",
                message="릴리스 승인은 게시 시각보다 늦을 수 없습니다.",
            )
        )
    if published_at is not None and verified_at is not None and verified_at < published_at:
        issues.append(
            ValidationIssue(
                location=f"{location}:redownload_verification.verified_at",
                message="재다운로드 검증 시각은 게시 시각보다 빠를 수 없습니다.",
            )
        )

    artifacts = cast(Mapping[str, Mapping[str, Any]], record["artifacts"])
    redownload_artifacts = cast(
        Mapping[str, Mapping[str, Any]],
        redownload["artifacts"],
    )
    _validate_artifact_declarations(
        tag=tag,
        artifacts=artifacts,
        redownload_artifacts=redownload_artifacts,
        location=location,
        issues=issues,
    )
    _validate_remote_matrix_reference(
        cast(Mapping[str, Any], record["remote_matrix"]),
        commit_sha=commit_sha,
        repository_url=cast(str, record["repository_url"]),
        report=remote_report,
        location=f"{location}:remote_matrix",
        issues=issues,
    )
    return issues


def _validate_artifact_declarations(
    *,
    tag: str,
    artifacts: Mapping[str, Mapping[str, Any]],
    redownload_artifacts: Mapping[str, Mapping[str, Any]],
    location: str,
    issues: list[ValidationIssue],
) -> None:
    names = [cast(str, artifacts[kind]["filename"]) for kind in _ARTIFACT_KINDS]
    if len({name.casefold() for name in names}) != len(names):
        issues.append(
            ValidationIssue(
                location=f"{location}:artifacts",
                message="배포 artifact filename은 대소문자를 무시해도 서로 달라야 합니다.",
            )
        )

    version = tag[1:]
    expected_names = {
        "wheel": f"kodfc-{version}-py3-none-any.whl",
        "sdist": f"kodfc-{version}.tar.gz",
        "checksums": "SHA256SUMS",
    }
    for kind in _ARTIFACT_KINDS:
        artifact = artifacts[kind]
        redownload_artifact = redownload_artifacts[kind]
        if dict(artifact) != dict(redownload_artifact):
            issues.append(
                ValidationIssue(
                    location=f"{location}:redownload_verification.artifacts.{kind}",
                    message="재다운로드 artifact의 filename·SHA-256·size가 게시 기록과 다릅니다.",
                )
            )
        filename = cast(str, artifact["filename"])
        if filename != expected_names[kind] or _safe_filename(filename) is None:
            issues.append(
                ValidationIssue(
                    location=f"{location}:artifacts.{kind}.filename",
                    message=(
                        f"{kind} filename은 tag와 일치하는 고정 이름 "
                        f"{expected_names[kind]!r}이어야 합니다."
                    ),
                )
            )
            continue


def _validate_remote_matrix_reference(
    reference: Mapping[str, Any],
    *,
    commit_sha: str,
    repository_url: str,
    report: RemoteCiMatrixReport,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    if reference["path"] != REMOTE_CI_MATRIX_PATH:
        issues.append(
            ValidationIssue(
                location=f"{location}.path",
                message="remote matrix 고정 경로가 아닙니다.",
            )
        )
        return
    if reference["commit_sha"] != commit_sha:
        issues.append(
            ValidationIssue(
                location=f"{location}.commit_sha",
                message="remote matrix reference와 릴리스 commit SHA가 다릅니다.",
            )
        )
    if report.accepted_count != 1:
        detail = report.issues[0].message if report.issues else "고정 matrix가 없습니다."
        issues.append(
            ValidationIssue(
                location=f"{location}.path",
                message=f"공용 remote CI validator가 matrix를 인정하지 않았습니다: {detail}",
            )
        )
    if report.file_sha256 != reference["sha256"]:
        issues.append(
            ValidationIssue(
                location=f"{location}.sha256",
                message="공용 validator가 확인한 matrix SHA-256과 reference가 다릅니다.",
            )
        )
    if report.accepted_commit_sha != commit_sha:
        issues.append(
            ValidationIssue(
                location=f"{location}.commit_sha",
                message="공용 validator가 확인한 matrix commit과 릴리스 commit이 다릅니다.",
            )
        )
    matrix_repository = report.accepted_repository_url
    if matrix_repository is None or not _same_repository_url(matrix_repository, repository_url):
        issues.append(
            ValidationIssue(
                location=f"{location}.path",
                message="공용 validator가 확인한 matrix repository와 릴리스 저장소가 다릅니다.",
            )
        )


def _verify_local_publication(
    repository_root: Path,
    record: Mapping[str, Any],
    location: str,
) -> _LocalPublicationVerification:
    artifacts = _verify_local_artifacts(repository_root, record, location)
    git = _verify_local_git_state(repository_root, record, location)
    issues = artifacts.issues + git.issues
    if "failed" in {artifacts.status, git.status}:
        return _LocalPublicationVerification("failed", issues)
    if "not_verifiable" in {artifacts.status, git.status}:
        return _LocalPublicationVerification("not_verifiable", issues)
    return _LocalPublicationVerification("verified", ())


def _verify_local_artifacts(
    repository_root: Path,
    record: Mapping[str, Any],
    location: str,
) -> _LocalPublicationVerification:
    artifacts = cast(Mapping[str, Mapping[str, Any]], record["artifacts"])
    dist_dir = repository_root / "dist"
    try:
        dist_status = dist_dir.lstat()
    except FileNotFoundError:
        return _unavailable(location, "재다운로드한 dist snapshot이 이 환경에 없습니다.")
    except OSError:
        return _failed(location, "dist snapshot 상태를 안전하게 확인할 수 없습니다.")
    if not stat.S_ISDIR(dist_status.st_mode) or dist_dir.is_symlink():
        return _failed(location, "dist snapshot은 symlink가 아닌 디렉터리여야 합니다.")

    paths = {kind: dist_dir / cast(str, artifacts[kind]["filename"]) for kind in _ARTIFACT_KINDS}
    present: dict[str, bool] = {}
    for kind, path in paths.items():
        try:
            path.lstat()
        except FileNotFoundError:
            present[kind] = False
        except OSError:
            return _failed(location, f"{kind} artifact 상태를 확인할 수 없습니다.")
        else:
            present[kind] = True
    if not any(present.values()):
        return _unavailable(location, "재다운로드한 세 dist artifact가 이 환경에 없습니다.")
    if not all(present.values()):
        missing = ", ".join(sorted(kind for kind, exists in present.items() if not exists))
        return _failed(location, f"재다운로드 dist artifact 일부가 없습니다: {missing}.")

    try:
        with tempfile.TemporaryDirectory(prefix="kodfc-release-sdist-") as temporary:
            inspections = {
                "wheel": inspect_and_hash_artifact(paths["wheel"]),
                "sdist": inspect_and_hash_artifact(
                    paths["sdist"],
                    extract_to=Path(temporary) / "unpacked",
                ),
            }
            extracted_root = inspections["sdist"].extracted_root
            if extracted_root is None:
                return _failed(location, "게시 sdist를 안전하게 추출하지 못했습니다.")
            sdist_issues = _verify_sdist_source_snapshot(
                repository_root,
                extracted_root,
                commit_sha=cast(str, record["commit_sha"]),
                location=location,
            )
        checksum = inspect_checksum_manifest(paths["checksums"])
    except (OSError, ReleaseArtifactError):
        return _failed(location, "배포 archive 또는 SHA256SUMS 공용 검증에 실패했습니다.")

    issues: list[ValidationIssue] = list(sdist_issues)
    if inspections["sdist"].contains_post_publication_release_ledger:
        issues.append(
            ValidationIssue(
                location=f"{location}:artifacts.sdist",
                message=(
                    "게시 sdist에는 게시 후 생성하는 release ledger를 포함할 수 없습니다. "
                    "sdist가 자신의 SHA-256을 간접적으로 기록하는 순환 참조입니다."
                ),
            )
        )
    for kind in ("wheel", "sdist"):
        inspection = inspections[kind]
        declared = artifacts[kind]
        if inspection.sha256 != declared["sha256"]:
            issues.append(
                ValidationIssue(
                    location=f"{location}:artifacts.{kind}.sha256",
                    message="기록한 SHA-256이 같은 descriptor의 archive snapshot과 다릅니다.",
                )
            )
        if inspection.size_bytes != declared["size_bytes"]:
            issues.append(
                ValidationIssue(
                    location=f"{location}:artifacts.{kind}.size_bytes",
                    message="기록한 size_bytes가 같은 descriptor의 archive snapshot과 다릅니다.",
                )
            )
    checksum_declared = artifacts["checksums"]
    if checksum.size_bytes > MAX_CHECKSUM_FILE_BYTES:
        issues.append(
            ValidationIssue(
                location=f"{location}:artifacts.checksums.size_bytes",
                message="SHA256SUMS가 게시 증거의 64 KiB 한도를 초과합니다.",
            )
        )
    if checksum.sha256 != checksum_declared["sha256"]:
        issues.append(
            ValidationIssue(
                location=f"{location}:artifacts.checksums.sha256",
                message="기록한 SHA-256이 같은 descriptor의 SHA256SUMS와 다릅니다.",
            )
        )
    if checksum.size_bytes != checksum_declared["size_bytes"]:
        issues.append(
            ValidationIssue(
                location=f"{location}:artifacts.checksums.size_bytes",
                message="기록한 size_bytes가 같은 descriptor의 SHA256SUMS와 다릅니다.",
            )
        )
    expected_entries = tuple(
        sorted(
            (
                cast(str, artifacts[kind]["filename"]),
                inspections[kind].sha256,
            )
            for kind in ("wheel", "sdist")
        )
    )
    if checksum.entries != expected_entries:
        issues.append(
            ValidationIssue(
                location=f"{location}:artifacts.checksums",
                message="SHA256SUMS가 검사한 wheel·sdist snapshot과 일치하지 않습니다.",
            )
        )
    if issues:
        return _LocalPublicationVerification("failed", tuple(issues))
    return _LocalPublicationVerification("verified", ())


def _verify_sdist_source_snapshot(
    repository_root: Path,
    extracted_root: Path,
    *,
    commit_sha: str,
    location: str,
) -> tuple[ValidationIssue, ...]:
    """Bind packaged source bytes and repository semantics to the tagged tree."""

    tree_output = _git_output(
        repository_root,
        ("ls-tree", "-r", "-z", commit_sha, "--"),
    )
    if tree_output is None:
        return (
            ValidationIssue(
                location=f"{location}:artifacts.sdist",
                message="게시 tag의 Git tree를 읽어 sdist와 대조할 수 없습니다.",
            ),
        )

    expected_oids: dict[str, str] = {}
    for raw_entry in tree_output.split("\0"):
        if not raw_entry:
            continue
        metadata, separator, path = raw_entry.partition("\t")
        parts = metadata.split(" ")
        if not separator or len(parts) != 3 or parts[1] != "blob":
            return (
                ValidationIssue(
                    location=f"{location}:artifacts.sdist",
                    message="게시 tag의 Git tree 형식을 안전하게 해석할 수 없습니다.",
                ),
            )
        if path in _SDIST_SOURCE_FILES or path.startswith(_SDIST_SOURCE_DIRECTORIES):
            expected_oids[path] = parts[2]

    try:
        actual_paths = {
            path.relative_to(extracted_root).as_posix()
            for path in extracted_root.rglob("*")
            if path.is_file()
        }
    except OSError:
        return (
            ValidationIssue(
                location=f"{location}:artifacts.sdist",
                message="추출한 sdist source 목록을 안전하게 읽을 수 없습니다.",
            ),
        )
    actual_source_paths = actual_paths - {"PKG-INFO"}
    expected_paths = set(expected_oids)
    if actual_source_paths != expected_paths:
        return (
            ValidationIssue(
                location=f"{location}:artifacts.sdist",
                message=(
                    "게시 sdist source 목록이 tag Git tree의 배포 범위와 다릅니다 "
                    f"(누락 {len(expected_paths - actual_source_paths)}개, "
                    f"추가 {len(actual_source_paths - expected_paths)}개)."
                ),
            ),
        )

    for path in sorted(expected_paths):
        actual_oid = _git_output(
            repository_root,
            (
                "hash-object",
                "--no-filters",
                "--",
                os.fspath(extracted_root / PurePosixPath(path)),
            ),
        )
        if actual_oid is None or actual_oid.strip() != expected_oids[path]:
            return (
                ValidationIssue(
                    location=f"{location}:artifacts.sdist",
                    message="게시 sdist source byte가 tag Git tree와 다릅니다.",
                ),
            )

    try:
        service = DatasetCatalogService(RepositoryConfig(repository_root=extracted_root))
        structural_status = service.validate_repository()
        audit = service.audit_repository()
    except (KODFCError, OSError, ValueError):
        return (
            ValidationIssue(
                location=f"{location}:artifacts.sdist",
                message="게시 sdist의 catalog·card·profile 구조 검증에 실패했습니다.",
            ),
        )
    if not structural_status.is_valid or not audit.is_valid:
        return (
            ValidationIssue(
                location=f"{location}:artifacts.sdist",
                message="게시 sdist의 repository status 또는 audit가 유효하지 않습니다.",
            ),
        )
    return ()


def _verify_local_git_state(
    repository_root: Path,
    record: Mapping[str, Any],
    location: str,
) -> _LocalPublicationVerification:
    tag = cast(str, record["tag"])
    commit_sha = cast(str, record["commit_sha"])
    repository_url = cast(str, record["repository_url"])
    inside = _git_output(repository_root, ("rev-parse", "--is-inside-work-tree"))
    if inside is None or inside.strip() != "true":
        return _unavailable(
            location,
            "이 source snapshot에는 검증 가능한 로컬 Git metadata가 없습니다.",
        )
    issues: list[ValidationIssue] = []
    failed = False
    unavailable = False
    peeled = _git_output(
        repository_root,
        ("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}^{{commit}}"),
        allowed_return_codes=frozenset({0, 1}),
    )
    if peeled is None or not peeled.strip():
        unavailable = True
        issues.append(
            ValidationIssue(
                location=f"{location}:tag",
                message="게시 tag가 이 로컬 Git snapshot에 없습니다.",
            )
        )
    elif peeled.strip() != commit_sha:
        failed = True
        issues.append(
            ValidationIssue(
                location=f"{location}:tag",
                message="로컬 Git tag가 기록한 commit을 가리키지 않습니다.",
            )
        )

    head = _git_output(repository_root, ("rev-parse", "--verify", "HEAD"))
    if head is None or not head.strip():
        unavailable = True
        issues.append(
            ValidationIssue(
                location=f"{location}:commit_sha",
                message="게시 후 증거 commit의 로컬 HEAD를 확인할 수 없습니다.",
            )
        )
    elif head.strip() == commit_sha:
        failed = True
        issues.append(
            ValidationIssue(
                location=f"{location}:commit_sha",
                message=(
                    "strict 게시 검증은 tag commit이 아니라 게시 후 증거 commit에서 "
                    "실행해야 합니다."
                ),
            )
        )
    else:
        ancestor = _git_output(
            repository_root,
            ("merge-base", "--is-ancestor", commit_sha, "HEAD"),
        )
        if ancestor is None:
            failed = True
            issues.append(
                ValidationIssue(
                    location=f"{location}:commit_sha",
                    message="게시 tag commit이 현재 증거 commit의 조상이 아닙니다.",
                )
            )

        changed_output = _git_output(
            repository_root,
            (
                "diff",
                "--name-only",
                "-z",
                "--no-renames",
                f"{commit_sha}..HEAD",
                "--",
            ),
        )
        if changed_output is None:
            unavailable = True
            issues.append(
                ValidationIssue(
                    location=location,
                    message="tag와 게시 후 증거 commit의 변경 경로를 확인할 수 없습니다.",
                )
            )
        else:
            changed_paths = frozenset(path for path in changed_output.split("\0") if path)
            unexpected_path_count = len(changed_paths - POST_TARGET_EVIDENCE_PATHS)
            if RELEASE_PUBLICATION_PATH not in changed_paths:
                failed = True
                issues.append(
                    ValidationIssue(
                        location=location,
                        message=(
                            "게시 후 증거 commit이 고정 release ledger를 추가·변경하지 않았습니다."
                        ),
                    )
                )
            if unexpected_path_count:
                failed = True
                issues.append(
                    ValidationIssue(
                        location=location,
                        message=(
                            "게시 후 증거 commit에는 고정 program evidence 외의 변경이 "
                            f"{unexpected_path_count}건 있습니다."
                        ),
                    )
                )

    worktree_status = _git_output(
        repository_root,
        ("status", "--porcelain=v1", "-z", "--untracked-files=all"),
    )
    if worktree_status is None:
        unavailable = True
        issues.append(
            ValidationIssue(
                location=location,
                message="게시 후 증거 worktree 상태를 확인할 수 없습니다.",
            )
        )
    elif worktree_status:
        failed = True
        issues.append(
            ValidationIssue(
                location=location,
                message="strict 게시 검증은 변경 사항이 없는 증거 worktree에서 실행해야 합니다.",
            )
        )

    remote_output = _git_output(
        repository_root,
        ("config", "--local", "--get-regexp", r"^remote\..*\.url$"),
        allowed_return_codes=frozenset({0, 1}),
    )
    remote_urls: list[str] = []
    if remote_output is not None:
        for line in remote_output.splitlines():
            _, separator, value = line.partition(" ")
            if separator and value:
                remote_urls.append(value)
    if not remote_urls:
        unavailable = True
        issues.append(
            ValidationIssue(
                location=f"{location}:repository_url",
                message="게시 repository와 대조할 로컬 Git remote가 없습니다.",
            )
        )
    elif not any(_same_repository_url(remote_url, repository_url) for remote_url in remote_urls):
        failed = True
        issues.append(
            ValidationIssue(
                location=f"{location}:repository_url",
                message="기록한 HTTPS repository URL과 로컬 Git remote가 다릅니다.",
            )
        )
    if failed:
        return _LocalPublicationVerification("failed", tuple(issues))
    if unavailable:
        return _LocalPublicationVerification("not_verifiable", tuple(issues))
    return _LocalPublicationVerification("verified", ())


def _unavailable(location: str, message: str) -> _LocalPublicationVerification:
    return _LocalPublicationVerification(
        "not_verifiable",
        (ValidationIssue(location=location, message=message),),
    )


def _failed(location: str, message: str) -> _LocalPublicationVerification:
    return _LocalPublicationVerification(
        "failed",
        (ValidationIssue(location=location, message=message),),
    )


def _git_output(
    repository_root: Path,
    arguments: tuple[str, ...],
    *,
    allowed_return_codes: frozenset[int] = frozenset({0}),
) -> str | None:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_") and key not in {"SSH_ASKPASS", "GIT_ASKPASS"}
    }
    environment.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "LC_ALL": "C",
        }
    )
    try:
        completed = subprocess.run(
            ("git", "--no-optional-locks", "-C", os.fspath(repository_root), *arguments),
            check=False,
            capture_output=True,
            env=environment,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if (
        completed.returncode not in allowed_return_codes
        or len(completed.stdout) > MAX_GIT_OUTPUT_BYTES
    ):
        return None
    try:
        return completed.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _check_release_url(
    value: object,
    *,
    location: str,
    kind: str,
    tag: str,
    issues: list[ValidationIssue],
) -> SplitResult | None:
    if not isinstance(value, str):
        return None
    try:
        validate_public_url(value, field=location)
        parsed = urlsplit(value)
        hostname = parsed.hostname
        if (
            value != value.strip()
            or parsed.scheme.casefold() != "https"
            or hostname is None
            or parsed.fragment
            or parsed.query
            or unquote(parsed.path) != parsed.path
            or "//" in parsed.path
            or _is_reserved_hostname(hostname)
        ):
            raise ValueError
        path_parts = _decoded_path_parts(parsed)
        if any(
            part in {"", ".", ".."}
            or "/" in part
            or "\\" in part
            or part.casefold() in _PLACEHOLDER_PATH_PARTS
            for part in path_parts
        ):
            raise ValueError
        if kind == "repository" and len(path_parts) < 2:
            raise ValueError
    except (NormalizationError, UnicodeError, ValueError):
        issues.append(
            ValidationIssue(
                location=location,
                message=(
                    "릴리스 근거 URL은 credential·query·fragment·예시/예약 주소가 없는 "
                    "공개 HTTPS URL이어야 합니다."
                ),
            )
        )
        return None
    return parsed


def _check_url_belongs_to_repository(
    repository: SplitResult,
    candidate: SplitResult,
    *,
    location: str,
    kind: str,
    tag: str,
    issues: list[ValidationIssue],
) -> None:
    repository_parts = _decoded_path_parts(repository)
    candidate_parts = _decoded_path_parts(candidate)
    same_host = _normalized_origin(repository) == _normalized_origin(candidate)
    remainder = candidate_parts[len(repository_parts) :]
    belongs = (
        same_host
        and candidate_parts[: len(repository_parts)] == repository_parts
        and len(candidate_parts) > len(repository_parts)
        and candidate_parts[-1] == tag
    )
    if kind == "tag":
        belongs = belongs and any(part in {"tag", "tags", "tree"} for part in remainder[:-1])
    elif kind == "release":
        belongs = belongs and "releases" in remainder[:-1]
    if not belongs:
        issues.append(
            ValidationIssue(
                location=location,
                message=f"{kind} URL은 repository 아래에서 정확한 tag를 가리켜야 합니다.",
            )
        )


def _same_repository_url(left: str, right: str) -> bool:
    left_normalized = _normalized_repository_url(left)
    right_normalized = _normalized_repository_url(right)
    return left_normalized is not None and left_normalized == right_normalized


def _normalized_repository_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.casefold() != "https" or parsed.hostname is None:
            return None
        canonical = canonical_public_url(value, field="repository_url")
        parts = urlsplit(canonical)
        if parts.query or parts.fragment or _is_reserved_hostname(cast(str, parts.hostname)):
            return None
        path = parts.path.rstrip("/")
        if path.casefold().endswith(".git"):
            path = path[:-4]
        return urlunsplit(("https", parts.netloc.casefold(), path, "", ""))
    except (NormalizationError, UnicodeError, ValueError):
        return None


def _is_reserved_hostname(hostname: str) -> bool:
    normalized = hostname.rstrip(".").casefold()
    if (
        normalized in _RESERVED_HOSTS
        or any(normalized.endswith(suffix) for suffix in _RESERVED_HOST_SUFFIXES)
        or "." not in normalized
    ):
        return True
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return not address.is_global


def _decoded_path_parts(parsed: SplitResult) -> tuple[str, ...]:
    return tuple(unquote(part) for part in parsed.path.split("/") if part)


def _normalized_origin(parsed: SplitResult) -> tuple[str, int] | None:
    hostname = parsed.hostname
    if hostname is None:
        return None
    try:
        normalized_hostname = hostname.encode("idna").decode("ascii").casefold()
        port = parsed.port or 443
    except (UnicodeError, ValueError):
        return None
    return normalized_hostname, port


def _check_human(value: object, *, location: str, issues: list[ValidationIssue]) -> None:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or looks_automated_reviewer(value)
        or bool(set(re.findall(r"[a-z0-9]+", value.casefold())) & _AUTOMATION_IDENTITY_TOKENS)
    ):
        issues.append(
            ValidationIssue(
                location=location,
                message="빈 값이나 자동화 식별자는 릴리스 사람 승인 주체로 사용할 수 없습니다.",
            )
        )


def _normalized_identity(value: object) -> str | None:
    return value.strip().casefold() if isinstance(value, str) and value.strip() else None


def _parse_timestamp(value: str) -> datetime | None:
    normalized = value.strip()
    if normalized.endswith(("Z", "z")):
        normalized = f"{normalized[:-1]}+00:00"
    if len(normalized) > 10 and normalized[10] == "t":
        normalized = f"{normalized[:10]}T{normalized[11:]}"
    try:
        result = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    return result if result.tzinfo is not None else None


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    seen_casefold: dict[str, str] = {}
    for key, value in pairs:
        folded = key.casefold()
        if key in result:
            raise _UnsafeJSONError("중복 JSON 키가 있습니다.")
        if folded in seen_casefold:
            raise _UnsafeJSONError("대소문자만 다른 JSON 키가 충돌합니다.")
        seen_casefold[folded] = key
        result[key] = value
    return result


def _ensure_document_depth(value: object) -> None:
    stack: list[tuple[object, int]] = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > MAX_DOCUMENT_DEPTH:
            raise ValueError(f"문서 중첩 깊이는 {MAX_DOCUMENT_DEPTH}단계를 초과할 수 없습니다.")
        if isinstance(current, dict):
            stack.extend((child, depth + 1) for child in current.values())
        elif isinstance(current, list):
            stack.extend((child, depth + 1) for child in current)


def _safe_filename(value: str) -> str | None:
    if (
        not value
        or len(value) > 255
        or "\\" in value
        or "/" in value
        or any(ord(character) < 32 for character in value)
        or not _PATH_COMPONENT.fullmatch(value)
    ):
        return None
    return value


def _safe_relative_parts(value: str) -> tuple[str, ...] | None:
    if (
        not value
        or len(value) > 4096
        or "\\" in value
        or "?" in value
        or "#" in value
        or any(ord(character) < 32 for character in value)
    ):
        return None
    candidate = PurePosixPath(value)
    parts = candidate.parts
    if (
        candidate.is_absolute()
        or candidate.as_posix() != value
        or not 1 <= len(parts) <= MAX_PATH_DEPTH
        or any(part in {"", ".", ".."} or not _PATH_COMPONENT.fullmatch(part) for part in parts)
    ):
        return None
    return tuple(parts)


def _read_repository_file(
    repository_root: Path,
    relative_path: str,
    *,
    max_bytes: int,
) -> tuple[bool, bytes | None, ValidationIssue | None]:
    """저장소 파일을 no-follow descriptor로 읽고 hardlink·rename 경합을 거부한다."""

    parts = _safe_relative_parts(relative_path)
    if parts is None:
        return (
            False,
            None,
            ValidationIssue(location=relative_path, message="안전하지 않은 저장소 상대경로입니다."),
        )

    root_descriptor = -1
    directory_descriptors: list[int] = []
    file_descriptor = -1
    present = False
    try:
        root_initial = repository_root.lstat()
        root_descriptor = os.open(repository_root, _secure_open_flags(directory=True))
        root_opened = os.fstat(root_descriptor)
        if not stat.S_ISDIR(root_opened.st_mode) or _identity(root_initial) != _identity(
            root_opened
        ):
            raise OSError("저장소 루트가 여는 중 변경되었습니다.")

        parent_descriptor = root_descriptor
        directory_chain: list[tuple[int, str, os.stat_result]] = []
        for component in parts[:-1]:
            try:
                descriptor = os.open(
                    component,
                    _secure_open_flags(directory=True),
                    dir_fd=parent_descriptor,
                )
            except FileNotFoundError:
                return False, None, None
            opened = os.fstat(descriptor)
            if not stat.S_ISDIR(opened.st_mode):
                os.close(descriptor)
                raise OSError("고정 경로의 중간 구성요소가 디렉터리가 아닙니다.")
            directory_descriptors.append(descriptor)
            directory_chain.append((parent_descriptor, component, opened))
            parent_descriptor = descriptor

        try:
            file_descriptor = os.open(
                parts[-1],
                _secure_open_flags(),
                dir_fd=parent_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        present = True
        before = os.fstat(file_descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise OSError("고정 증거 경로는 일반 파일이어야 합니다.")
        if before.st_nlink != 1:
            raise OSError("고정 증거와 artifact는 hardlink일 수 없습니다.")
        if before.st_size > max_bytes:
            raise OSError(f"파일이 {max_bytes}바이트 한도를 초과합니다.")

        chunks: list[bytes] = []
        total_bytes = 0
        while total_bytes <= max_bytes:
            chunk = os.read(file_descriptor, min(64 * 1024, max_bytes + 1 - total_bytes))
            if not chunk:
                break
            chunks.append(chunk)
            total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise OSError(f"파일이 {max_bytes}바이트 한도를 초과합니다.")
        after = os.fstat(file_descriptor)
        if _identity(before) != _identity(after):
            raise OSError("파일이 읽는 중 변경되었습니다.")

        current_descriptor = os.open(
            parts[-1],
            _secure_open_flags(),
            dir_fd=parent_descriptor,
        )
        try:
            if _identity(after) != _identity(os.fstat(current_descriptor)):
                raise OSError("고정 파일 경로가 읽는 중 교체되었습니다.")
        finally:
            os.close(current_descriptor)

        for parent, component, expected in directory_chain:
            current_directory = os.open(
                component,
                _secure_open_flags(directory=True),
                dir_fd=parent,
            )
            try:
                if _identity(expected) != _identity(os.fstat(current_directory)):
                    raise OSError("고정 디렉터리 경로가 읽는 중 교체되었습니다.")
            finally:
                os.close(current_directory)
        if _identity(root_opened) != _identity(repository_root.lstat()):
            raise OSError("저장소 루트가 읽는 중 교체되었습니다.")
        return True, b"".join(chunks), None
    except OSError as error:
        return (
            present,
            None,
            ValidationIssue(
                location=relative_path,
                message=f"고정 경로를 안전하게 읽을 수 없습니다: {_safe_os_error_message(error)}",
            ),
        )
    finally:
        if file_descriptor >= 0:
            os.close(file_descriptor)
        for descriptor in reversed(directory_descriptors):
            os.close(descriptor)
        if root_descriptor >= 0:
            os.close(root_descriptor)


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
        raise OSError("안전한 descriptor 기반 파일 열기를 지원하지 않는 환경입니다.")
    flags = os.O_RDONLY | no_follow | getattr(os, "O_CLOEXEC", 0)
    return flags | directory_flag if directory else flags | non_block


def _safe_os_error_message(error: OSError) -> str:
    if error.filename is not None or error.filename2 is not None:
        return error.strerror or "운영체제 경로 검사가 실패했습니다."
    return str(error)


def _identity(status_result: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        status_result.st_dev,
        status_result.st_ino,
        status_result.st_nlink,
        status_result.st_mode,
        status_result.st_size,
        status_result.st_mtime_ns,
        status_result.st_ctime_ns,
    )
