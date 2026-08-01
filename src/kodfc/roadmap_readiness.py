"""로드맵 월별 gate와 최종 목표를 실제 저장소 증거에 교차 검증한다."""

from __future__ import annotations

import hashlib
import importlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from kodfc.evidence_references import reference_matches_repository
from kodfc.git_evidence import LocalGitEvidence
from kodfc.program_evidence import (
    ADAPTER_APPROVAL_PATH,
    EXTERNAL_SESSION_PATH,
    MONTHLY_GATE_PATH,
    REQUIRED_GATE_CHECK_IDS,
    GateEvidenceSnapshot,
    ProgramEvidenceReport,
    validate_program_evidence,
)
from kodfc.release_evidence import RELEASE_PUBLICATION_PATH
from kodfc.remote_ci import (
    REMOTE_CI_MATRIX_PATH,
    RemoteCiMatrixReport,
    validate_remote_ci_matrix,
)
from kodfc.repository import DatasetCatalogService, RepositoryAuditReport, RepositoryConfig

ROADMAP_MONTHS: Final = (
    "2026-07",
    "2026-08",
    "2026-09",
    "2026-10",
    "2026-11",
)
CORE_MANIFEST_FIELDS: Final = (
    "catalogs",
    "fitness_cards",
    "local_profiles",
    "pytorch_examples",
    "official_provider_adapters",
    "external_user_sessions",
    "large_profiles",
)
POST_TARGET_ATTESTATION_PATHS: Final = frozenset(
    {
        ADAPTER_APPROVAL_PATH,
        EXTERNAL_SESSION_PATH,
        MONTHLY_GATE_PATH,
        RELEASE_PUBLICATION_PATH,
        REMOTE_CI_MATRIX_PATH,
        "evidence/program/analysis-candidates.jsonl",
        "evidence/program/final-audits.jsonl",
    }
)

# 월별 수량은 누적 최소값이다. remote matrix는 모든 gate의 공통 선행 조건이고,
# release record는 11월에만 추가로 요구한다.
MONTHLY_MINIMUMS: Final[dict[str, dict[str, int]]] = {
    "2026-07": {},
    "2026-08": {
        "catalogs": 30,
        "fitness_cards": 5,
        "official_provider_adapters": 1,
    },
    "2026-09": {
        "catalogs": 75,
        "fitness_cards": 10,
        "local_profiles": 2,
        "pytorch_examples": 1,
        "official_provider_adapters": 1,
    },
    "2026-10": {
        "catalogs": 90,
        "fitness_cards": 12,
        "local_profiles": 3,
        "pytorch_examples": 2,
        "official_provider_adapters": 1,
        "external_user_sessions": 1,
        "large_profiles": 1,
    },
    "2026-11": {
        "catalogs": 100,
        "fitness_cards": 12,
        "local_profiles": 3,
        "pytorch_examples": 2,
        "official_provider_adapters": 1,
        "external_user_sessions": 2,
        "large_profiles": 1,
    },
}

FINAL_TARGETS: Final[dict[str, int]] = {
    "catalogs": 100,
    "published_cards": 12,
    "final_profile_intersections": 3,
    "cpu_execution_intersections": 2,
    "adapter_approvals": 1,
    "external_user_sessions": 2,
    "large_profile_executions": 1,
    "remote_ci_matrices": 1,
    "release_records": 1,
}


@dataclass(frozen=True, slots=True)
class RoadmapTargetReport:
    """하나의 로드맵 목표 수량과 검증된 ID 집합."""

    target_count: int
    accepted_ids: tuple[str, ...]
    source: str

    @property
    def accepted_count(self) -> int:
        return len(self.accepted_ids)

    @property
    def ready(self) -> bool:
        return self.accepted_count >= self.target_count

    def as_dict(self) -> dict[str, object]:
        return {
            "target_count": self.target_count,
            "accepted_count": self.accepted_count,
            "remaining_count": max(0, self.target_count - self.accepted_count),
            "accepted_ids": list(self.accepted_ids),
            "source": self.source,
            "ready": self.ready,
        }


