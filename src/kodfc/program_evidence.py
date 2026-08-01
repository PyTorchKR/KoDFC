"""지원 프로그램 실행 증거를 고정 저장소 경로에서 안전하게 검증한다."""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path, PurePosixPath
from typing import Any, Final, cast
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

from kodfc.acceptance import looks_automated_reviewer
from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import canonical_public_url, validate_public_url
from kodfc.evidence_references import is_ci_run_reference, is_pull_request_reference
from kodfc.json_safety import loads_finite_json
from kodfc.release_evidence import RELEASE_PUBLICATION_PATH, ReleaseEvidenceReport
from kodfc.release_evidence import validate_release_evidence as validate_release_publications
from kodfc.schema_store import load_schema
from kodfc.validation import (
    ValidationIssue,
    parse_and_validate_card_content,
    parse_and_validate_catalog_content,
    parse_and_validate_profile_content,
)

EVIDENCE_DIRECTORY: Final = "evidence/program"
ADAPTER_APPROVAL_PATH: Final = f"{EVIDENCE_DIRECTORY}/adapter-approvals.jsonl"
EXTERNAL_SESSION_PATH: Final = f"{EVIDENCE_DIRECTORY}/external-user-sessions.jsonl"
MONTHLY_GATE_PATH: Final = f"{EVIDENCE_DIRECTORY}/monthly-gates.jsonl"

MAX_EVIDENCE_FILE_BYTES: Final = 8 * 1024 * 1024
MAX_ARTIFACT_BYTES: Final = 16 * 1024 * 1024
MAX_DOCUMENT_DEPTH: Final = 32
MAX_PATH_DEPTH: Final = 32
_PATH_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_AUTOMATION_IDENTITY_TOKENS: Final = frozenset(
    {
        "agent",
        "assistant",
        "chatgpt",
        "ci",
        "claude",
        "copilot",
        "dependabot",
        "gemini",
        "gpt",
        "llm",
        "renovate",
    }
)
_COUNT_FIELDS: Final = (
    "catalogs",
    "fitness_cards",
    "local_profiles",
    "pytorch_examples",
    "official_provider_adapters",
    "external_user_sessions",
    "large_profiles",
)

CANONICAL_GATE_COMMANDS: Final[dict[str, str]] = {
    "uv_lock": "uv lock --check",
    "dependency_sync": "uv sync --all-groups --frozen",
    "ruff_check": "uv run ruff check .",
    "ruff_format": "uv run ruff format --check .",
    "mypy": "uv run mypy",
    "pytest_coverage": (
        "uv run pytest --cov=kodfc --cov-branch --cov-report=term-missing --cov-fail-under=80"
    ),
    "repository_status": "uv run kodfc repository status --repository-root .",
    "repository_audit": "uv run kodfc repository audit --repository-root .",
    "program_evidence": "uv run kodfc evidence status --repository-root .",
    "remote_ci_evidence": "uv run kodfc evidence remote-ci --repository-root .",
    "distribution_build": "uv build --no-build-isolation --offline",
    "archive_checksums_write": (
        "uv run --frozen python scripts/release_artifacts.py checksums write --dist-dir dist"
    ),
    "archive_checksums_verify": (
        "uv run --frozen python scripts/release_artifacts.py checksums verify --dist-dir dist"
    ),
    "wheel_inspect": (
        "uv run --frozen python scripts/release_artifacts.py wheel inspect --dist-dir dist"
    ),
    "sdist_inspect": (
        "uv run --frozen python scripts/release_artifacts.py sdist inspect --dist-dir dist "
        "--extract-to .sdist-inspect"
    ),
    "sdist_repository_status": (
        "uv run --frozen kodfc repository status --repository-root .sdist-inspect/kodfc-0.1.0"
    ),
    "sdist_repository_audit": (
        "uv run --frozen kodfc repository audit --repository-root .sdist-inspect/kodfc-0.1.0"
    ),
    "sdist_evidence_status": (
        "uv run --frozen kodfc evidence status --repository-root .sdist-inspect/kodfc-0.1.0"
    ),
    "fresh_wheel_environment": "uv venv .venv-smoke --python 3.12",
    "fresh_wheel_install": (
        "uv pip install --python .venv-smoke/bin/python --offline dist/kodfc-0.1.0-py3-none-any.whl"
    ),
    "fresh_wheel_torch_free": (
        ".venv-smoke/bin/python -c 'import importlib.util; "
        'assert importlib.util.find_spec("torch") is None\''
    ),
    "fresh_wheel_cli_smoke": ".venv-smoke/bin/kodfc --version",
    "fresh_wheel_profile_smoke": (
        ".venv-smoke/bin/kodfc profile nia-aihub-catalog.synthetic.csv "
        "--allowed-root examples/end-to-end --max-records 10 --sample-size 2 "
        "--output-format json > /dev/null"
    ),
    "fresh_wheel_mcp_smoke": (
        ".venv-smoke/bin/python scripts/smoke_installed_mcp.py --repository-root ."
    ),
    "official_adapter_contract": ("uv run pytest tests/test_nia_aihub_catalog_adapter.py"),
    "acceptance_audit_contract": "uv run pytest tests/test_repository_audit.py",
    "card_workflow_contract": "uv run pytest tests/test_cleanroom_workflow.py",
    "golden_repository_mcp_contract": "uv run pytest tests/test_golden_repository.py",
    "analysis_candidate_contract": "uv run pytest tests/test_analysis_candidates.py",
    "profile_reproducibility_contract": (
        "uv run pytest tests/test_profilers.py tests/test_profile_output.py "
        "tests/test_execution_evidence.py"
    ),
    "pytorch_cpu_contract": ("uv run --frozen --extra pytorch pytest tests/pytorch"),
    "large_profile_contract": (
        "uv run pytest tests/test_profilers.py tests/test_profile_output.py "
        "tests/test_execution_evidence.py"
    ),
    "cleanroom_contract": (
        "uv run pytest tests/test_cleanroom_workflow.py tests/test_program_evidence.py"
    ),
    "release_contract": (
        "uv run pytest tests/test_release_artifacts.py tests/test_release_evidence.py"
    ),
    "final_readiness_contract": "uv run pytest tests/test_roadmap_readiness.py",
    "public_api_contract": "uv run pytest tests/test_public_api_surface.py",
}

_CORE_GATE_CHECK_IDS: Final = frozenset(
    {
        "uv_lock",
        "dependency_sync",
        "ruff_check",
        "ruff_format",
        "mypy",
        "pytest_coverage",
        "repository_status",
        "repository_audit",
        "program_evidence",
        "remote_ci_evidence",
        "distribution_build",
        "archive_checksums_write",
        "archive_checksums_verify",
        "wheel_inspect",
        "sdist_inspect",
        "sdist_repository_status",
        "sdist_repository_audit",
        "sdist_evidence_status",
        "fresh_wheel_environment",
        "fresh_wheel_install",
        "fresh_wheel_torch_free",
        "fresh_wheel_cli_smoke",
        "fresh_wheel_profile_smoke",
        "fresh_wheel_mcp_smoke",
    }
)

REQUIRED_GATE_CHECK_IDS: Final[dict[str, frozenset[str]]] = {
    "2026-07": _CORE_GATE_CHECK_IDS,
    "2026-08": frozenset(
        {
            "official_adapter_contract",
            "acceptance_audit_contract",
            "card_workflow_contract",
            "golden_repository_mcp_contract",
            "analysis_candidate_contract",
        }
    ),
    "2026-09": frozenset({"profile_reproducibility_contract", "pytorch_cpu_contract"}),
    "2026-10": frozenset({"large_profile_contract", "cleanroom_contract"}),
    "2026-11": _CORE_GATE_CHECK_IDS
    | {
        "release_contract",
        "final_readiness_contract",
        "public_api_contract",
    },
}


class _DuplicateKeyError(ValueError):
    """JSON 객체에 중복 키가 있을 때 발생한다."""


