"""사람 승인된 profile 재현성과 PyTorch CPU 실행 증거를 교차 검증한다."""

from __future__ import annotations

import hashlib
import json
import math
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import PurePosixPath
from typing import Any, Final, Literal, cast

from kodfc.artifact_paths import inspect_artifact_path
from kodfc.program.acceptance import (
    AcceptanceCategoryReport,
    AcceptanceCheck,
    AcceptanceDecision,
)
from kodfc.program.acceptance_records import AcceptanceRecordRegistry
from kodfc.program.artifact_audit import ArtifactAuditReport, ArtifactTextSnapshot, AuditableCard
from kodfc.program.evidence_references import (
    canonical_repository_reference,
    is_ci_run_reference,
    is_pull_request_reference,
    reference_matches_repository,
)
from kodfc.program.git_evidence import LocalGitEvidence
from kodfc.program.roadmap_plan import (
    LARGE_PROFILE_TARGET_COUNT,
    PROFILE_TARGET_COUNT,
    PYTORCH_TARGET_COUNT,
)
from kodfc.timestamps import instant_follows_date, parse_rfc3339
from kodfc.validation import (
    MAX_CARD_BYTES,
    MAX_PROFILE_REPORT_BYTES,
    MAX_PYTORCH_RUN_REPORT_BYTES,
    parse_and_validate_profile_content,
    parse_and_validate_pytorch_run_report_content,
)

type ArtifactTextReader = Callable[[tuple[str, ...], int], ArtifactTextSnapshot | None]
type ProfileExecutionScope = Literal["profile_execution", "large_profile_execution"]
SHA256_PATTERN: Final[re.Pattern[str]] = re.compile(r"^sha256:[a-f0-9]{64}$")
ABSOLUTE_WINDOWS_PATH: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z]:[/\\]")
LARGE_PROFILE_MIN_TOTAL_SIZE_BYTES = 1 * 1024 * 1024 * 1024
LARGE_PROFILE_MIN_RECORD_COUNT = 1_000_000
LARGE_PROFILE_MAX_DURATION_SECONDS = 60 * 60
LARGE_PROFILE_MAX_RESOURCE_BYTES = 8 * 1024 * 1024 * 1024
MAX_EXECUTION_ARTIFACT_BYTES = 4 * 1024 * 1024
AUTHORIZED_RUN_SCOPES = frozenset({"authorized_local_sample", "authorized_full_dataset"})
PROFILE_AGGREGATE_METADATA_FIELDS = frozenset(
    {
        "schema_version",
        "tool_version",
        "dataset_id",
        "execution_environment",
        "input_fingerprint",
        "input_path",
        "reproduction_command",
    }
)


@dataclass(frozen=True, slots=True)
class FinalGoalIntersection:
    """로드맵 목표 하나의 증거 집합 교집합."""

    target_count: int
    component_ids: tuple[tuple[str, tuple[str, ...]], ...]

    @property
    def accepted_ids(self) -> tuple[str, ...]:
        """모든 구성 증거에 들어 있는 ID를 반환한다."""

        if not self.component_ids:
            return ()
        intersection = set(self.component_ids[0][1])
        for _name, ids in self.component_ids[1:]:
            intersection.intersection_update(ids)
        return tuple(sorted(intersection))

    def as_dict(self) -> dict[str, object]:
        """목표, 현재 수량과 교집합 입력을 결정적으로 직렬화한다."""

        accepted_ids = self.accepted_ids
        return {
            "target_count": self.target_count,
            "accepted_count": len(accepted_ids),
            "remaining_count": max(0, self.target_count - len(accepted_ids)),
            "accepted_ids": list(accepted_ids),
            "intersection": {name: list(ids) for name, ids in self.component_ids},
        }


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceReport:
    """실행 증거 판정과 최종 목표 교집합."""

    profile_execution: AcceptanceCategoryReport
    large_profile_execution: AcceptanceCategoryReport
    pytorch_execution: AcceptanceCategoryReport
    final_profile_cards: FinalGoalIntersection
    final_large_profile_executions: FinalGoalIntersection
    final_pytorch_cpu_examples: FinalGoalIntersection
    profile_source_commits: tuple[tuple[str, str], ...]
    profile_repository_urls: tuple[tuple[str, str], ...]
    large_profile_source_commits: tuple[tuple[str, str], ...]
    large_profile_repository_urls: tuple[tuple[str, str], ...]
    pytorch_source_commits: tuple[tuple[str, str], ...]
    pytorch_repository_urls: tuple[tuple[str, str], ...]

    def as_dict(self) -> dict[str, object]:
        """Repository audit에 포함할 결정적 JSON 형태를 반환한다."""

        return {
            "profile_execution": self.profile_execution.as_dict(),
            "large_profile_execution": self.large_profile_execution.as_dict(),
            "pytorch_execution": self.pytorch_execution.as_dict(),
            "final_goal_intersections": {
                "profile_cards": self.final_profile_cards.as_dict(),
                "large_profile_executions": self.final_large_profile_executions.as_dict(),
                "pytorch_cpu_examples": self.final_pytorch_cpu_examples.as_dict(),
            },
            "profile_source_commits": dict(self.profile_source_commits),
            "profile_repository_urls": dict(self.profile_repository_urls),
            "large_profile_source_commits": dict(self.large_profile_source_commits),
            "large_profile_repository_urls": dict(self.large_profile_repository_urls),
            "pytorch_source_commits": dict(self.pytorch_source_commits),
            "pytorch_repository_urls": dict(self.pytorch_repository_urls),
        }


@dataclass(slots=True)
class _ProfileInspection:
    two_runs: bool = False
    safe_reports: bool = False
    stable_files: bool = False
    distinct_files: bool = False
    schema_valid: bool = False
    metadata_matches: bool = False
    consistent_context: bool = False
    same_input: bool = False
    same_aggregate: bool = False
    card_linked: bool = False
    repository_linked: bool = False
    git_commit_exists: bool = False
    commit_report_digests_match: bool = False
    commit_card_digest_matches: bool = False
    resource_usage_recorded: bool = False
    large_input: bool = False
    resource_usage_within_limits: bool = False
    source_commit_sha: str | None = None
    repository_url: str | None = None


@dataclass(frozen=True, slots=True)
class _ProfileAssessment:
    decision: AcceptanceDecision
    source_commit_sha: str | None
    repository_url: str | None