@dataclass(frozen=True, slots=True)
class MonthlyGateReadiness:
    """한 월 gate의 선행 조건과 현재 증거 교차 검증 결과."""

    month: str
    minimums: Mapping[str, int]
    checks: Mapping[str, bool]
    reasons: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def as_dict(self) -> dict[str, object]:
        return {
            "month": self.month,
            "minimums": dict(sorted(self.minimums.items())),
            "checks": dict(sorted(self.checks.items())),
            "ready": self.ready,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class _ReleaseEvidenceSummary:
    validator_available: bool
    is_valid: bool
    accepted_count: int
    accepted_commits: tuple[str, ...]
    report: Mapping[str, object] | None

    def as_dict(self) -> dict[str, object]:
        return {
            "validator_available": self.validator_available,
            "is_valid": self.is_valid,
            "accepted_count": self.accepted_count,
            "accepted_commits": list(self.accepted_commits),
            "report": dict(self.report) if self.report is not None else None,
        }


@dataclass(frozen=True, slots=True)
class RoadmapReadinessReport:
    """현재 저장소와 고정 외부 증거를 합친 v0.1 readiness 보고서."""

    repository_audit_valid: bool
    repository_audit_sha256: str
    program_evidence: ProgramEvidenceReport
    remote_ci: RemoteCiMatrixReport
    release_evidence: _ReleaseEvidenceSummary
    final_targets: Mapping[str, RoadmapTargetReport]
    gates: tuple[MonthlyGateReadiness, ...]

    @property
    def is_valid(self) -> bool:
        """입력 validator에 무효 증거가 없는지 반환한다."""

        return (
            self.repository_audit_valid
            and self.program_evidence.is_valid
            and self.remote_ci.is_valid
            and self.release_evidence.is_valid
        )

    @property
    def is_ready(self) -> bool:
        """11월 최종 gate와 아홉 최종 목표가 모두 준비됐는지 반환한다."""

        november = next((gate for gate in self.gates if gate.month == "2026-11"), None)
        return (
            self.is_valid
            and november is not None
            and november.ready
            and all(target.ready for target in self.final_targets.values())
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": "0.1.0",
            "policy": {
                "name": "v0.1-roadmap-readiness",
                "self_declared_counts_are_not_authoritative": True,
                "latest_manifest_requires_exact_accepted_id_match": True,
                "historical_manifest_ids_must_remain_supported": True,
                "remote_ci_requires_exact_four_cell_matrix": True,
                "monthly_gate_requires_canonical_checks": True,
                "latest_target_requires_clean_attestation_descendant": True,
                "missing_evidence_counts_as_zero": True,
            },
            "repository": {
                "audit_valid": self.repository_audit_valid,
                "audit_sha256": self.repository_audit_sha256,
            },
            "program_evidence": self.program_evidence.as_dict(),
            "remote_ci": self.remote_ci.as_dict(),
            "release_evidence": self.release_evidence.as_dict(),
            "final_targets": {
                name: report.as_dict() for name, report in sorted(self.final_targets.items())
            },
            "monthly_gates": [gate.as_dict() for gate in self.gates],
            "is_valid": self.is_valid,
            "is_ready": self.is_ready,
        }


def evaluate_roadmap_readiness(repository_root: Path) -> RoadmapReadinessReport:
    """고정 경로 증거와 실제 repository audit를 한 번의 읽기 전용 판정으로 합친다."""

    service = DatasetCatalogService(RepositoryConfig(repository_root=repository_root))
    audit = service.audit_repository()
    audit_payload = audit.as_dict()
    audit_sha256 = _canonical_sha256(audit_payload)
    program = validate_program_evidence(repository_root)
    remote_ci = validate_remote_ci_matrix(repository_root)
    release = _load_release_evidence(repository_root)
    actual_ids, final_targets = _actual_evidence_sets(
        service,
        audit,
        program,
        remote_ci,
        release,
    )
    gates = _assess_gate_chain(
        program=program,
        remote_ci=remote_ci,
        release=release,
        repository_audit_valid=audit.is_valid,
        repository_audit_sha256=audit_sha256,
        actual_ids=actual_ids,
        latest_source_state_matches=_latest_source_state_matches(
            repository_root,
            program.latest_gate_commit_sha,
        ),
    )
    return RoadmapReadinessReport(
        repository_audit_valid=audit.is_valid,
        repository_audit_sha256=audit_sha256,
        program_evidence=program,
        remote_ci=remote_ci,
        release_evidence=release,
        final_targets=final_targets,
        gates=gates,
    )


def _actual_evidence_sets(
    service: DatasetCatalogService,
    audit: RepositoryAuditReport,
    program: ProgramEvidenceReport,
    remote_ci: RemoteCiMatrixReport,
    release: _ReleaseEvidenceSummary,
) -> tuple[dict[str, tuple[str, ...]], dict[str, RoadmapTargetReport]]:
    audit_payload = audit.as_dict()
    acceptance = cast(Mapping[str, Any], audit_payload["acceptance"])
    catalog_ids = _accepted_ids(acceptance.get("catalog"))
    fitness_ids = _accepted_ids(acceptance.get("fitness_cards"))
    published_ids = tuple(
        dataset_id for dataset_id in fitness_ids if _card_is_published(service, dataset_id)
    )
    raw_profile_execution_ids = _accepted_ids(acceptance.get("profile_execution"))
    profile_source_commits = _string_mapping(acceptance.get("profile_execution_source_commits"))
    profile_repository_urls = _string_mapping(acceptance.get("profile_execution_repository_urls"))
    profile_execution_ids = _attested_profile_ids(
        raw_profile_execution_ids,
        source_commits=profile_source_commits,
        repository_urls=profile_repository_urls,
        latest_manifest_commit=program.latest_gate_commit_sha,
        remote_ci=remote_ci,
    )
    intermediate_profile_ids = tuple(sorted(set(fitness_ids) & set(profile_execution_ids)))
    final_intersections = cast(Mapping[str, Any], audit_payload.get("final_goal_intersections", {}))
    raw_final_profile_ids = _accepted_ids(final_intersections.get("profile_cards"))
    final_profile_ids = _attested_profile_ids(
        raw_final_profile_ids,
        source_commits=profile_source_commits,
        repository_urls=profile_repository_urls,
        latest_manifest_commit=program.latest_gate_commit_sha,
        remote_ci=remote_ci,
    )
    raw_pytorch_ids = _accepted_ids(final_intersections.get("pytorch_cpu_examples"))
    pytorch_source_commits = _string_mapping(acceptance.get("pytorch_execution_source_commits"))
    pytorch_repository_urls = _string_mapping(acceptance.get("pytorch_execution_repository_urls"))
    pytorch_ids = _attested_pytorch_ids(
        raw_pytorch_ids,
        source_commits=pytorch_source_commits,
        repository_urls=pytorch_repository_urls,
        latest_manifest_commit=program.latest_gate_commit_sha,
        remote_ci=remote_ci,
    )
    final_pytorch_ids = _final_pytorch_target_ids(
        pytorch_ids,
        latest_manifest_month=program.latest_gate_month,
    )
    raw_large_profile_ids = _accepted_ids(final_intersections.get("large_profile_executions"))
    large_profile_ids = _attested_profile_ids(
        raw_large_profile_ids,
        source_commits=_string_mapping(acceptance.get("large_profile_execution_source_commits")),
        repository_urls=_string_mapping(acceptance.get("large_profile_execution_repository_urls")),
        latest_manifest_commit=program.latest_gate_commit_sha,
        remote_ci=remote_ci,
    )
    adapter_ids = program.accepted_adapter_ids
    session_ids = program.accepted_session_ids
    remote_ids = (
        (remote_ci.accepted_commit_sha,)
        if remote_ci.accepted_count == 1 and remote_ci.accepted_commit_sha is not None
        else ()
    )
    release_ids = release.accepted_commits if release.is_valid else ()
    actual_ids = {
        "catalogs": catalog_ids,
        "fitness_cards": fitness_ids,
        "published_cards": published_ids,
        "local_profiles": intermediate_profile_ids,
        "final_profile_intersections": final_profile_ids,
        "pytorch_examples": pytorch_ids,
        "official_provider_adapters": adapter_ids,
        "external_user_sessions": session_ids,
        "large_profiles": large_profile_ids,
        "remote_ci_matrices": remote_ids,
        "release_records": release_ids,
    }
    target_inputs = {
        "catalogs": (catalog_ids, "repository audit catalog acceptance"),
        "published_cards": (published_ids, "repository audit accepted ∩ published cards"),
        "final_profile_intersections": (
            final_profile_ids,
            (
                "repository audit final profile evidence intersection ∩ source commit ∩ "
                "latest manifest ∩ remote CI repository"
            ),
        ),
        "cpu_execution_intersections": (
            final_pytorch_ids,
            (
                "repository audit final CPU execution intersection ∩ source commit ∩ "
                "latest manifest ∩ remote CI repository"
            ),
        ),
        "adapter_approvals": (adapter_ids, "validated adapter approval ledger"),
        "external_user_sessions": (session_ids, "validated external session ledger"),
        "large_profile_executions": (
            large_profile_ids,
            (
                "repository audit large profile execution intersection ∩ source commit ∩ "
                "latest manifest ∩ remote CI repository"
            ),
        ),
        "remote_ci_matrices": (remote_ids, "validated fixed remote CI matrix"),
        "release_records": (release_ids, "validated release publication ledger"),
    }
    final_targets = {
        name: RoadmapTargetReport(
            target_count=FINAL_TARGETS[name],
            accepted_ids=tuple(sorted(ids)),
            source=source,
        )
        for name, (ids, source) in target_inputs.items()
    }
    return actual_ids, final_targets


def _assess_gate_chain(
    *,
    program: ProgramEvidenceReport,
    remote_ci: RemoteCiMatrixReport,
    release: _ReleaseEvidenceSummary,
    repository_audit_valid: bool,
    repository_audit_sha256: str,
    actual_ids: Mapping[str, tuple[str, ...]],
    latest_source_state_matches: bool = True,
) -> tuple[MonthlyGateReadiness, ...]:
    snapshots = {snapshot.month: snapshot for snapshot in program.gate_snapshots}
    latest = (
        snapshots.get(program.latest_gate_month) if program.latest_gate_month is not None else None
    )
    latest_exact = _latest_manifest_matches_actual(latest, actual_ids)
    latest_audit_matches = (
        latest is not None
        and latest.repository_audit_sha256 is not None
        and latest.repository_audit_sha256 == repository_audit_sha256
    )
    same_commit = (
        latest is not None
        and remote_ci.accepted_count == 1
        and remote_ci.accepted_commit_sha == latest.commit_sha
    )
    results: list[MonthlyGateReadiness] = []
    prerequisites_ready = True
    for month in ROADMAP_MONTHS:
        snapshot = snapshots.get(month)
        historical_supported = _snapshot_is_supported(snapshot, actual_ids)
        minimums_met = _minimums_met(month, actual_ids, final=(month == "2026-11"))
        manifest_minimums_met = _manifest_minimums_met(snapshot, month)
        release_current = month != "2026-11" or (
            latest is not None
            and release.accepted_count >= 1
            and latest.commit_sha in release.accepted_commits
        )
        required_checks_passed = snapshot is not None and REQUIRED_GATE_CHECK_IDS[month].issubset(
            snapshot.passed_check_ids
        )
        all_commands_passed = snapshot is not None and snapshot.all_commands_passed
        mcp_owner_present = snapshot is not None and "mcp" in snapshot.owner_roles
        ci_evidence_matches = (
            snapshot is not None
            and remote_ci.accepted_repository_url is not None
            and reference_matches_repository(
                snapshot.ci_url,
                remote_ci.accepted_repository_url,
                kind="ci_run",
            )
        )
        review_evidence_matches = (
            snapshot is not None
            and remote_ci.accepted_repository_url is not None
            and reference_matches_repository(
                snapshot.review_url,
                remote_ci.accepted_repository_url,
                kind="pull_request",
            )
        )
        release_evidence_matches = month != "2026-11" or (
            snapshot is not None
            and remote_ci.accepted_repository_url is not None
            and reference_matches_repository(
                snapshot.release_url,
                remote_ci.accepted_repository_url,
                kind="release",
            )
        )
        checks = {
            "program_evidence_valid": program.is_valid,
            "repository_audit_valid": repository_audit_valid,
            "manifest_present": snapshot is not None,
            "manifest_ids_supported": historical_supported,
            "manifest_minimums_met": manifest_minimums_met,
            "current_minimums_met": minimums_met,
            "latest_manifest_exact": latest_exact,
            "latest_repository_audit_digest_matches": latest_audit_matches,
            "remote_matrix_same_commit": same_commit,
            "release_record_same_commit": release_current,
            "required_gate_checks_passed": required_checks_passed,
            "all_manifest_commands_passed": all_commands_passed,
            "mcp_owner_present": mcp_owner_present,
            "ci_evidence_same_repository": ci_evidence_matches,
            "review_evidence_same_repository": review_evidence_matches,
            "release_evidence_same_repository": release_evidence_matches,
            "latest_source_state_matches": latest_source_state_matches,
            "prerequisite_gates_ready": prerequisites_ready,
        }
        reasons = tuple(
            message for key, message in _GATE_FAILURE_MESSAGES.items() if not checks[key]
        )
        report = MonthlyGateReadiness(
            month=month,
            minimums=MONTHLY_MINIMUMS[month],
            checks=checks,
            reasons=reasons,
        )
        results.append(report)
        prerequisites_ready = prerequisites_ready and report.ready
    return tuple(results)


_GATE_FAILURE_MESSAGES: Final[dict[str, str]] = {
    "program_evidence_valid": "program evidence 파일 또는 교차 검증에 문제가 있습니다.",
    "repository_audit_valid": "현재 repository audit가 유효하지 않습니다.",
    "manifest_present": "해당 월의 고정 monthly gate manifest가 없습니다.",
    "manifest_ids_supported": (
        "manifest 인정 ID를 현재 검증된 증거의 부분집합으로 확인할 수 없습니다."
    ),
    "manifest_minimums_met": "해당 월 manifest의 누적 최소 수량이 부족합니다.",
    "current_minimums_met": "현재 실제 acceptance 교집합이 해당 월 최소 수량에 못 미칩니다.",
    "latest_manifest_exact": (
        "최신 manifest의 ID·수량이 현재 실제 acceptance와 정확히 일치하지 않습니다."
    ),
    "latest_repository_audit_digest_matches": (
        "최신 manifest의 repository audit SHA-256이 현재 audit 결과와 일치하지 않습니다."
    ),
    "remote_matrix_same_commit": "유효한 4-cell 원격 matrix와 최신 manifest의 commit이 다릅니다.",
    "release_record_same_commit": (
        "v0.1.0 release record를 최신 manifest commit에서 확인할 수 없습니다."
    ),
    "required_gate_checks_passed": "해당 월의 고정 gate check가 모두 성공하지 않았습니다.",
    "all_manifest_commands_passed": "manifest에 실패하거나 실행하지 않은 command가 있습니다.",
    "mcp_owner_present": "월별 manifest에 사람 MCP owner가 없습니다.",
    "ci_evidence_same_repository": "CI run 근거가 검증된 원격 repository와 다릅니다.",
    "review_evidence_same_repository": "review 근거가 검증된 원격 repository와 다릅니다.",
    "release_evidence_same_repository": "release 근거가 검증된 원격 repository와 다릅니다.",
    "latest_source_state_matches": (
        "최신 manifest 대상 commit과 현재 깨끗한 증거 snapshot의 source 상태가 다릅니다."
    ),
    "prerequisite_gates_ready": "선행 월 gate가 준비되지 않았습니다.",
}


def _latest_source_state_matches(repository_root: Path, commit_sha: str | None) -> bool:
    if commit_sha is None:
        return False
    return LocalGitEvidence(repository_root).attestation_snapshot_matches(
        commit_sha,
        allowed_changed_paths=POST_TARGET_ATTESTATION_PATHS,
        required_changed_path=MONTHLY_GATE_PATH,
    )


def _snapshot_is_supported(
    snapshot: GateEvidenceSnapshot | None,
    actual_ids: Mapping[str, tuple[str, ...]],
) -> bool:
    if snapshot is None or snapshot.accepted_ids is None:
        return False
    for field in CORE_MANIFEST_FIELDS:
        declared = set(snapshot.accepted_ids.get(field, ()))
        if snapshot.accepted_counts.get(field, 0) != len(declared):
            return False
        if not declared.issubset(actual_ids.get(field, ())):
            return False
    return True


def _latest_manifest_matches_actual(
    snapshot: GateEvidenceSnapshot | None,
    actual_ids: Mapping[str, tuple[str, ...]],
) -> bool:
    if snapshot is None or snapshot.accepted_ids is None:
        return False
    final = snapshot.month == "2026-11"
    for field in CORE_MANIFEST_FIELDS:
        actual_field = field
        if final and field == "fitness_cards":
            actual_field = "published_cards"
        elif final and field == "local_profiles":
            actual_field = "final_profile_intersections"
        actual = set(actual_ids.get(actual_field, ()))
        declared = set(snapshot.accepted_ids.get(field, ()))
        if declared != actual or snapshot.accepted_counts.get(field, 0) != len(actual):
            return False
    return True


def _minimums_met(
    month: str,
    actual_ids: Mapping[str, tuple[str, ...]],
    *,
    final: bool,
) -> bool:
    for field, minimum in MONTHLY_MINIMUMS[month].items():
        actual_field = field
        if final and field == "fitness_cards":
            actual_field = "published_cards"
        elif final and field == "local_profiles":
            actual_field = "final_profile_intersections"
        if len(actual_ids.get(actual_field, ())) < minimum:
            return False
    return True


def _manifest_minimums_met(snapshot: GateEvidenceSnapshot | None, month: str) -> bool:
    return snapshot is not None and all(
        snapshot.accepted_counts.get(field, 0) >= minimum
        for field, minimum in MONTHLY_MINIMUMS[month].items()
    )


def _accepted_ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, Mapping):
        return ()
    ids = value.get("accepted_ids")
    if not isinstance(ids, Sequence) or isinstance(ids, (str, bytes)):
        return ()
    return tuple(sorted(item for item in ids if isinstance(item, str)))