@dataclass(frozen=True, slots=True)
class EvidenceFileReport:
    """한 고정 JSONL 증거 파일의 검증 결과."""

    path: str
    present: bool
    checked_items: int
    record_count: int
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """읽기·구문·스키마·의미 검증 문제가 없으면 참이다."""

        return not self.issues

    @property
    def accepted_count(self) -> int:
        """파일 전체가 유효할 때만 승인 수량을 반환한다."""

        return self.record_count if self.is_valid else 0

    def as_dict(self) -> dict[str, object]:
        """결정적 JSON 직렬화 형태를 반환한다."""

        issues = sorted(self.issues, key=lambda issue: (issue.location, issue.message))
        return {
            "path": self.path,
            "present": self.present,
            "checked_items": self.checked_items,
            "record_count": self.record_count,
            "accepted_count": self.accepted_count,
            "issue_count": len(issues),
            "is_valid": not issues,
            "issues": [{"location": issue.location, "message": issue.message} for issue in issues],
        }


@dataclass(frozen=True, slots=True)
class GateEvidenceSnapshot:
    """readiness 교차 검증에 필요한 월별 manifest의 비민감 snapshot."""

    month: str
    commit_sha: str
    repository_audit_sha256: str | None
    accepted_counts: Mapping[str, int]
    accepted_ids: Mapping[str, tuple[str, ...]] | None
    passed_check_ids: tuple[str, ...] = ()
    owner_roles: tuple[str, ...] = ()
    ci_url: str | None = None
    review_url: str | None = None
    release_url: str | None = None
    all_commands_passed: bool = False

    def as_dict(self) -> dict[str, object]:
        """결정적인 JSON 직렬화 형태를 반환한다."""

        return {
            "month": self.month,
            "commit_sha": self.commit_sha,
            "repository_audit_sha256": self.repository_audit_sha256,
            "accepted_counts": dict(sorted(self.accepted_counts.items())),
            "accepted_ids": (
                {name: list(ids) for name, ids in sorted(self.accepted_ids.items())}
                if self.accepted_ids is not None
                else None
            ),
            "passed_check_ids": list(self.passed_check_ids),
            "owner_roles": list(self.owner_roles),
            "evidence_urls": {
                "ci": self.ci_url,
                "review": self.review_url,
                "release": self.release_url,
            },
            "all_commands_passed": self.all_commands_passed,
        }


@dataclass(frozen=True, slots=True)
class ProgramEvidenceReport:
    """지원 프로그램 실행 증거 파일과 파일 사이 불변식의 통합 결과."""

    adapter_approvals: EvidenceFileReport
    external_user_sessions: EvidenceFileReport
    monthly_gates: EvidenceFileReport
    release_publications: ReleaseEvidenceReport
    latest_gate_month: str | None
    latest_gate_accepted_counts: Mapping[str, int] | None
    cross_file_issues: tuple[ValidationIssue, ...]
    accepted_adapter_ids: tuple[str, ...] = ()
    accepted_session_ids: tuple[str, ...] = ()
    gate_snapshots: tuple[GateEvidenceSnapshot, ...] = ()
    latest_gate_commit_sha: str | None = None
    latest_gate_repository_audit_sha256: str | None = None
    latest_gate_accepted_ids: Mapping[str, tuple[str, ...]] | None = None

    @property
    def is_valid(self) -> bool:
        """모든 파일과 교차 검사가 유효하면 참이다."""

        return (
            self.adapter_approvals.is_valid
            and self.external_user_sessions.is_valid
            and self.monthly_gates.is_valid
            and self.release_publications.is_valid
            and not self.cross_file_issues
        )

    def as_dict(self) -> dict[str, object]:
        """CLI가 출력할 결정적이고 경로 비노출인 보고서를 반환한다."""

        cross_file_issues = sorted(
            self.cross_file_issues,
            key=lambda issue: (issue.location, issue.message),
        )
        return {
            "schema_version": "0.1.0",
            "paths": {
                "adapter_approvals": ADAPTER_APPROVAL_PATH,
                "external_user_sessions": EXTERNAL_SESSION_PATH,
                "monthly_gates": MONTHLY_GATE_PATH,
                "release_publications": RELEASE_PUBLICATION_PATH,
            },
            "accepted_counts": {
                "official_provider_adapters": self.adapter_approvals.accepted_count,
                "external_user_sessions": self.external_user_sessions.accepted_count,
                "monthly_gates": self.monthly_gates.accepted_count,
                "published_releases": self.release_publications.accepted_count,
            },
            "release_ready": self.release_publications.is_ready,
            "accepted_ids": {
                "official_provider_adapters": list(self.accepted_adapter_ids),
                "external_user_sessions": list(self.accepted_session_ids),
            },
            "latest_gate_month": self.latest_gate_month,
            "latest_gate_commit_sha": self.latest_gate_commit_sha,
            "latest_gate_repository_audit_sha256": (self.latest_gate_repository_audit_sha256),
            "latest_gate_accepted_counts": (
                dict(sorted(self.latest_gate_accepted_counts.items()))
                if self.latest_gate_accepted_counts is not None
                else None
            ),
            "latest_gate_accepted_ids": (
                {name: list(ids) for name, ids in sorted(self.latest_gate_accepted_ids.items())}
                if self.latest_gate_accepted_ids is not None
                else None
            ),
            "gate_snapshots": [snapshot.as_dict() for snapshot in self.gate_snapshots],
            "files": {
                "adapter_approvals": self.adapter_approvals.as_dict(),
                "external_user_sessions": self.external_user_sessions.as_dict(),
                "monthly_gates": self.monthly_gates.as_dict(),
                "release_publications": self.release_publications.as_dict(),
            },
            "cross_file_issue_count": len(cross_file_issues),
            "cross_file_issues": [
                {"location": issue.location, "message": issue.message}
                for issue in cross_file_issues
            ],
            "is_valid": self.is_valid,
        }


@dataclass(frozen=True, slots=True)
class _ParsedFile:
    report: EvidenceFileReport
    records: tuple[dict[str, Any], ...]


def validate_program_evidence(repository_root: Path) -> ProgramEvidenceReport:
    """고정 경로의 adapter·session·gate·release 증거를 읽기 전용 검증한다."""

    adapters = _load_jsonl_records(
        repository_root,
        path=ADAPTER_APPROVAL_PATH,
        schema_name="adapter-approval-record",
        identity_field="adapter_id",
        semantic_validator=lambda record, location: _validate_adapter_record(
            repository_root,
            record,
            location,
        ),
        semantic_key_factory=_adapter_semantic_key,
        semantic_key_label="adapter 공식 snapshot·artifact 증거",
    )
    sessions = _load_jsonl_records(
        repository_root,
        path=EXTERNAL_SESSION_PATH,
        schema_name="external-user-session",
        identity_field="session_id",
        semantic_validator=lambda record, location: _validate_external_session(
            repository_root,
            record,
            location,
        ),
        semantic_key_factory=_external_session_semantic_key,
        semantic_key_label="외부 사용자 session 핵심 증거",
    )
    gates = _load_jsonl_records(
        repository_root,
        path=MONTHLY_GATE_PATH,
        schema_name="monthly-gate-manifest",
        identity_field="month",
        semantic_validator=_validate_monthly_gate,
        sequence_validator=_validate_gate_sequence,
    )
    releases = validate_release_publications(repository_root)

    latest_gate = (
        max(gates.records, key=lambda record: cast(str, record["month"]))
        if gates.report.is_valid and gates.records
        else None
    )
    accepted_adapter_ids = tuple(
        sorted(cast(str, record["adapter_id"]) for record in adapters.records)
    )
    accepted_session_ids = tuple(
        sorted(cast(str, record["session_id"]) for record in sessions.records)
    )
    cross_file_issues = _validate_cross_file_counts(
        latest_gate,
        adapter_count=adapters.report.accepted_count,
        session_count=sessions.report.accepted_count,
        adapter_ids=accepted_adapter_ids,
        session_ids=accepted_session_ids,
        source_files_valid=(adapters.report.is_valid and sessions.report.is_valid),
    )
    gate_snapshots = (
        tuple(
            _gate_snapshot(record)
            for record in sorted(gates.records, key=lambda item: item["month"])
        )
        if gates.report.is_valid
        else ()
    )
    latest_ids = _accepted_id_snapshot(latest_gate)
    return ProgramEvidenceReport(
        adapter_approvals=adapters.report,
        external_user_sessions=sessions.report,
        monthly_gates=gates.report,
        release_publications=releases,
        accepted_adapter_ids=accepted_adapter_ids if adapters.report.is_valid else (),
        accepted_session_ids=accepted_session_ids if sessions.report.is_valid else (),
        gate_snapshots=gate_snapshots,
        latest_gate_month=(cast(str, latest_gate["month"]) if latest_gate is not None else None),
        latest_gate_commit_sha=(
            cast(str, latest_gate["commit_sha"]) if latest_gate is not None else None
        ),
        latest_gate_repository_audit_sha256=(
            cast(str, latest_gate["repository_audit_sha256"])
            if latest_gate is not None and "repository_audit_sha256" in latest_gate
            else None
        ),
        latest_gate_accepted_counts=(
            cast(Mapping[str, int], latest_gate["accepted_counts"])
            if latest_gate is not None
            else None
        ),
        latest_gate_accepted_ids=latest_ids,
        cross_file_issues=tuple(cross_file_issues),
    )