@dataclass(slots=True)
class _PytorchInspection:
    two_runs: bool = False
    safe_reports: bool = False
    stable_files: bool = False
    schema_valid: bool = False
    metadata_matches: bool = False
    scopes_valid: bool = False
    authorization_valid: bool = False
    ci_matches: bool = False
    distinct_run_instants: bool = False
    repository_linked: bool = False
    commit_linked: bool = False
    git_commit_exists: bool = False
    commit_artifact_digests_match: bool = False
    card_status_valid: bool = False
    card_environment_matches: bool = False
    card_artifacts_match: bool = False
    artifact_digests_match: bool = False
    label_mapping_valid: bool = False
    source_commit_sha: str | None = None
    repository_url: str | None = None


@dataclass(frozen=True, slots=True)
class _PytorchAssessment:
    decision: AcceptanceDecision
    source_commit_sha: str | None
    repository_url: str | None


def _accepted_source_values(
    assessments: Sequence[_ProfileAssessment],
    *,
    attribute: Literal["source_commit_sha", "repository_url"],
) -> tuple[tuple[str, str], ...]:
    """Return accepted profile source attestations in deterministic order."""

    values: list[tuple[str, str]] = []
    for assessment in assessments:
        if not assessment.decision.accepted:
            continue
        value = (
            assessment.source_commit_sha
            if attribute == "source_commit_sha"
            else assessment.repository_url
        )
        if value is not None:
            values.append((assessment.decision.item_id, value))
    return tuple(sorted(values))


def audit_execution_evidence(
    cards: Sequence[AuditableCard],
    *,
    records: AcceptanceRecordRegistry,
    artifacts: ArtifactAuditReport,
    fitness_cards: AcceptanceCategoryReport,
    read_text: ArtifactTextReader,
    git_evidence: LocalGitEvidence,
) -> ExecutionEvidenceReport:
    """고정 ledger가 참조한 실행 보고서만 안전하게 읽어 목표 근거를 판정한다."""

    card_index = {card.dataset_id: card for card in cards}
    profile_static_ids = tuple(decision.item_id for decision in artifacts.profile_reports.accepted)
    pytorch_static_ids = tuple(
        decision.item_id
        for decision in artifacts.pytorch_artifacts.decisions
        if all(check.passed or check.code == "PYTORCH_CPU_EXECUTION" for check in decision.checks)
    )
    fitness_ids = tuple(decision.item_id for decision in fitness_cards.accepted)

    profile_assessments = tuple(
        _assess_profile_execution(
            dataset_id,
            card=card_index.get(dataset_id),
            records=records,
            static_accepted=dataset_id in profile_static_ids,
            read_text=read_text,
            git_evidence=git_evidence,
        )
        for dataset_id in records.dataset_ids_for_scope("profile_execution")
    )
    large_profile_assessments = tuple(
        _assess_profile_execution(
            dataset_id,
            card=card_index.get(dataset_id),
            records=records,
            static_accepted=dataset_id in profile_static_ids,
            read_text=read_text,
            git_evidence=git_evidence,
            record_scope="large_profile_execution",
            require_large=True,
        )
        for dataset_id in records.dataset_ids_for_scope("large_profile_execution")
    )
    pytorch_assessments = tuple(
        _assess_pytorch_execution(
            dataset_id,
            card=card_index.get(dataset_id),
            records=records,
            static_accepted=dataset_id in pytorch_static_ids,
            read_text=read_text,
            git_evidence=git_evidence,
        )
        for dataset_id in records.dataset_ids_for_scope("pytorch_execution")
    )
    profile_report = AcceptanceCategoryReport.from_decisions(
        tuple(assessment.decision for assessment in profile_assessments)
    )
    large_profile_report = AcceptanceCategoryReport.from_decisions(
        tuple(assessment.decision for assessment in large_profile_assessments)
    )
    pytorch_report = AcceptanceCategoryReport.from_decisions(
        tuple(assessment.decision for assessment in pytorch_assessments)
    )
    profile_source_commits = _accepted_source_values(
        profile_assessments,
        attribute="source_commit_sha",
    )
    profile_repository_urls = _accepted_source_values(
        profile_assessments,
        attribute="repository_url",
    )
    large_profile_source_commits = _accepted_source_values(
        large_profile_assessments,
        attribute="source_commit_sha",
    )
    large_profile_repository_urls = _accepted_source_values(
        large_profile_assessments,
        attribute="repository_url",
    )
    pytorch_source_commits = tuple(
        sorted(
            (assessment.decision.item_id, assessment.source_commit_sha)
            for assessment in pytorch_assessments
            if assessment.decision.accepted and assessment.source_commit_sha is not None
        )
    )
    pytorch_repository_urls = tuple(
        sorted(
            (assessment.decision.item_id, assessment.repository_url)
            for assessment in pytorch_assessments
            if assessment.decision.accepted and assessment.repository_url is not None
        )
    )
    published_ids = tuple(
        sorted(
            card.dataset_id
            for card in cards
            if isinstance(card.card.get("review"), Mapping)
            and cast(Mapping[str, Any], card.card["review"]).get("status") == "published"
        )
    )
    loader_verified_ids = tuple(
        sorted(
            card.dataset_id
            for card in cards
            if isinstance(card.card.get("pytorch"), Mapping)
            and cast(Mapping[str, Any], card.card["pytorch"]).get("status")
            in {"loader_verified", "baseline_verified"}
        )
    )
    return ExecutionEvidenceReport(
        profile_execution=profile_report,
        large_profile_execution=large_profile_report,
        pytorch_execution=pytorch_report,
        profile_source_commits=profile_source_commits,
        profile_repository_urls=profile_repository_urls,
        large_profile_source_commits=large_profile_source_commits,
        large_profile_repository_urls=large_profile_repository_urls,
        pytorch_source_commits=pytorch_source_commits,
        pytorch_repository_urls=pytorch_repository_urls,
        final_profile_cards=FinalGoalIntersection(
            target_count=PROFILE_TARGET_COUNT,
            component_ids=(
                ("fitness_card_acceptance", tuple(sorted(fitness_ids))),
                ("published_cards", published_ids),
                ("static_profile_artifacts", tuple(sorted(profile_static_ids))),
                (
                    "reproducible_profile_execution",
                    tuple(decision.item_id for decision in profile_report.accepted),
                ),
            ),
        ),
        final_large_profile_executions=FinalGoalIntersection(
            target_count=LARGE_PROFILE_TARGET_COUNT,
            component_ids=(
                ("fitness_card_acceptance", tuple(sorted(fitness_ids))),
                ("published_cards", published_ids),
                ("static_profile_artifacts", tuple(sorted(profile_static_ids))),
                (
                    "bounded_large_profile_execution",
                    tuple(decision.item_id for decision in large_profile_report.accepted),
                ),
            ),
        ),
        final_pytorch_cpu_examples=FinalGoalIntersection(
            target_count=PYTORCH_TARGET_COUNT,
            component_ids=(
                ("fitness_card_acceptance", tuple(sorted(fitness_ids))),
                ("loader_verified_cards", loader_verified_ids),
                ("static_pytorch_artifacts", tuple(sorted(pytorch_static_ids))),
                (
                    "authorized_cpu_execution",
                    tuple(decision.item_id for decision in pytorch_report.accepted),
                ),
            ),
        ),
    )