def _string_mapping(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    return {
        key: item for key, item in value.items() if isinstance(key, str) and isinstance(item, str)
    }


def _attested_pytorch_ids(
    candidate_ids: Sequence[str],
    *,
    source_commits: Mapping[str, str],
    repository_urls: Mapping[str, str],
    latest_manifest_commit: str | None,
    remote_ci: RemoteCiMatrixReport,
) -> tuple[str, ...]:
    return _attested_source_ids(
        candidate_ids,
        source_commits=source_commits,
        repository_urls=repository_urls,
        latest_manifest_commit=latest_manifest_commit,
        remote_ci=remote_ci,
    )


def _attested_profile_ids(
    candidate_ids: Sequence[str],
    *,
    source_commits: Mapping[str, str],
    repository_urls: Mapping[str, str],
    latest_manifest_commit: str | None,
    remote_ci: RemoteCiMatrixReport,
) -> tuple[str, ...]:
    """Filter profile IDs to the same source state attested by manifest and CI."""

    return _attested_source_ids(
        candidate_ids,
        source_commits=source_commits,
        repository_urls=repository_urls,
        latest_manifest_commit=latest_manifest_commit,
        remote_ci=remote_ci,
    )


def _attested_source_ids(
    candidate_ids: Sequence[str],
    *,
    source_commits: Mapping[str, str],
    repository_urls: Mapping[str, str],
    latest_manifest_commit: str | None,
    remote_ci: RemoteCiMatrixReport,
) -> tuple[str, ...]:
    attested_commit = (
        remote_ci.accepted_commit_sha
        if remote_ci.accepted_count == 1
        and remote_ci.accepted_commit_sha is not None
        and remote_ci.accepted_commit_sha == latest_manifest_commit
        else None
    )
    return tuple(
        sorted(
            dataset_id
            for dataset_id in candidate_ids
            if attested_commit is not None
            and source_commits.get(dataset_id) == attested_commit
            and remote_ci.accepted_repository_url is not None
            and repository_urls.get(dataset_id) == remote_ci.accepted_repository_url
        )
    )


def _final_pytorch_target_ids(
    attested_ids: Sequence[str],
    *,
    latest_manifest_month: str | None,
) -> tuple[str, ...]:
    if latest_manifest_month != ROADMAP_MONTHS[-1]:
        return ()
    return tuple(sorted(attested_ids))


def _card_is_published(service: DatasetCatalogService, dataset_id: str) -> bool:
    card = service.get_fitness_card(dataset_id)
    review = card.get("review")
    return isinstance(review, Mapping) and review.get("status") == "published"


def _canonical_sha256(value: Mapping[str, Any]) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _load_release_evidence(repository_root: Path) -> _ReleaseEvidenceSummary:
    """release-evidence 기능이 함께 설치된 경우에만 고정 ledger를 합산한다."""

    try:
        module = importlib.import_module("kodfc.release_evidence")
    except ModuleNotFoundError as error:
        if error.name != "kodfc.release_evidence":
            raise
        return _ReleaseEvidenceSummary(False, True, 0, (), None)
    validator = getattr(module, "validate_release_evidence", None)
    if not callable(validator):
        return _ReleaseEvidenceSummary(True, False, 0, (), None)
    report = validator(repository_root)
    accepted_count = getattr(report, "accepted_count", 0)
    accepted_commits = getattr(report, "accepted_commits", ())
    is_valid = getattr(report, "is_valid", False)
    serialized = report.as_dict() if callable(getattr(report, "as_dict", None)) else None
    return _ReleaseEvidenceSummary(
        validator_available=True,
        is_valid=is_valid is True,
        accepted_count=(accepted_count if isinstance(accepted_count, int) else 0),
        accepted_commits=(
            tuple(sorted(item for item in accepted_commits if isinstance(item, str)))
            if isinstance(accepted_commits, Sequence)
            and not isinstance(accepted_commits, (str, bytes))
            else ()
        ),
        report=(serialized if isinstance(serialized, Mapping) else None),
    )