def _gate_snapshot(record: Mapping[str, Any]) -> GateEvidenceSnapshot:
    commands = cast(list[Mapping[str, Any]], record["commands"])
    owners = cast(Mapping[str, Any], record["owners"])
    evidence_urls = cast(Mapping[str, Any], record["evidence_urls"])
    return GateEvidenceSnapshot(
        month=cast(str, record["month"]),
        commit_sha=cast(str, record["commit_sha"]),
        repository_audit_sha256=(
            cast(str, record["repository_audit_sha256"])
            if "repository_audit_sha256" in record
            else None
        ),
        accepted_counts=dict(cast(Mapping[str, int], record["accepted_counts"])),
        accepted_ids=_accepted_id_snapshot(record),
        passed_check_ids=tuple(
            sorted(
                cast(str, command["check_id"])
                for command in commands
                if command["status"] == "passed" and command["exit_code"] == 0
            )
        ),
        owner_roles=tuple(sorted(owners)),
        ci_url=cast(str | None, evidence_urls["ci"]),
        review_url=cast(str | None, evidence_urls["review"]),
        release_url=cast(str | None, evidence_urls["release"]),
        all_commands_passed=all(
            command["status"] == "passed" and command["exit_code"] == 0 for command in commands
        ),
    )


def _accepted_id_snapshot(
    record: Mapping[str, Any] | None,
) -> Mapping[str, tuple[str, ...]] | None:
    if record is None or "accepted_ids" not in record:
        return None
    accepted_ids = cast(Mapping[str, list[str]], record["accepted_ids"])
    return {name: tuple(sorted(values)) for name, values in sorted(accepted_ids.items())}


def _load_jsonl_records(
    repository_root: Path,
    *,
    path: str,
    schema_name: str,
    identity_field: str,
    semantic_validator: Callable[[Mapping[str, Any], str], list[ValidationIssue]],
    semantic_key_factory: Callable[[Mapping[str, Any]], tuple[str, ...]] | None = None,
    semantic_key_label: str | None = None,
    sequence_validator: Callable[[tuple[dict[str, Any], ...]], list[ValidationIssue]] | None = None,
) -> _ParsedFile:
    present, payload, read_issue = _read_repository_file(
        repository_root,
        path,
        max_bytes=MAX_EVIDENCE_FILE_BYTES,
    )
    if read_issue is not None:
        return _ParsedFile(
            report=EvidenceFileReport(path, present, 0, 0, (read_issue,)),
            records=(),
        )
    if payload is None:
        return _ParsedFile(
            report=EvidenceFileReport(path, False, 0, 0, ()),
            records=(),
        )
    try:
        content = payload.decode("utf-8")
    except UnicodeDecodeError:
        return _ParsedFile(
            report=EvidenceFileReport(
                path,
                True,
                0,
                0,
                (
                    ValidationIssue(
                        location=path,
                        message="증거 파일은 유효한 UTF-8이어야 합니다.",
                    ),
                ),
            ),
            records=(),
        )

    validator = Draft202012Validator(load_schema(schema_name), format_checker=FormatChecker())
    issues: list[ValidationIssue] = []
    records: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    seen_semantic_keys: dict[tuple[str, ...], int] = {}
    checked_items = 0
    for line_number, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        checked_items += 1
        location = f"{path}:line {line_number}"
        try:
            instance = loads_finite_json(line, object_pairs_hook=_unique_json_object)
            _ensure_document_depth(instance)
        except (_DuplicateKeyError, ValueError, RecursionError) as error:
            issues.append(
                ValidationIssue(
                    location=location,
                    message=f"증거 JSON을 안전하게 해석할 수 없습니다: {error}",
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
                        f"{schema_name} 스키마의 {schema_error.validator!s} "
                        "제약을 통과하지 못했습니다."
                    ),
                )
            )
        if schema_errors or not isinstance(instance, dict):
            continue

        record = cast(dict[str, Any], instance)
        identity = cast(str, record[identity_field])
        first_line = seen.get(identity)
        if first_line is not None:
            issues.append(
                ValidationIssue(
                    location=f"{location}:{identity_field}",
                    message=f"{identity_field}가 line {first_line}과 중복됩니다: {identity}",
                )
            )
            continue
        seen[identity] = line_number
        if semantic_key_factory is not None:
            semantic_key = semantic_key_factory(record)
            first_semantic_line = seen_semantic_keys.get(semantic_key)
            if first_semantic_line is not None:
                issues.append(
                    ValidationIssue(
                        location=f"{location}:{identity_field}",
                        message=(
                            f"{semantic_key_label or 'record 의미 증거'}가 line "
                            f"{first_semantic_line}과 중복됩니다. "
                            "ID 변경만으로 별도 증거가 되지 않습니다."
                        ),
                    )
                )
                continue
            seen_semantic_keys[semantic_key] = line_number
        semantic_issues = semantic_validator(record, location)
        issues.extend(semantic_issues)
        if not semantic_issues:
            records.append(record)

    record_tuple = tuple(records)
    if sequence_validator is not None:
        issues.extend(sequence_validator(record_tuple))
    return _ParsedFile(
        report=EvidenceFileReport(
            path=path,
            present=True,
            checked_items=checked_items,
            record_count=len(record_tuple),
            issues=tuple(issues),
        ),
        records=record_tuple,
    )


def _adapter_semantic_key(record: Mapping[str, Any]) -> tuple[str, ...]:
    provider = cast(Mapping[str, Any], record["provider"])
    snapshot = cast(Mapping[str, Any], record["snapshot"])
    fixture = cast(Mapping[str, Any], record["fixture"])
    implementation = cast(Mapping[str, Any], record["implementation"])
    return (
        cast(str, provider["id"]),
        _canonical_url_key(cast(str, record["official_source_url"])),
        cast(str, snapshot["name"]),
        cast(str, snapshot["date"]),
        cast(str, fixture["path"]),
        cast(str, fixture["sha256"]),
        cast(str, implementation["path"]),
        cast(str, implementation["sha256"]),
    )


def _external_session_semantic_key(record: Mapping[str, Any]) -> tuple[str, ...]:
    participant = cast(Mapping[str, Any], record["participant"])
    review = cast(Mapping[str, Any], record["review"])
    return (
        cast(str, record["session_date"]),
        cast(str, _normalized_identity(participant["identity"])),
        cast(str, record["commit_sha"]),
        _canonical_url_key(cast(str, review["evidence_url"])),
    )