def _assess_profile_execution(
    dataset_id: str,
    *,
    card: AuditableCard | None,
    records: AcceptanceRecordRegistry,
    static_accepted: bool,
    read_text: ArtifactTextReader,
    git_evidence: LocalGitEvidence,
    record_scope: ProfileExecutionScope = "profile_execution",
    require_large: bool = False,
) -> _ProfileAssessment:
    inspection = _ProfileInspection()

    def verify(record: Mapping[str, Any]) -> Sequence[str]:
        return _inspect_profile_record(
            record,
            card=card,
            inspection=inspection,
            read_text=read_text,
            git_evidence=git_evidence,
            require_large=require_large,
        )

    approval_verified = records.execution_verified(
        dataset_id,
        record_scope,
        verify,
    )
    checks: tuple[AcceptanceCheck, ...] = (
        _manual_check(
            "PROFILE_EXECUTION_APPROVAL",
            approval_verified,
            "사람 reviewer, owner와 pull request 승인 및 실행 선언을 대조했습니다.",
            "실행 acceptance record의 사람 승인 또는 의미 대조를 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_TWO_RUNS",
            inspection.two_runs,
            "서로 다른 시각의 실행 두 건이 기록되어 있습니다.",
            "동일 입력 재현성에 필요한 실행 두 건을 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_SAFE_REPORTS",
            inspection.safe_reports,
            "두 보고서가 dataset별 고정 상대경로에 있습니다.",
            "하나 이상의 보고서 경로가 허용 범위를 벗어납니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_STABLE_FILES",
            inspection.stable_files,
            "두 보고서를 일반 파일의 안정된 스냅샷으로 읽었습니다.",
            "보고서가 없거나 링크·특수 파일·과대 파일이거나 검사 중 변경되었습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_DISTINCT_FILES",
            inspection.distinct_files,
            "두 보고서가 서로 다른 일반 파일 snapshot입니다.",
            "두 보고서 경로가 같은 inode 또는 파일 snapshot을 공유합니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_REPORT_SCHEMA",
            inspection.schema_valid,
            "두 보고서가 profile-report 스키마와 불변식을 통과했습니다.",
            "하나 이상의 보고서가 profile-report 검증에 실패했습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_METADATA_MATCH",
            inspection.metadata_matches,
            "명령, 환경, 실행일과 보고서 SHA-256이 실제 보고서와 일치합니다.",
            "실행 선언과 실제 보고서 메타데이터가 일치하지 않습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_CONSISTENT_CONTEXT",
            inspection.consistent_context,
            "두 실행의 canonical 명령과 execution_environment가 정확히 같습니다.",
            "두 실행의 명령 또는 execution_environment가 다르거나 canonical하지 않습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_SAME_INPUT",
            inspection.same_input,
            "두 실행의 입력 fingerprint가 같습니다.",
            "두 실행이 같은 입력을 사용했다는 근거가 없습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_SAME_AGGREGATE",
            inspection.same_aggregate,
            "두 보고서의 집계 결과가 같습니다.",
            "두 보고서의 집계 결과가 다르거나 집계 SHA-256이 일치하지 않습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_CARD_LINK",
            inspection.card_linked,
            "두 실행 보고서가 모두 현재 카드의 서로 다른 local_profile 근거에 연결되어 있습니다.",
            "두 실행 보고서 모두가 현재 카드의 local_profile 근거에 연결되지 않았습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_REPOSITORY_LINK",
            inspection.repository_linked,
            "실행 승인 PR이 선언된 repository에 연결됩니다.",
            "실행 승인 PR이 선언된 repository에 연결되지 않습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_GIT_COMMIT",
            inspection.git_commit_exists,
            "source commit이 실제 로컬 Git commit object입니다.",
            "source commit을 실제 로컬 Git commit object로 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_COMMIT_REPORT_DIGESTS",
            inspection.commit_report_digests_match,
            "두 보고서 SHA-256이 source commit의 Git blob과 일치합니다.",
            "보고서가 source commit에 없거나 Git blob SHA-256이 현재 보고서와 다릅니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_COMMIT_CARD_DIGEST",
            inspection.commit_card_digest_matches,
            "현재 Fitness Card가 source commit의 Git blob과 정확히 일치합니다.",
            "Fitness Card가 source commit에 없거나 현재 내용과 Git blob이 다릅니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_RESOURCE_USAGE",
            inspection.resource_usage_recorded,
            "두 run의 duration·peak memory·temporary disk 사용량이 기록되어 있습니다.",
            "하나 이상의 run에 구조화된 resource_usage가 없습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_STATIC_ARTIFACT",
            static_accepted,
            "연결된 profile artifact의 정적 감사를 통과했습니다.",
            "연결된 profile artifact의 정적 감사를 통과하지 못했습니다.",
        ),
    )
    if require_large:
        checks += (
            _boolean_check(
                "LARGE_PROFILE_EXECUTION_INPUT_SCALE",
                inspection.large_input,
                "두 실제 보고서가 1 GiB 또는 100만 레코드 규모 기준을 충족합니다.",
                "실제 보고서가 1 GiB 또는 100만 레코드 규모 기준을 충족하지 않습니다.",
            ),
            _boolean_check(
                "LARGE_PROFILE_EXECUTION_RESOURCE_LIMITS",
                inspection.resource_usage_within_limits,
                "두 run이 각각 1시간·8 GiB memory·8 GiB temporary disk 한도 이내입니다.",
                "하나 이상의 run이 시간·memory·temporary disk 한도를 초과했습니다.",
            ),
        )
    decision = AcceptanceDecision(item_id=dataset_id, checks=checks)
    return _ProfileAssessment(
        decision=decision,
        source_commit_sha=inspection.source_commit_sha if decision.accepted else None,
        repository_url=inspection.repository_url if decision.accepted else None,
    )


def _inspect_profile_record(
    record: Mapping[str, Any],
    *,
    card: AuditableCard | None,
    inspection: _ProfileInspection,
    read_text: ArtifactTextReader,
    git_evidence: LocalGitEvidence,
    require_large: bool,
) -> tuple[str, ...]:
    dataset_id = cast(str, record["dataset_id"])
    assertions = cast(Mapping[str, Any], record["assertions"])
    runs = cast(Sequence[Mapping[str, Any]], assertions["runs"])
    reviewed_at = date.fromisoformat(cast(str, assertions["reviewed_at"]))
    source_commit_sha = cast(str, assertions["source_commit_sha"])
    declared_repository_url = canonical_repository_reference(assertions.get("repository_url"))
    provenance = cast(Mapping[str, Any], record["provenance"])
    provenance_evidence = cast(Mapping[str, Any], provenance["evidence"])
    approval_reference = provenance_evidence.get("reference")
    inspection.repository_linked = (
        declared_repository_url is not None
        and is_pull_request_reference(approval_reference)
        and reference_matches_repository(
            approval_reference,
            declared_repository_url,
            kind="pull_request",
        )
    )
    inspection.repository_url = declared_repository_url if inspection.repository_linked else None
    inspection.source_commit_sha = source_commit_sha
    inspection.git_commit_exists = git_evidence.commit_exists(source_commit_sha)
    run_instants = tuple(_utc_instant(run.get("executed_at")) for run in runs)
    inspection.two_runs = (
        len(runs) == 2
        and len({cast(str, run["report_path"]) for run in runs}) == 2
        and all(instant is not None for instant in run_instants)
        and len(set(run_instants)) == 2
    )
    if not inspection.two_runs:
        return ("profile 실행은 서로 다른 경로와 시각의 정확히 두 run이어야 합니다.",)

    expected_prefix = ("reports", "profiles", dataset_id)
    paths = [
        inspect_artifact_path(
            run["report_path"],
            expected_prefix=expected_prefix,
            supported_suffixes=frozenset({".json"}),
        )
        for run in runs
    ]
    inspection.safe_reports = all(
        path.expected_root and path.supported_suffix and path.parts is not None for path in paths
    )
    if not inspection.safe_reports:
        return ("profile run report가 dataset별 고정 JSON 상대경로에 있지 않습니다.",)

    snapshots = [
        _read_stable_snapshot(
            read_text, cast(tuple[str, ...], path.parts), MAX_PROFILE_REPORT_BYTES
        )
        for path in paths
    ]
    inspection.stable_files = all(snapshot is not None for snapshot in snapshots)
    if not inspection.stable_files:
        return ("profile run report를 안정된 일반 파일 스냅샷으로 읽을 수 없습니다.",)
    stable_snapshots = [cast(ArtifactTextSnapshot, snapshot) for snapshot in snapshots]
    inspection.distinct_files = len({snapshot.identity for snapshot in stable_snapshots}) == 2

    documents: list[Mapping[str, Any]] = []
    for snapshot in stable_snapshots:
        document, validation = parse_and_validate_profile_content(snapshot.content, suffix=".json")
        if not validation.is_valid or not isinstance(document, Mapping):
            break
        documents.append(cast(Mapping[str, Any], document))
    inspection.schema_valid = len(documents) == 2
    if not inspection.schema_valid:
        return ("profile run report가 profile-report 스키마 또는 불변식과 일치하지 않습니다.",)

    resource_usages = [run.get("resource_usage") for run in runs]
    inspection.resource_usage_recorded = all(
        isinstance(resource_usage, Mapping) and _resource_usage_is_finite(resource_usage)
        for resource_usage in resource_usages
    )
    inspection.resource_usage_within_limits = inspection.resource_usage_recorded and all(
        _large_profile_resource_usage_within_limits(cast(Mapping[str, Any], resource_usage))
        for resource_usage in resource_usages
    )
    inspection.large_input = all(
        (
            isinstance(document.get("total_size_bytes"), int)
            and cast(int, document["total_size_bytes"]) >= LARGE_PROFILE_MIN_TOTAL_SIZE_BYTES
        )
        or (
            isinstance(document.get("record_count"), int)
            and cast(int, document["record_count"]) >= LARGE_PROFILE_MIN_RECORD_COUNT
        )
        for document in documents
    )

    metadata_matches = True
    commands: list[str] = []
    environments: list[str] = []
    for run, snapshot, document in zip(runs, stable_snapshots, documents, strict=True):
        executed_at = parse_rfc3339(run["executed_at"])
        canonical_command = _canonical_profile_command(document)
        command = cast(str, run["command"])
        environment = run["environment"]
        commands.append(command)
        environments.append(
            json.dumps(environment, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        )
        metadata_matches = metadata_matches and all(
            (
                cast(str, run["report_sha256"]) == _sha256(snapshot.content),
                canonical_command is not None,
                command == canonical_command,
                document.get("reproduction_command") == canonical_command,
                environment == document.get("execution_environment"),
                run["input_fingerprint"] == document.get("input_fingerprint"),
                document.get("dataset_id") == dataset_id,
                document.get("column_name_mode") == "sha256",
                document.get("label_value_mode") == "sha256",
                executed_at is not None and not instant_follows_date(executed_at, reviewed_at),
            )
        )
    inspection.metadata_matches = metadata_matches
    document_environments = [
        json.dumps(
            document.get("execution_environment"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        for document in documents
    ]
    inspection.consistent_context = (
        len(set(commands)) == 1
        and len(set(environments)) == 1
        and len(set(document_environments)) == 1
        and environments == document_environments
    )

    fingerprints = [document.get("input_fingerprint") for document in documents]
    inspection.same_input = (
        len(set(fingerprints)) == 1
        and isinstance(fingerprints[0], str)
        and SHA256_PATTERN.fullmatch(fingerprints[0]) is not None
    )
    aggregate_hashes = [_profile_aggregate_sha256(document) for document in documents]
    declared_aggregate_hashes = [cast(str, run["aggregate_sha256"]) for run in runs]
    inspection.same_aggregate = (
        len(set(aggregate_hashes)) == 1 and aggregate_hashes == declared_aggregate_hashes
    )
    card_uris = _profile_card_uris(card)
    run_paths = {cast(str, run["report_path"]) for run in runs}
    inspection.card_linked = len(run_paths) == 2 and run_paths.issubset(card_uris)

    if inspection.git_commit_exists:
        inspection.commit_report_digests_match = all(
            git_evidence.blob_sha256(
                source_commit_sha,
                cast(str, run["report_path"]),
                max_bytes=MAX_PROFILE_REPORT_BYTES,
            )
            == cast(str, run["report_sha256"])
            for run in runs
        )
        if card is not None:
            card_snapshot = _read_stable_snapshot(
                read_text,
                card.card_path_parts,
                MAX_CARD_BYTES,
            )
            card_path = PurePosixPath(*card.card_path_parts).as_posix()
            inspection.commit_card_digest_matches = (
                card_snapshot is not None
                and card_snapshot.identity == card.snapshot_identity
                and card_snapshot.state == card.snapshot_state
                and git_evidence.blob_sha256(
                    source_commit_sha,
                    card_path,
                    max_bytes=MAX_CARD_BYTES,
                )
                == _sha256(card_snapshot.content)
            )

    issues: list[str] = []
    if not inspection.distinct_files:
        issues.append("profile run report 두 경로가 서로 다른 파일 inode를 가리키지 않습니다.")
    if not inspection.metadata_matches:
        issues.append(
            "profile run 선언의 명령·환경·날짜·fingerprint·보고서 해시가 실제 보고서와 다릅니다."
        )
    if not inspection.consistent_context:
        issues.append(
            "profile run 두 건의 canonical 명령과 execution_environment가 정확히 같지 않습니다."
        )
    if not inspection.same_input:
        issues.append("profile run 두 건의 input_fingerprint가 같지 않습니다.")
    if not inspection.same_aggregate:
        issues.append("profile run 두 건의 집계 결과 또는 aggregate_sha256이 같지 않습니다.")
    if not inspection.card_linked:
        issues.append(
            "profile run report 두 건 모두가 현재 카드의 서로 다른 local_profile "
            "evidence에 연결되지 않았습니다."
        )
    if not inspection.repository_linked:
        issues.append("profile 실행 승인 PR이 선언된 repository에 연결되지 않습니다.")
    if not inspection.git_commit_exists:
        issues.append("source commit을 실제 로컬 Git commit object로 확인할 수 없습니다.")
    if not inspection.commit_report_digests_match:
        issues.append("profile report가 source commit의 Git blob과 일치하지 않습니다.")
    if not inspection.commit_card_digest_matches:
        issues.append("현재 Fitness Card가 source commit의 Git blob과 일치하지 않습니다.")
    if not inspection.resource_usage_recorded:
        issues.append("profile run 두 건 모두에 구조화된 resource_usage가 기록되지 않았습니다.")
    if require_large and not inspection.large_input:
        issues.append("실제 profile report가 1 GiB 또는 100만 레코드 기준을 충족하지 않습니다.")
    if require_large and not inspection.resource_usage_within_limits:
        issues.append("large profile run의 시간 또는 memory·temporary disk 한도를 초과했습니다.")
    return tuple(issues)


def _large_profile_resource_usage_within_limits(resource_usage: Mapping[str, Any]) -> bool:
    duration = resource_usage.get("duration_seconds")
    peak_memory = resource_usage.get("peak_memory_bytes")
    temporary_disk = resource_usage.get("temporary_disk_bytes")
    return (
        isinstance(duration, (int, float))
        and not isinstance(duration, bool)
        and math.isfinite(duration)
        and duration >= 0
        and duration <= LARGE_PROFILE_MAX_DURATION_SECONDS
        and isinstance(peak_memory, int)
        and not isinstance(peak_memory, bool)
        and peak_memory >= 0
        and peak_memory <= LARGE_PROFILE_MAX_RESOURCE_BYTES
        and isinstance(temporary_disk, int)
        and not isinstance(temporary_disk, bool)
        and temporary_disk >= 0
        and temporary_disk <= LARGE_PROFILE_MAX_RESOURCE_BYTES
    )


def _resource_usage_is_finite(resource_usage: Mapping[str, Any]) -> bool:
    duration = resource_usage.get("duration_seconds")
    peak_memory = resource_usage.get("peak_memory_bytes")
    temporary_disk = resource_usage.get("temporary_disk_bytes")
    return (
        isinstance(duration, (int, float))
        and not isinstance(duration, bool)
        and math.isfinite(duration)
        and duration >= 0
        and isinstance(peak_memory, int)
        and not isinstance(peak_memory, bool)
        and peak_memory >= 0
        and isinstance(temporary_disk, int)
        and not isinstance(temporary_disk, bool)
        and temporary_disk >= 0
    )


def _utc_instant(value: object) -> datetime | None:
    parsed = parse_rfc3339(value)
    return parsed.astimezone(UTC) if parsed is not None else None


def _assess_pytorch_execution(
    dataset_id: str,
    *,
    card: AuditableCard | None,
    records: AcceptanceRecordRegistry,
    static_accepted: bool,
    read_text: ArtifactTextReader,
    git_evidence: LocalGitEvidence,
) -> _PytorchAssessment:
    inspection = _PytorchInspection()

    def verify(record: Mapping[str, Any]) -> Sequence[str]:
        return _inspect_pytorch_record(
            record,
            card=card,
            inspection=inspection,
            read_text=read_text,
            git_evidence=git_evidence,
        )

    approval_verified = records.execution_verified(
        dataset_id,
        "pytorch_execution",
        verify,
    )
    checks = (
        _manual_check(
            "PYTORCH_EXECUTION_APPROVAL",
            approval_verified,
            "사람 reviewer, owner, pull request와 CI 실행 선언을 대조했습니다.",
            "PyTorch 실행 acceptance record의 승인 또는 의미 대조를 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_TWO_RUNS",
            inspection.two_runs,
            "합성 fixture와 승인 데이터 실행 보고서 두 건이 기록되어 있습니다.",
            "두 개의 서로 다른 실행 보고서를 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_SAFE_REPORTS",
            inspection.safe_reports,
            "실행 보고서가 dataset별 고정 상대경로에 있습니다.",
            "하나 이상의 실행 보고서 경로가 허용 범위를 벗어납니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_STABLE_FILES",
            inspection.stable_files,
            "실행 보고서와 source artifact를 안정된 일반 파일로 읽었습니다.",
            "보고서 또는 source가 없거나 링크·특수·과대 파일이거나 검사 중 변경되었습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_REPORT_SCHEMA",
            inspection.schema_valid,
            "두 보고서가 pytorch-run-report 스키마와 불변식을 통과했습니다.",
            "하나 이상의 보고서가 pytorch-run-report 검증에 실패했습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_METADATA_MATCH",
            inspection.metadata_matches,
            "dataset_id, 실행일과 보고서 SHA-256이 ledger 선언과 일치합니다.",
            "실행 보고서의 dataset_id, 실행일 또는 SHA-256이 ledger 선언과 다릅니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_SCOPES",
            inspection.scopes_valid,
            "synthetic_fixture와 승인된 로컬 표본 또는 전체 데이터 실행을 모두 확인했습니다.",
            "합성 실행과 승인 데이터 실행이 모두 존재하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_AUTHORIZATION",
            inspection.authorization_valid,
            "승인 run의 authority, PR 근거와 입력 fingerprint를 대조했습니다.",
            "승인 run의 구조화된 승인 근거가 owner·PR·입력 fingerprint와 일치하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_CI",
            inspection.ci_matches,
            "공개 CI 근거와 실행 보고서를 대조했습니다.",
            "CI URL 선언이 보고서와 일치하지 않거나 안전한 공개 URL이 아닙니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_DISTINCT_INSTANTS",
            inspection.distinct_run_instants,
            "두 run이 서로 다른 UTC instant에 실행되었습니다.",
            "표현만 다르고 같은 UTC instant이거나 실행 시각을 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_REPOSITORY_LINK",
            inspection.repository_linked,
            "실행·CI·승인 PR이 선언된 같은 repository에 연결됩니다.",
            "실행·CI·승인 PR이 하나의 검증된 repository에 연결되지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_COMMIT_LINK",
            inspection.commit_linked,
            "두 run의 ledger·report가 같은 40자 source commit SHA를 가리킵니다.",
            "두 run의 ledger·report commit SHA가 서로 일치하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_GIT_COMMIT",
            inspection.git_commit_exists,
            "source commit이 실제 로컬 Git commit object입니다.",
            "source commit을 실제 로컬 Git commit object로 확인할 수 없습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_CARD_STATUS",
            inspection.card_status_valid,
            "현재 카드가 loader_verified 또는 baseline_verified 상태입니다.",
            "현재 카드가 검증된 loader 상태가 아닙니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_CARD_ENVIRONMENT",
            inspection.card_environment_matches,
            "두 run의 Python·PyTorch·CPU 환경이 현재 카드 tested_environments와 일치합니다.",
            "하나 이상의 run 환경이 현재 카드 tested_environments와 정확히 일치하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_CARD_ARTIFACTS",
            inspection.card_artifacts_match,
            "실행한 Dataset/DataLoader 경로가 현재 카드 artifact와 일치합니다.",
            "실행 보고서의 Dataset/DataLoader 경로가 현재 카드와 다릅니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_ARTIFACT_DIGESTS",
            inspection.artifact_digests_match,
            "실행 보고서의 source SHA-256이 현재 파일과 일치합니다.",
            "source artifact SHA-256이 보고서 선언과 일치하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_COMMIT_ARTIFACT_DIGESTS",
            inspection.commit_artifact_digests_match,
            "실행 artifact SHA-256이 source commit의 Git blob과 일치합니다.",
            "실행 artifact SHA-256이 source commit의 Git blob과 일치하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_LABEL_MAPPING",
            inspection.label_mapping_valid,
            "두 run의 label mapping이 서로 같고 카드의 모든 supported task를 검증했습니다.",
            "label mapping이 run 사이 또는 카드 supported task 계약과 일치하지 않습니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_STATIC_ARTIFACT",
            static_accepted,
            "PyTorch artifact의 정적 감사를 통과했습니다.",
            "PyTorch artifact의 정적 감사를 통과하지 못했습니다.",
        ),
    )
    decision = AcceptanceDecision(item_id=dataset_id, checks=checks)
    return _PytorchAssessment(
        decision=decision,
        source_commit_sha=inspection.source_commit_sha if decision.accepted else None,
        repository_url=inspection.repository_url if decision.accepted else None,
    )


def _inspect_pytorch_record(
    record: Mapping[str, Any],
    *,
    card: AuditableCard | None,
    inspection: _PytorchInspection,
    read_text: ArtifactTextReader,
    git_evidence: LocalGitEvidence,
) -> tuple[str, ...]:
    dataset_id = cast(str, record["dataset_id"])
    assertions = cast(Mapping[str, Any], record["assertions"])
    runs = cast(Sequence[Mapping[str, Any]], assertions["runs"])
    reviewed_at = date.fromisoformat(cast(str, assertions["reviewed_at"]))
    declared_repository_url = canonical_repository_reference(assertions.get("repository_url"))
    inspection.two_runs = (
        len(runs) == 2 and len({cast(str, run["report_path"]) for run in runs}) == 2
    )
    if not inspection.two_runs:
        return ("PyTorch 실행은 서로 다른 경로의 정확히 두 run report여야 합니다.",)

    expected_prefix = ("reports", "pytorch-runs", dataset_id)
    paths = [
        inspect_artifact_path(
            run["report_path"],
            expected_prefix=expected_prefix,
            supported_suffixes=frozenset({".json"}),
        )
        for run in runs
    ]
    inspection.safe_reports = all(
        path.expected_root and path.supported_suffix and path.parts is not None for path in paths
    )
    if not inspection.safe_reports:
        return ("PyTorch run report가 dataset별 고정 JSON 상대경로에 있지 않습니다.",)

    snapshots = [
        _read_stable_snapshot(
            read_text,
            cast(tuple[str, ...], path.parts),
            MAX_PYTORCH_RUN_REPORT_BYTES,
        )
        for path in paths
    ]
    inspection.stable_files = all(snapshot is not None for snapshot in snapshots)
    if not inspection.stable_files:
        return ("PyTorch run report를 안정된 일반 파일 스냅샷으로 읽을 수 없습니다.",)

    stable_snapshots = [cast(ArtifactTextSnapshot, snapshot) for snapshot in snapshots]
    documents: list[Mapping[str, Any]] = []
    for snapshot in stable_snapshots:
        document, validation = parse_and_validate_pytorch_run_report_content(snapshot.content)
        if not validation.is_valid or not isinstance(document, Mapping):
            break
        documents.append(cast(Mapping[str, Any], document))
    inspection.schema_valid = len(documents) == 2
    if not inspection.schema_valid:
        return ("PyTorch run report가 스키마 또는 교차 불변식과 일치하지 않습니다.",)

    provenance = cast(Mapping[str, Any], record["provenance"])
    provenance_evidence = cast(Mapping[str, Any], provenance["evidence"])
    approval_reference = provenance_evidence.get("reference")
    approving_owner = provenance.get("owner")

    report_metadata_matches = True
    ci_checks: list[bool] = []
    authorization_checks: list[bool] = []
    commit_values: list[str] = []
    run_instants: list[datetime | None] = []
    report_repository_urls: list[str | None] = []
    for run, snapshot, document in zip(runs, stable_snapshots, documents, strict=True):
        executed_at = parse_rfc3339(document["executed_at"])
        run_instants.append(_utc_instant(document["executed_at"]))
        ci_reference = cast(str, run["ci_reference"])
        ledger_commit = cast(str, run["commit_sha"])
        report_commit = cast(str, document["commit_sha"])
        report_repository_url = canonical_repository_reference(document.get("repository_url"))
        report_repository_urls.append(report_repository_url)
        commit_values.extend((ledger_commit, report_commit))
        report_metadata_matches = report_metadata_matches and all(
            (
                cast(str, run["report_sha256"]) == _sha256(snapshot.content),
                document.get("dataset_id") == dataset_id,
                executed_at is not None and not instant_follows_date(executed_at, reviewed_at),
                report_repository_url == declared_repository_url,
            )
        )
        ci_checks.append(
            is_ci_run_reference(ci_reference)
            and ci_reference == document.get("ci_reference")
            and reference_matches_repository(
                ci_reference,
                declared_repository_url,
                kind="ci_run",
            )
        )

        authorization = cast(Mapping[str, Any], document["authorization"])
        input_document = cast(Mapping[str, Any], document["input"])
        if document["run_scope"] in AUTHORIZED_RUN_SCOPES:
            authorization_checks.append(
                authorization.get("confirmed") is True
                and authorization.get("approving_authority") == approving_owner
                and authorization.get("approval_reference") == approval_reference
                and is_pull_request_reference(authorization.get("approval_reference"))
                and reference_matches_repository(
                    authorization.get("approval_reference"),
                    declared_repository_url,
                    kind="pull_request",
                )
                and authorization.get("input_fingerprint") == input_document.get("fingerprint")
            )
        else:
            authorization_checks.append(
                authorization.get("confirmed") is False
                and authorization.get("approving_authority") is None
                and authorization.get("approval_reference") is None
                and authorization.get("input_fingerprint") is None
            )
    inspection.metadata_matches = report_metadata_matches
    report_ci_references = [cast(str, document["ci_reference"]) for document in documents]
    inspection.ci_matches = all(ci_checks) and len(set(report_ci_references)) == 2
    inspection.distinct_run_instants = (
        len(run_instants) == 2
        and all(instant is not None for instant in run_instants)
        and len(set(run_instants)) == 2
    )
    inspection.repository_linked = (
        declared_repository_url is not None
        and all(value == declared_repository_url for value in report_repository_urls)
        and all(ci_checks)
        and reference_matches_repository(
            approval_reference,
            declared_repository_url,
            kind="pull_request",
        )
    )
    inspection.repository_url = declared_repository_url if inspection.repository_linked else None
    inspection.authorization_valid = (
        all(authorization_checks)
        and is_pull_request_reference(approval_reference)
        and isinstance(approving_owner, str)
    )
    inspection.commit_linked = len(commit_values) == 4 and len(set(commit_values)) == 1
    if inspection.commit_linked:
        inspection.source_commit_sha = commit_values[0]
        inspection.git_commit_exists = git_evidence.commit_exists(commit_values[0])
    scopes = {document.get("run_scope") for document in documents}
    inspection.scopes_valid = "synthetic_fixture" in scopes and bool(scopes & AUTHORIZED_RUN_SCOPES)

    pytorch = card.card.get("pytorch") if card is not None else None
    pytorch_mapping = cast(Mapping[str, Any], pytorch) if isinstance(pytorch, Mapping) else {}
    inspection.card_status_valid = pytorch_mapping.get("status") in {
        "loader_verified",
        "baseline_verified",
    }
    inspection.card_environment_matches = all(
        _card_environment_matches(document, pytorch_mapping) for document in documents
    )
    inspection.label_mapping_valid = _label_mapping_matches(documents, pytorch_mapping)
    card_artifact_paths = _card_pytorch_artifacts(pytorch_mapping)
    declared_artifacts = [cast(Mapping[str, Any], document["artifacts"]) for document in documents]
    inspection.card_artifacts_match = all(
        all(
            cast(Mapping[str, Any], declared[kind]).get("path") == card_artifact_paths.get(kind)
            for kind in ("dataset", "dataloader")
        )
        for declared in declared_artifacts
    )

    inspection.artifact_digests_match = False
    inspection.commit_artifact_digests_match = False
    if inspection.card_artifacts_match:
        artifact_snapshots: dict[str, ArtifactTextSnapshot] = {}
        artifacts_stable = True
        for kind in ("dataset", "dataloader"):
            artifact_path = card_artifact_paths[kind]
            path = inspect_artifact_path(
                artifact_path,
                expected_prefix=("examples", "pytorch", dataset_id),
                supported_suffixes=frozenset({".py"}),
            )
            if path.parts is None:
                artifacts_stable = False
                break
            artifact_snapshot = _read_stable_snapshot(
                read_text,
                path.parts,
                MAX_EXECUTION_ARTIFACT_BYTES,
            )
            if artifact_snapshot is None:
                artifacts_stable = False
                break
            artifact_snapshots[kind] = artifact_snapshot
        inspection.stable_files = inspection.stable_files and artifacts_stable
        if artifacts_stable:
            inspection.artifact_digests_match = all(
                cast(Mapping[str, Any], declared[kind]).get("sha256")
                == _sha256(artifact_snapshots[kind].content)
                for declared in declared_artifacts
                for kind in ("dataset", "dataloader")
            )
            if inspection.git_commit_exists and inspection.source_commit_sha is not None:
                committed_digests = {
                    kind: git_evidence.blob_sha256(
                        inspection.source_commit_sha,
                        card_artifact_paths[kind],
                        max_bytes=MAX_EXECUTION_ARTIFACT_BYTES,
                    )
                    for kind in ("dataset", "dataloader")
                }
                inspection.commit_artifact_digests_match = all(
                    committed_digests[kind] is not None
                    and cast(Mapping[str, Any], declared[kind]).get("sha256")
                    == committed_digests[kind]
                    for declared in declared_artifacts
                    for kind in ("dataset", "dataloader")
                )

    issues: list[str] = []
    if not report_metadata_matches:
        issues.append(
            "PyTorch run report SHA-256, dataset_id 또는 실행일이 ledger 선언과 일치하지 않습니다."
        )
    if not inspection.ci_matches:
        issues.append("PyTorch run report의 공개 CI URL이 ledger 선언과 일치하지 않습니다.")
    if not inspection.distinct_run_instants:
        issues.append("PyTorch run 두 건은 서로 다른 UTC 실행 instant여야 합니다.")
    if not inspection.repository_linked:
        issues.append("PyTorch 실행·CI·승인 PR이 같은 repository에 연결되지 않습니다.")
    if not inspection.scopes_valid:
        issues.append(
            "synthetic_fixture와 승인된 로컬 표본 또는 전체 데이터 실행이 모두 필요합니다."
        )
    if not inspection.authorization_valid:
        issues.append(
            "승인 run의 authority, PR 근거와 입력 fingerprint가 acceptance 승인과 다릅니다."
        )
    if not inspection.commit_linked:
        issues.append("두 run의 ledger와 report가 같은 source commit SHA를 가리키지 않습니다.")
    if not inspection.git_commit_exists:
        issues.append("source commit을 실제 로컬 Git commit object로 확인할 수 없습니다.")
    if not inspection.card_status_valid:
        issues.append(
            "현재 카드의 pytorch.status가 loader_verified 또는 baseline_verified가 아닙니다."
        )
    if not inspection.card_environment_matches:
        issues.append(
            "PyTorch run의 Python·PyTorch·CPU 환경이 카드 tested_environments와 다릅니다."
        )
    if not inspection.card_artifacts_match:
        issues.append(
            "실행 보고서의 Dataset/DataLoader 경로가 현재 카드 artifact와 일치하지 않습니다."
        )
    if not inspection.artifact_digests_match:
        issues.append("실행 보고서의 Dataset/DataLoader SHA-256이 현재 source와 일치하지 않습니다.")
    if not inspection.commit_artifact_digests_match:
        issues.append("실행 artifact SHA-256이 source commit의 Git blob과 일치하지 않습니다.")
    if not inspection.label_mapping_valid:
        issues.append("두 run의 label mapping이 카드 supported task 계약과 일치하지 않습니다.")
    return tuple(issues)


def _card_environment_matches(
    document: Mapping[str, Any],
    pytorch: Mapping[str, Any],
) -> bool:
    environments = pytorch.get("tested_environments")
    report_environment = document.get("environment")
    if not isinstance(environments, list) or not isinstance(report_environment, Mapping):
        return False
    expected = {
        "python": report_environment.get("python_version"),
        "pytorch": report_environment.get("pytorch_version"),
        "device": document.get("device"),
    }
    return any(
        isinstance(environment, Mapping)
        and all(environment.get(key) == value for key, value in expected.items())
        for environment in environments
    )


def _label_mapping_matches(
    documents: Sequence[Mapping[str, Any]],
    pytorch: Mapping[str, Any],
) -> bool:
    if len(documents) != 2:
        return False
    mappings = [document.get("label_mapping") for document in documents]
    if not all(isinstance(mapping, Mapping) for mapping in mappings):
        return False
    canonical_mappings = [
        json.dumps(mapping, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        for mapping in mappings
    ]
    first_mapping = cast(Mapping[str, Any], mappings[0])
    tasks = first_mapping.get("tasks")
    supported_tasks = pytorch.get("supported_tasks")
    if not isinstance(tasks, list) or not isinstance(supported_tasks, list):
        return False
    report_tasks = {
        task.get("task")
        for task in tasks
        if isinstance(task, Mapping) and isinstance(task.get("task"), str)
    }
    return (
        len(set(canonical_mappings)) == 1
        and len(report_tasks) == len(tasks)
        and report_tasks == set(supported_tasks)
    )


def _profile_card_uris(card: AuditableCard | None) -> set[str]:
    if card is None:
        return set()
    review = card.card.get("review")
    evidence = review.get("evidence") if isinstance(review, Mapping) else None
    if not isinstance(evidence, list):
        return set()
    return {
        cast(str, item["uri"])
        for item in evidence
        if isinstance(item, Mapping)
        and item.get("type") == "local_profile"
        and isinstance(item.get("uri"), str)
    }


def _card_pytorch_artifacts(pytorch: Mapping[str, Any]) -> dict[str, str]:
    artifacts = pytorch.get("artifacts")
    if not isinstance(artifacts, list):
        return {}
    result: dict[str, str] = {}
    for item in artifacts:
        if not isinstance(item, Mapping):
            continue
        kind = item.get("kind")
        path = item.get("path")
        if kind in {"dataset", "dataloader"} and isinstance(path, str):
            normalized_kind = cast(str, kind)
            if normalized_kind in result:
                return {}
            result[normalized_kind] = path
    return result


def _read_stable_snapshot(
    read_text: ArtifactTextReader,
    parts: tuple[str, ...],
    max_bytes: int,
) -> ArtifactTextSnapshot | None:
    first = read_text(parts, max_bytes)
    if first is None:
        return None
    second = read_text(parts, max_bytes)
    if second is None or (
        first.identity,
        first.state,
        first.content,
    ) != (
        second.identity,
        second.state,
        second.content,
    ):
        return None
    return second


def _sha256(content: str) -> str:
    return f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


def _profile_aggregate_sha256(report: Mapping[str, Any]) -> str:
    aggregate = {
        key: value for key, value in report.items() if key not in PROFILE_AGGREGATE_METADATA_FIELDS
    }
    canonical = json.dumps(
        aggregate,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return _sha256(canonical)


def _canonical_profile_command(report: Mapping[str, Any]) -> str | None:
    """보고서 값만으로 허용된 profile 명령의 단일 문자열을 생성한다."""

    try:
        input_path = report["input_path"]
        dataset_id = report["dataset_id"]
        sampling = report["sampling"]
        limits = report["limits"]
        if (
            not isinstance(input_path, str)
            or not isinstance(dataset_id, str)
            or not isinstance(sampling, Mapping)
            or not isinstance(limits, Mapping)
            or not _safe_profile_input_path(input_path)
            or sampling["requested_size"] != limits["sample_size"]
        ):
            return None
        arguments = [
            "kodfc",
            "profile",
            "--allowed-root",
            ".",
            "--output-format",
            "json",
            "--sample-size",
            str(sampling["requested_size"]),
            "--seed",
            str(sampling["seed"]),
            "--max-files",
            str(limits["max_files"]),
            "--max-total-bytes",
            str(limits["max_total_bytes"]),
            "--max-file-bytes",
            str(limits["max_file_bytes"]),
            "--max-records",
            str(limits["max_records"]),
            "--max-label-values",
            str(limits["max_label_values"]),
            "--max-columns",
            str(limits["max_columns"]),
            "--max-column-name-length",
            str(limits["max_column_name_length"]),
        ]
        label_column = report["label_column"]
        if label_column is not None:
            if not isinstance(label_column, str):
                return None
            arguments.append(f"--label-column={label_column}")
        if report["label_value_mode"] == "plain":
            arguments.append("--include-label-values")
        if report["column_name_mode"] == "plain":
            arguments.append("--include-column-names")
        if report["has_header"] is False:
            arguments.append("--no-header")
        arguments.extend(("--dataset-id", dataset_id, "--", input_path))
        return shlex.join(arguments)
    except (KeyError, TypeError, ValueError):
        return None


def _safe_profile_input_path(value: str) -> bool:
    if not value or len(value) > 4096 or "\\" in value:
        return False
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return False
    if ABSOLUTE_WINDOWS_PATH.match(value) is not None:
        return False
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and path.parts not in {(), (".",)}
        and ".." not in path.parts
        and path.as_posix() == value
    )


def _boolean_check(
    code: str,
    passed: bool,
    passed_message: str,
    failed_message: str,
) -> AcceptanceCheck:
    return AcceptanceCheck(
        code=code,
        status="passed" if passed else "failed",
        message=passed_message if passed else failed_message,
    )


def _manual_check(
    code: str,
    verified: bool,
    passed_message: str,
    missing_message: str,
) -> AcceptanceCheck:
    return AcceptanceCheck(
        code=code,
        status="passed" if verified else "not_verifiable",
        message=passed_message if verified else missing_message,
    )