def _canonical_url_key(value: str) -> str:
    try:
        return canonical_public_url(value, field="semantic_evidence_url")
    except NormalizationError:
        return value.strip()


def _validate_adapter_record(
    repository_root: Path,
    record: Mapping[str, Any],
    location: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    _check_public_url(
        record.get("official_source_url"),
        location=f"{location}:official_source_url",
        issues=issues,
    )
    review = cast(Mapping[str, Any], record["review"])
    _check_human(review.get("reviewer"), location=f"{location}:review.reviewer", issues=issues)
    _check_human(review.get("owner"), location=f"{location}:review.owner", issues=issues)
    _check_pull_request_url(
        review.get("pull_request_url"),
        location=f"{location}:review.pull_request_url",
        issues=issues,
    )

    snapshot = cast(Mapping[str, Any], record["snapshot"])
    if _date_prefix(cast(str, record["verified_at"])) < date.fromisoformat(
        cast(str, snapshot["date"])
    ):
        issues.append(
            ValidationIssue(
                location=f"{location}:verified_at",
                message="verified_at은 공식 snapshot 날짜보다 빠를 수 없습니다.",
            )
        )

    for field, prefix, synthetic_fixture in (
        ("fixture", ("tests", "fixtures"), True),
        ("implementation", ("src", "kodfc", "collectors"), False),
    ):
        artifact = cast(Mapping[str, Any], record[field])
        path = cast(str, artifact["path"])
        path_parts = _safe_relative_parts(path)
        if (
            path_parts is None
            or path_parts[: len(prefix)] != prefix
            or (field == "implementation" and not path.endswith(".py"))
            or (synthetic_fixture and ".synthetic." not in path_parts[-1])
        ):
            expected = "/".join(prefix)
            qualifier = "이며 파일명에 .synthetic.을 포함" if synthetic_fixture else ""
            issues.append(
                ValidationIssue(
                    location=f"{location}:{field}.path",
                    message=(
                        f"{field}.path는 {expected}/ 아래의 안전한 저장소 "
                        f"상대경로{qualifier}여야 합니다."
                    ),
                )
            )
            continue
        _, payload, read_issue = _read_repository_file(
            repository_root,
            path,
            max_bytes=MAX_ARTIFACT_BYTES,
        )
        if read_issue is not None:
            issues.append(
                ValidationIssue(
                    location=f"{location}:{field}.path",
                    message=f"지문 대상 artifact를 안전하게 읽을 수 없습니다: {read_issue.message}",
                )
            )
            continue
        if payload is None:
            issues.append(
                ValidationIssue(
                    location=f"{location}:{field}.path",
                    message="지문 대상 artifact가 존재하지 않습니다.",
                )
            )
            continue
        actual_sha256 = hashlib.sha256(payload).hexdigest()
        if actual_sha256 != artifact["sha256"]:
            issues.append(
                ValidationIssue(
                    location=f"{location}:{field}.sha256",
                    message="기록한 SHA-256이 현재 저장소 artifact와 일치하지 않습니다.",
                )
            )
    return issues


def _validate_external_session(
    repository_root: Path,
    record: Mapping[str, Any],
    location: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    participant = cast(Mapping[str, Any], record["participant"])
    review = cast(Mapping[str, Any], record["review"])
    participant_identity = participant.get("identity")
    _check_human(
        participant_identity,
        location=f"{location}:participant.identity",
        issues=issues,
    )
    _check_human(review.get("reviewer"), location=f"{location}:review.reviewer", issues=issues)
    _check_human(review.get("owner"), location=f"{location}:review.owner", issues=issues)
    normalized_participant = _normalized_identity(participant_identity)
    for field in ("reviewer", "owner"):
        if normalized_participant == _normalized_identity(review.get(field)):
            issues.append(
                ValidationIssue(
                    location=f"{location}:participant.identity",
                    message=f"외부 participant는 maintainer {field}와 다른 사람이어야 합니다.",
                )
            )
    role = cast(str, participant["role"])
    if "maintainer" in set(re.findall(r"[a-z0-9]+", role.casefold())):
        issues.append(
            ValidationIssue(
                location=f"{location}:participant.role",
                message="외부 검증 participant 역할을 maintainer로 기록할 수 없습니다.",
            )
        )
    _check_pull_request_url(
        review.get("evidence_url"),
        location=f"{location}:review.evidence_url",
        issues=issues,
        subject="외부 session 검토",
    )
    if _date_prefix(cast(str, review["reviewed_at"])) < date.fromisoformat(
        cast(str, record["session_date"])
    ):
        issues.append(
            ValidationIssue(
                location=f"{location}:review.reviewed_at",
                message="reviewed_at은 session_date보다 빠를 수 없습니다.",
            )
        )

    _validate_command_results(
        cast(list[object], record["commands"]),
        location=f"{location}:commands",
        allow_not_run=False,
        issues=issues,
    )
    _validate_cleanroom_workflow(repository_root, record, location=location, issues=issues)
    finding_ids: set[str] = set()
    for index, finding_object in enumerate(cast(list[object], record["findings"])):
        finding = cast(Mapping[str, Any], finding_object)
        finding_id = cast(str, finding["id"])
        if finding_id in finding_ids:
            issues.append(
                ValidationIssue(
                    location=f"{location}:findings.{index}.id",
                    message=f"finding id가 중복됩니다: {finding_id}",
                )
            )
        finding_ids.add(finding_id)
        if "evidence_url" in finding:
            _check_public_url(
                finding.get("evidence_url"),
                location=f"{location}:findings.{index}.evidence_url",
                issues=issues,
            )
    return issues


_CLEANROOM_OPERATIONS: Final = (
    "catalog_collect",
    "catalog_validate",
    "profile",
    "catalog_link_card",
    "card_init",
    "card_validate",
    "repository_status",
)
_COMMAND_PREFIXES: Final[dict[str, tuple[str, ...]]] = {
    "catalog_collect": ("kodfc", "catalog", "collect-nia-aihub"),
    "catalog_validate": ("kodfc", "catalog", "validate"),
    "profile": ("kodfc", "profile"),
    "catalog_link_card": ("kodfc", "catalog", "link-card"),
    "card_init": ("kodfc", "card", "init"),
    "card_validate": ("kodfc", "card", "validate"),
    "repository_status": ("kodfc", "repository", "status"),
}
_UNSAFE_COMMAND_TEXT: Final = re.compile(r"[;|&><`$\r\n]")


@dataclass(frozen=True, slots=True)
class _CleanroomCommandGrammar:
    positional_count: int
    required_options: frozenset[str] = frozenset()
    value_options: frozenset[str] = frozenset()
    flag_options: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class _ParsedCleanroomCommand:
    operation: str
    positionals: tuple[str, ...]
    options: Mapping[str, str | bool]


_COMMAND_GRAMMARS: Final[dict[str, _CleanroomCommandGrammar]] = {
    "catalog_collect": _CleanroomCommandGrammar(
        positional_count=1,
        required_options=frozenset({"--collected-at", "--output"}),
        value_options=frozenset({"--collected-at", "--encoding", "--output"}),
    ),
    "catalog_validate": _CleanroomCommandGrammar(positional_count=1),
    "profile": _CleanroomCommandGrammar(
        positional_count=1,
        required_options=frozenset(
            {"--allowed-root", "--dataset-id", "--output-format", "--output"}
        ),
        value_options=frozenset(
            {
                "--allowed-root",
                "--dataset-id",
                "--output-format",
                "--output",
                "--sample-size",
                "--seed",
                "--label-column",
                "--max-label-values",
                "--max-files",
                "--max-total-bytes",
                "--max-file-bytes",
                "--max-records",
                "--max-columns",
                "--max-column-name-length",
            }
        ),
        flag_options=frozenset({"--no-header"}),
    ),
    "catalog_link_card": _CleanroomCommandGrammar(
        positional_count=1,
        required_options=frozenset({"--dataset-id", "--card-path", "--output"}),
        value_options=frozenset({"--dataset-id", "--card-path", "--output"}),
    ),
    "card_init": _CleanroomCommandGrammar(
        positional_count=0,
        required_options=frozenset(
            {
                "--repository-root",
                "--dataset-id",
                "--reviewer",
                "--reviewed-at",
                "--profile-report",
            }
        ),
        value_options=frozenset(
            {
                "--repository-root",
                "--dataset-id",
                "--reviewer",
                "--reviewed-at",
                "--profile-report",
            }
        ),
    ),
    "card_validate": _CleanroomCommandGrammar(positional_count=1),
    "repository_status": _CleanroomCommandGrammar(
        positional_count=0,
        required_options=frozenset({"--repository-root"}),
        value_options=frozenset({"--repository-root"}),
    ),
}


def _validate_cleanroom_workflow(
    repository_root: Path,
    record: Mapping[str, Any],
    *,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    workflow = cast(Mapping[str, Any], record["workflow"])
    tutorial = cast(Mapping[str, Any], workflow["tutorial"])
    input_artifact = cast(Mapping[str, Any], workflow["input"])
    outputs = cast(Mapping[str, Any], workflow["outputs"])

    _validate_committed_workflow_artifact(
        repository_root,
        tutorial,
        expected_path="docs/end-to-end-tutorial.md",
        location=f"{location}:workflow.tutorial",
        issues=issues,
    )
    input_path = input_artifact.get("path")
    input_parts = _safe_relative_parts(input_path) if isinstance(input_path, str) else None
    if (
        input_parts is None
        or input_parts[:2] != ("examples", "end-to-end")
        or ".synthetic." not in input_parts[-1]
    ):
        issues.append(
            ValidationIssue(
                location=f"{location}:workflow.input.path",
                message=(
                    "clean-room 입력은 examples/end-to-end/ 아래의 .synthetic. "
                    "고정 fixture여야 합니다."
                ),
            )
        )
    elif isinstance(input_path, str):
        _validate_committed_workflow_artifact(
            repository_root,
            input_artifact,
            expected_path=input_path,
            location=f"{location}:workflow.input",
            issues=issues,
        )

    output_rules = {
        "catalog": ({".jsonl"}, ("catalog",)),
        "profile_report": ({".json", ".yaml", ".yml"}, ("reports", "profiles")),
        "fitness_card": ({".json", ".yaml", ".yml"}, ("cards",)),
    }
    output_paths: list[str] = []
    for name, (suffixes, output_prefix) in output_rules.items():
        artifact = cast(Mapping[str, Any], outputs[name])
        path_value = artifact.get("path")
        parts = _safe_relative_parts(path_value) if isinstance(path_value, str) else None
        valid = (
            parts is not None and PurePosixPath(cast(str, path_value)).suffix.casefold() in suffixes
        )
        if valid and output_prefix is not None and parts is not None:
            valid = parts[: len(output_prefix)] == output_prefix
        if not valid:
            issues.append(
                ValidationIssue(
                    location=f"{location}:workflow.outputs.{name}.path",
                    message=f"{name} 출력은 허용된 저장소 상대경로와 확장자를 사용해야 합니다.",
                )
            )
        elif isinstance(path_value, str):
            output_paths.append(path_value)
    if len(output_paths) != len(set(output_paths)):
        issues.append(
            ValidationIssue(
                location=f"{location}:workflow.outputs",
                message="clean-room 출력 artifact 경로는 서로 달라야 합니다.",
            )
        )

    dataset_id = cast(str, workflow["dataset_id"])
    expected_profile_prefix = f"reports/profiles/{dataset_id}/"
    expected_card_prefix = "cards/"
    profile_path = cast(Mapping[str, Any], outputs["profile_report"])["path"]
    card_path = cast(Mapping[str, Any], outputs["fitness_card"])["path"]
    if isinstance(profile_path, str) and not profile_path.startswith(expected_profile_prefix):
        issues.append(
            ValidationIssue(
                location=f"{location}:workflow.outputs.profile_report.path",
                message="profile report 경로의 dataset 디렉터리가 workflow.dataset_id와 다릅니다.",
            )
        )
    if isinstance(card_path, str) and (
        not card_path.startswith(expected_card_prefix)
        or PurePosixPath(card_path).stem != dataset_id
    ):
        issues.append(
            ValidationIssue(
                location=f"{location}:workflow.outputs.fitness_card.path",
                message="Fitness Card 파일명이 workflow.dataset_id와 다릅니다.",
            )
        )

    commands = cast(list[Mapping[str, Any]], record["commands"])
    operations = tuple(cast(str, command["operation"]) for command in commands)
    if operations != _CLEANROOM_OPERATIONS:
        issues.append(
            ValidationIssue(
                location=f"{location}:commands",
                message=(
                    "clean-room command는 catalog_collect → catalog_validate → profile → "
                    "catalog_link_card → card_init → card_validate → repository_status "
                    "순서로 각각 한 번 실행해야 합니다."
                ),
            )
        )
    parsed_commands: dict[str, _ParsedCleanroomCommand] = {}
    for index, command in enumerate(commands):
        operation = cast(str, command["operation"])
        raw = cast(str, command["command"])
        if command["status"] != "passed" or command["exit_code"] != 0:
            issues.append(
                ValidationIssue(
                    location=f"{location}:commands.{index}.status",
                    message=(
                        "인정할 clean-room workflow의 모든 command는 종료 코드 0으로 "
                        "통과해야 합니다."
                    ),
                )
            )
        parsed, parse_error = _parse_cleanroom_command(operation, raw)
        if parsed is None:
            issues.append(
                ValidationIssue(
                    location=f"{location}:commands.{index}.command",
                    message=(
                        f"{operation} command가 허용된 kodfc CLI 문법과 일치하지 않습니다: "
                        f"{parse_error or '명령을 해석할 수 없습니다.'}"
                    ),
                )
            )
            continue
        parsed_commands[operation] = parsed

    if operations == _CLEANROOM_OPERATIONS and len(parsed_commands) == len(_CLEANROOM_OPERATIONS):
        _validate_cleanroom_command_chain(
            repository_root,
            record,
            parsed_commands,
            location=location,
            issues=issues,
        )

    output_payloads: dict[str, bytes] = {}
    for name in ("catalog", "profile_report", "fitness_card"):
        artifact = cast(Mapping[str, Any], outputs[name])
        path_value = artifact.get("path")
        if not isinstance(path_value, str) or _safe_relative_parts(path_value) is None:
            continue
        payload = _validate_committed_workflow_artifact(
            repository_root,
            artifact,
            expected_path=path_value,
            location=f"{location}:workflow.outputs.{name}",
            issues=issues,
        )
        if payload is not None:
            output_payloads[name] = payload
    _validate_cleanroom_output_documents(
        record,
        output_payloads,
        location=location,
        issues=issues,
    )


def _validate_committed_workflow_artifact(
    repository_root: Path,
    artifact: Mapping[str, Any],
    *,
    expected_path: str,
    location: str,
    issues: list[ValidationIssue],
) -> bytes | None:
    _, payload, read_issue = _read_repository_file(
        repository_root,
        expected_path,
        max_bytes=MAX_ARTIFACT_BYTES,
    )
    if read_issue is not None or payload is None:
        issues.append(
            ValidationIssue(
                location=f"{location}.path",
                message="clean-room 고정 artifact를 저장소에서 안전하게 확인할 수 없습니다.",
            )
        )
        return None
    if hashlib.sha256(payload).hexdigest() != artifact.get("sha256"):
        issues.append(
            ValidationIssue(
                location=f"{location}.sha256",
                message="기록한 SHA-256이 현재 저장소 artifact와 일치하지 않습니다.",
            )
        )
        return None
    return payload


def _parse_cleanroom_command(
    operation: str,
    command: str,
) -> tuple[_ParsedCleanroomCommand | None, str | None]:
    if _UNSAFE_COMMAND_TEXT.search(command):
        return None, "shell 연산자나 제어 문자를 사용할 수 없습니다."
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None, "따옴표가 닫히지 않았습니다."
    prefix = _COMMAND_PREFIXES.get(operation)
    grammar = _COMMAND_GRAMMARS.get(operation)
    if prefix is None or grammar is None or tuple(tokens[: len(prefix)]) != prefix:
        return None, "operation에 고정된 kodfc 명령 접두사가 아닙니다."

    positionals: list[str] = []
    options: dict[str, str | bool] = {}
    remainder = tokens[len(prefix) :]
    index = 0
    while index < len(remainder):
        token = remainder[index]
        if token in {"--help", "-h", "--"} or ("=" in token and token.startswith("-")):
            return None, "help, 옵션 종결자 또는 --option=value 형식은 허용하지 않습니다."
        if token.startswith("-"):
            if token in options:
                return None, f"옵션 {token}을 중복 지정할 수 없습니다."
            if token in grammar.flag_options:
                options[token] = True
                index += 1
                continue
            if token not in grammar.value_options:
                return None, f"알 수 없거나 금지된 옵션입니다: {token}"
            if index + 1 >= len(remainder):
                return None, f"옵션 {token}의 값이 없습니다."
            value = remainder[index + 1]
            negative_seed = (
                token == "--seed" and re.fullmatch(r"-[0-9]+", value) is not None and int(value) < 0
            )
            if value.startswith("-") and not negative_seed:
                return None, f"옵션 {token}의 값으로 help나 다른 옵션을 사용할 수 없습니다."
            options[token] = value
            index += 2
            continue
        positionals.append(token)
        index += 1

    if len(positionals) != grammar.positional_count:
        return None, f"위치 인수는 정확히 {grammar.positional_count}개여야 합니다."
    missing = sorted(grammar.required_options - options.keys())
    if missing:
        return None, f"필수 옵션이 누락되었습니다: {', '.join(missing)}"
    return (
        _ParsedCleanroomCommand(
            operation=operation,
            positionals=tuple(positionals),
            options=options,
        ),
        None,
    )


def _validate_cleanroom_command_chain(
    repository_root: Path,
    record: Mapping[str, Any],
    commands: Mapping[str, _ParsedCleanroomCommand],
    *,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    workflow = cast(Mapping[str, Any], record["workflow"])
    outputs = cast(Mapping[str, Mapping[str, Any]], workflow["outputs"])
    dataset_id = cast(str, workflow["dataset_id"])
    session_date = cast(str, record["session_date"])
    participant = cast(Mapping[str, Any], record["participant"])
    source_input = cast(str, cast(Mapping[str, Any], workflow["input"])["path"])
    source_parts = _safe_relative_parts(source_input)
    if source_parts is None:
        return

    cleanroom_input = f"input/{source_parts[-1]}"
    profile_input = source_parts[-1]
    catalog_output = cast(str, outputs["catalog"]["path"])
    profile_output = cast(str, outputs["profile_report"]["path"])
    card_output = cast(str, outputs["fitness_card"]["path"])
    collect = commands["catalog_collect"]
    validate = commands["catalog_validate"]
    profile = commands["profile"]
    link = commands["catalog_link_card"]
    card_init = commands["card_init"]
    card_validate = commands["card_validate"]
    repository_status = commands["repository_status"]

    intermediate = _text_option(collect, "--output")
    intermediate_parts = _safe_relative_parts(intermediate)
    if (
        intermediate_parts is None
        or intermediate_parts[:1] != ("catalog",)
        or PurePosixPath(intermediate).suffix.casefold() != ".jsonl"
        or intermediate == catalog_output
    ):
        _command_issue(
            location,
            "catalog_collect",
            issues,
            "collect 출력은 final catalog와 다른 catalog/ 아래 JSONL 상대경로여야 합니다.",
        )

    expected_values: tuple[tuple[str, str, str, str], ...] = (
        ("catalog_collect", "input", collect.positionals[0], cleanroom_input),
        (
            "catalog_collect",
            "--collected-at",
            _text_option(collect, "--collected-at"),
            session_date,
        ),
        ("catalog_validate", "input", validate.positionals[0], intermediate),
        ("profile", "input", profile.positionals[0], profile_input),
        ("profile", "--allowed-root", _text_option(profile, "--allowed-root"), "input"),
        ("profile", "--dataset-id", _text_option(profile, "--dataset-id"), dataset_id),
        ("profile", "--output", _text_option(profile, "--output"), profile_output),
        ("catalog_link_card", "input", link.positionals[0], intermediate),
        ("catalog_link_card", "--dataset-id", _text_option(link, "--dataset-id"), dataset_id),
        ("catalog_link_card", "--card-path", _text_option(link, "--card-path"), card_output),
        ("catalog_link_card", "--output", _text_option(link, "--output"), catalog_output),
        ("card_init", "--repository-root", _text_option(card_init, "--repository-root"), "."),
        ("card_init", "--dataset-id", _text_option(card_init, "--dataset-id"), dataset_id),
        (
            "card_init",
            "--reviewer",
            _text_option(card_init, "--reviewer"),
            cast(str, participant["identity"]),
        ),
        ("card_init", "--reviewed-at", _text_option(card_init, "--reviewed-at"), session_date),
        (
            "card_init",
            "--profile-report",
            _text_option(card_init, "--profile-report"),
            profile_output,
        ),
        ("card_validate", "input", card_validate.positionals[0], card_output),
        (
            "repository_status",
            "--repository-root",
            _text_option(repository_status, "--repository-root"),
            ".",
        ),
    )
    for operation, field, actual, expected in expected_values:
        if actual != expected:
            _command_issue(
                location,
                operation,
                issues,
                f"{field} 값이 workflow와 연결된 예상 값과 다릅니다.",
            )

    output_format = _text_option(profile, "--output-format")
    expected_formats = {
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
    }
    if output_format != expected_formats.get(PurePosixPath(profile_output).suffix.casefold()):
        _command_issue(
            location,
            "profile",
            issues,
            "--output-format이 profile report 확장자와 일치하지 않습니다.",
        )

    encoding = collect.options.get("--encoding")
    if encoding is not None and encoding not in {"utf-8-sig", "cp949"}:
        _command_issue(
            location,
            "catalog_collect",
            issues,
            "--encoding은 utf-8-sig 또는 cp949여야 합니다.",
        )
    positive_options = (
        "--sample-size",
        "--max-label-values",
        "--max-files",
        "--max-total-bytes",
        "--max-file-bytes",
        "--max-records",
        "--max-columns",
        "--max-column-name-length",
    )
    for option in positive_options:
        value = profile.options.get(option)
        if value is not None and (
            not isinstance(value, str) or not value.isdecimal() or int(value) <= 0
        ):
            _command_issue(
                location,
                "profile",
                issues,
                f"{option}은 양의 정수여야 합니다.",
            )
    seed = profile.options.get("--seed")
    if seed is not None:
        try:
            int(cast(str, seed))
        except ValueError:
            _command_issue(location, "profile", issues, "--seed는 정수여야 합니다.")

    if intermediate_parts is not None:
        _, payload, read_issue = _read_repository_file(
            repository_root,
            intermediate,
            max_bytes=MAX_ARTIFACT_BYTES,
        )
        if read_issue is not None or payload is None:
            _command_issue(
                location,
                "catalog_collect",
                issues,
                "collect 출력 artifact를 안전한 일반 단일-link 파일로 확인할 수 없습니다.",
            )
        else:
            try:
                content = payload.decode("utf-8")
            except UnicodeDecodeError:
                content = ""
            entries, validation_report = parse_and_validate_catalog_content(content)
            if (
                not content
                or not validation_report.is_valid
                or sum(entry.get("dataset_id") == dataset_id for entry in entries) != 1
            ):
                _command_issue(
                    location,
                    "catalog_collect",
                    issues,
                    "collect 출력이 workflow.dataset_id를 한 번 포함한 유효한 catalog가 아닙니다.",
                )


def _text_option(command: _ParsedCleanroomCommand, name: str) -> str:
    value = command.options[name]
    return value if isinstance(value, str) else ""


def _command_issue(
    location: str,
    operation: str,
    issues: list[ValidationIssue],
    message: str,
) -> None:
    index = _CLEANROOM_OPERATIONS.index(operation)
    issues.append(
        ValidationIssue(
            location=f"{location}:commands.{index}.command",
            message=message,
        )
    )


def _validate_cleanroom_output_documents(
    record: Mapping[str, Any],
    payloads: Mapping[str, bytes],
    *,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    workflow = cast(Mapping[str, Any], record["workflow"])
    outputs = cast(Mapping[str, Mapping[str, Any]], workflow["outputs"])
    dataset_id = cast(str, workflow["dataset_id"])
    participant = cast(Mapping[str, Any], record["participant"])
    session_date = cast(str, record["session_date"])

    catalog_payload = payloads.get("catalog")
    if catalog_payload is not None:
        try:
            catalog_content = catalog_payload.decode("utf-8")
        except UnicodeDecodeError:
            catalog_content = ""
        entries, report = parse_and_validate_catalog_content(catalog_content)
        matching = [entry for entry in entries if entry.get("dataset_id") == dataset_id]
        if not catalog_content or not report.is_valid or len(matching) != 1:
            issues.append(
                ValidationIssue(
                    location=f"{location}:workflow.outputs.catalog",
                    message=(
                        "출력 catalog가 유효하지 않거나 workflow.dataset_id를 "
                        "정확히 한 번 포함하지 않습니다."
                    ),
                )
            )
        elif matching[0].get("card_path") != outputs["fitness_card"].get("path"):
            issues.append(
                ValidationIssue(
                    location=f"{location}:workflow.outputs.catalog",
                    message="출력 catalog의 card_path가 workflow Fitness Card 경로와 다릅니다.",
                )
            )

    profile_payload = payloads.get("profile_report")
    profile_document: Mapping[str, Any] | None = None
    if profile_payload is not None:
        try:
            profile_content = profile_payload.decode("utf-8")
        except UnicodeDecodeError:
            profile_content = ""
        profile_path = cast(str, outputs["profile_report"]["path"])
        document, report = parse_and_validate_profile_content(
            profile_content,
            suffix=PurePosixPath(profile_path).suffix,
            error_location=f"{location}:workflow.outputs.profile_report",
        )
        if not profile_content or not report.is_valid or not isinstance(document, Mapping):
            issues.append(
                ValidationIssue(
                    location=f"{location}:workflow.outputs.profile_report",
                    message="출력 profile report가 스키마·의미 검증을 통과하지 못했습니다.",
                )
            )
        else:
            profile_document = cast(Mapping[str, Any], document)
            source_path = cast(str, cast(Mapping[str, Any], workflow["input"])["path"])
            if (
                profile_document.get("dataset_id") != dataset_id
                or profile_document.get("input_path") != PurePosixPath(source_path).name
                or not isinstance(profile_document.get("execution_environment"), Mapping)
                or profile_document.get("column_name_mode") != "sha256"
                or profile_document.get("label_value_mode") != "sha256"
            ):
                issues.append(
                    ValidationIssue(
                        location=f"{location}:workflow.outputs.profile_report",
                        message=(
                            "profile report의 dataset/input/실행 환경/비공개 모드가 "
                            "clean-room workflow와 일치하지 않습니다."
                        ),
                    )
                )

    card_payload = payloads.get("fitness_card")
    if card_payload is not None:
        try:
            card_content = card_payload.decode("utf-8")
        except UnicodeDecodeError:
            card_content = ""
        card_path = cast(str, outputs["fitness_card"]["path"])
        document, report = parse_and_validate_card_content(
            card_content,
            suffix=PurePosixPath(card_path).suffix,
            error_location=f"{location}:workflow.outputs.fitness_card",
        )
        if not card_content or not report.is_valid or not isinstance(document, Mapping):
            issues.append(
                ValidationIssue(
                    location=f"{location}:workflow.outputs.fitness_card",
                    message="출력 Fitness Card가 스키마·의미 검증을 통과하지 못했습니다.",
                )
            )
            return
        card = cast(Mapping[str, Any], document)
        review = card.get("review")
        review_mapping = cast(Mapping[str, Any], review) if isinstance(review, Mapping) else {}
        evidence_value = review_mapping.get("evidence")
        evidence = evidence_value if isinstance(evidence_value, list) else []
        profile_evidence = [
            item
            for item in evidence
            if isinstance(item, Mapping) and item.get("type") == "local_profile"
        ]
        expected_profile_path = outputs["profile_report"].get("path")
        expected_profile_sha = outputs["profile_report"].get("sha256")
        reviewers = review_mapping.get("reviewers")
        if (
            card.get("dataset_id") != dataset_id
            or card.get("card_id") != dataset_id
            or review_mapping.get("status") != "draft"
            or review_mapping.get("level") != "local_profile"
            or review_mapping.get("reviewed_at") != session_date
            or not isinstance(reviewers, list)
            or participant.get("identity") not in reviewers
            or len(profile_evidence) != 1
            or profile_evidence[0].get("uri") != expected_profile_path
            or profile_evidence[0].get("sha256") != expected_profile_sha
        ):
            issues.append(
                ValidationIssue(
                    location=f"{location}:workflow.outputs.fitness_card",
                    message=(
                        "Fitness Card의 ID, draft 검토 정보 또는 profile 경로·SHA-256이 "
                        "clean-room workflow와 일치하지 않습니다."
                    ),
                )
            )


def _validate_monthly_gate(
    record: Mapping[str, Any],
    location: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    owners = cast(Mapping[str, Any], record["owners"])
    for role, identity in owners.items():
        _check_human(identity, location=f"{location}:owners.{role}", issues=issues)

    _validate_command_results(
        cast(list[object], record["commands"]),
        location=f"{location}:commands",
        allow_not_run=True,
        issues=issues,
    )
    month = cast(str, record["month"])
    if month not in REQUIRED_GATE_CHECK_IDS:
        issues.append(
            ValidationIssue(
                location=f"{location}:month",
                message="v0.1 지원기간의 2026-07부터 2026-11 gate만 기록할 수 있습니다.",
            )
        )
    seen_check_ids: set[str] = set()
    for index, command_object in enumerate(cast(list[object], record["commands"])):
        command = cast(Mapping[str, Any], command_object)
        check_id = cast(str, command["check_id"])
        if check_id in seen_check_ids:
            issues.append(
                ValidationIssue(
                    location=f"{location}:commands.{index}.check_id",
                    message="같은 gate check_id를 중복 기록할 수 없습니다.",
                )
            )
        seen_check_ids.add(check_id)
        expected_command = CANONICAL_GATE_COMMANDS.get(check_id)
        if expected_command is None or command["command"] != expected_command:
            issues.append(
                ValidationIssue(
                    location=f"{location}:commands.{index}.command",
                    message="gate check_id에 고정된 canonical command와 일치해야 합니다.",
                )
            )
        if "evidence_url" in command:
            _check_public_url(
                command.get("evidence_url"),
                location=f"{location}:commands.{index}.evidence_url",
                issues=issues,
            )
            if not is_ci_run_reference(command.get("evidence_url")):
                issues.append(
                    ValidationIssue(
                        location=f"{location}:commands.{index}.evidence_url",
                        message="command evidence는 식별 가능한 HTTPS CI run URL이어야 합니다.",
                    )
                )
    evidence_urls = cast(Mapping[str, Any], record["evidence_urls"])
    missing_evidence_kinds: set[str] = set()
    for kind, value in evidence_urls.items():
        if value is not None:
            _check_public_url(
                value,
                location=f"{location}:evidence_urls.{kind}",
                issues=issues,
            )
        else:
            missing_evidence_kinds.add(kind)
    if evidence_urls.get("ci") is not None and not is_ci_run_reference(evidence_urls["ci"]):
        issues.append(
            ValidationIssue(
                location=f"{location}:evidence_urls.ci",
                message="CI evidence는 식별 가능한 HTTPS run URL이어야 합니다.",
            )
        )
    if evidence_urls.get("review") is not None and not is_pull_request_reference(
        evidence_urls["review"]
    ):
        issues.append(
            ValidationIssue(
                location=f"{location}:evidence_urls.review",
                message="review evidence는 식별 가능한 HTTPS pull/merge request URL이어야 합니다.",
            )
        )
    commands = cast(list[Mapping[str, Any]], record["commands"])
    has_incomplete_command = any(command["status"] != "passed" for command in commands)
    omissions = cast(list[Mapping[str, Any]], record["omissions"])
    follow_ups = cast(list[Mapping[str, Any]], record["follow_ups"])
    if (missing_evidence_kinds or has_incomplete_command) and (not omissions or not follow_ups):
        issues.append(
            ValidationIssue(
                location=f"{location}:omissions",
                message=(
                    "누락된 evidence URL 또는 미통과 command에는 omission과 follow-up을 "
                    "모두 기록해야 합니다."
                ),
            )
        )
    accepted_ids_object = record.get("accepted_ids")
    if isinstance(accepted_ids_object, Mapping):
        counts = cast(Mapping[str, int], record["accepted_counts"])
        accepted_ids = cast(Mapping[str, list[str]], accepted_ids_object)
        for field, ids in accepted_ids.items():
            if counts.get(field, 0) != len(ids):
                issues.append(
                    ValidationIssue(
                        location=f"{location}:accepted_ids.{field}",
                        message=(
                            f"accepted_ids {len(ids)}건과 accepted_counts "
                            f"{counts.get(field, 0)}건이 일치해야 합니다."
                        ),
                    )
                )
    return issues


def _validate_gate_sequence(records: tuple[dict[str, Any], ...]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    ordered = sorted(records, key=lambda record: cast(str, record["month"]))
    for previous, current in pairwise(ordered):
        previous_counts = cast(Mapping[str, int], previous["accepted_counts"])
        current_counts = cast(Mapping[str, int], current["accepted_counts"])
        for field in _COUNT_FIELDS:
            previous_count = previous_counts.get(field, 0)
            current_count = current_counts.get(field, 0)
            if current_count < previous_count:
                issues.append(
                    ValidationIssue(
                        location=f"{MONTHLY_GATE_PATH}:{current['month']}.accepted_counts.{field}",
                        message=(
                            f"누적 인정 수량은 이전 manifest {previous['month']}의 "
                            f"{previous_count}보다 감소할 수 없습니다."
                        ),
                    )
                )
    return issues


def _validate_cross_file_counts(
    latest_gate: Mapping[str, Any] | None,
    *,
    adapter_count: int,
    session_count: int,
    adapter_ids: tuple[str, ...],
    session_ids: tuple[str, ...],
    source_files_valid: bool,
) -> list[ValidationIssue]:
    if latest_gate is None or not source_files_valid:
        return []
    counts = cast(Mapping[str, int], latest_gate["accepted_counts"])
    issues: list[ValidationIssue] = []
    for field, available in (
        ("official_provider_adapters", adapter_count),
        ("external_user_sessions", session_count),
    ):
        claimed = counts[field]
        if claimed > available:
            issues.append(
                ValidationIssue(
                    location=f"{MONTHLY_GATE_PATH}:{latest_gate['month']}.accepted_counts.{field}",
                    message=(
                        f"최신 gate 수량 {claimed}건을 현재 검증된 고정 증거 {available}건으로 "
                        "확인할 수 없습니다."
                    ),
                )
            )
    declared_ids_object = latest_gate.get("accepted_ids")
    if isinstance(declared_ids_object, Mapping):
        declared_ids = cast(Mapping[str, list[str]], declared_ids_object)
        for field, available_ids in (
            ("official_provider_adapters", set(adapter_ids)),
            ("external_user_sessions", set(session_ids)),
        ):
            unknown_ids = sorted(set(declared_ids[field]) - available_ids)
            if unknown_ids:
                preview = ", ".join(unknown_ids[:5])
                if len(unknown_ids) > 5:
                    preview = f"{preview}, 그 외 {len(unknown_ids) - 5}건"
                issues.append(
                    ValidationIssue(
                        location=f"{MONTHLY_GATE_PATH}:{latest_gate['month']}.accepted_ids.{field}",
                        message=(
                            "최신 gate의 인정 ID를 현재 검증된 고정 증거에서 확인할 수 "
                            f"없습니다: {preview}"
                        ),
                    )
                )
    return issues


def _validate_command_results(
    commands: list[object],
    *,
    location: str,
    allow_not_run: bool,
    issues: list[ValidationIssue],
) -> None:
    for index, command_object in enumerate(commands):
        command = cast(Mapping[str, Any], command_object)
        status_value = command["status"]
        exit_code = command["exit_code"]
        valid = (
            (status_value == "passed" and exit_code == 0)
            or (status_value == "failed" and isinstance(exit_code, int) and exit_code != 0)
            or (allow_not_run and status_value == "not_run" and exit_code is None)
        )
        if not valid:
            issues.append(
                ValidationIssue(
                    location=f"{location}.{index}.exit_code",
                    message=(
                        "passed는 exit_code 0, failed는 0이 아닌 정수, "
                        "not_run은 null과 함께 기록해야 합니다."
                    ),
                )
            )


def _check_human(
    value: object,
    *,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or _looks_automated_identity(value)
    ):
        issues.append(
            ValidationIssue(
                location=location,
                message="빈 값이나 자동화 식별자는 사람 검토·승인 주체로 사용할 수 없습니다.",
            )
        )


def _looks_automated_identity(value: str) -> bool:
    tokens = set(re.findall(r"[a-z0-9]+", value.casefold()))
    return looks_automated_reviewer(value) or bool(tokens & _AUTOMATION_IDENTITY_TOKENS)


def _normalized_identity(value: object) -> str | None:
    return value.strip().casefold() if isinstance(value, str) and value.strip() else None


def _check_public_url(
    value: object,
    *,
    location: str,
    issues: list[ValidationIssue],
) -> None:
    if not isinstance(value, str):
        return
    try:
        validate_public_url(value, field=location)
    except NormalizationError as error:
        issues.append(ValidationIssue(location=location, message=str(error)))


def _check_pull_request_url(
    value: object,
    *,
    location: str,
    issues: list[ValidationIssue],
    subject: str = "adapter 승인",
) -> None:
    issue_count = len(issues)
    _check_public_url(value, location=location, issues=issues)
    if len(issues) != issue_count or not isinstance(value, str):
        return
    parts = tuple(part for part in urlsplit(value).path.split("/") if part)
    if not any(marker in parts for marker in ("pull", "pull-requests", "merge_requests")):
        issues.append(
            ValidationIssue(
                location=location,
                message=f"{subject} 근거는 pull request 또는 merge request URL이어야 합니다.",
            )
        )


def _date_prefix(value: str) -> date:
    return date.fromisoformat(value[:10])


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError("중복 JSON 키가 있습니다.")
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
    """고정 상대경로를 no-follow descriptor와 재개방 확인으로 읽는다."""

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
            raise OSError("고정 증거 경로는 hardlink가 아닌 단일-link 파일이어야 합니다.")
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
                message=(f"고정 경로를 안전하게 읽을 수 없습니다: {_safe_os_error_message(error)}"),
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
    """절대경로를 포함할 수 있는 filename은 버리고 안전한 오류 설명만 반환한다."""

    if error.filename is not None or error.filename2 is not None:
        return error.strerror or "운영체제 경로 검사가 실패했습니다."
    return str(error)


def _identity(status_result: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        status_result.st_dev,
        status_result.st_ino,
        status_result.st_mode,
        status_result.st_size,
        status_result.st_mtime_ns,
        status_result.st_ctime_ns,
        status_result.st_nlink,
    )
