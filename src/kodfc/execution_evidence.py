"""사람 승인된 profile 재현성과 PyTorch CPU 실행 증거를 교차 검증한다."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final, cast

from kodfc.acceptance import (
    AcceptanceCategoryReport,
    AcceptanceCheck,
    AcceptanceDecision,
)
from kodfc.acceptance_records import AcceptanceRecordRegistry
from kodfc.artifact_audit import ArtifactAuditReport, ArtifactTextSnapshot, AuditableCard
from kodfc.artifact_paths import inspect_artifact_path
from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import validate_public_url
from kodfc.validation import (
    MAX_PROFILE_REPORT_BYTES,
    MAX_PYTORCH_RUN_REPORT_BYTES,
    parse_and_validate_profile_content,
    parse_and_validate_pytorch_run_report_content,
)

type ArtifactTextReader = Callable[[tuple[str, ...], int], ArtifactTextSnapshot | None]
SHA256_PATTERN: Final[re.Pattern[str]] = re.compile(r"^sha256:[a-f0-9]{64}$")
ABSOLUTE_WINDOWS_PATH: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z]:[/\\]")
PROFILE_TARGET_COUNT = 3
PYTORCH_TARGET_COUNT = 2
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
    pytorch_execution: AcceptanceCategoryReport
    final_profile_cards: FinalGoalIntersection
    final_pytorch_cpu_examples: FinalGoalIntersection

    def as_dict(self) -> dict[str, object]:
        """Repository audit에 포함할 결정적 JSON 형태를 반환한다."""

        return {
            "profile_execution": self.profile_execution.as_dict(),
            "pytorch_execution": self.pytorch_execution.as_dict(),
            "final_goal_intersections": {
                "profile_cards": self.final_profile_cards.as_dict(),
                "pytorch_cpu_examples": self.final_pytorch_cpu_examples.as_dict(),
            },
        }


@dataclass(slots=True)
class _ProfileInspection:
    two_runs: bool = False
    safe_reports: bool = False
    stable_files: bool = False
    schema_valid: bool = False
    metadata_matches: bool = False
    same_input: bool = False
    same_aggregate: bool = False
    card_linked: bool = False


@dataclass(slots=True)
class _PytorchInspection:
    two_runs: bool = False
    safe_reports: bool = False
    stable_files: bool = False
    schema_valid: bool = False
    metadata_matches: bool = False
    scopes_valid: bool = False
    ci_matches: bool = False
    card_status_valid: bool = False
    card_artifacts_match: bool = False
    artifact_digests_match: bool = False


def audit_execution_evidence(
    cards: Sequence[AuditableCard],
    *,
    records: AcceptanceRecordRegistry,
    artifacts: ArtifactAuditReport,
    fitness_cards: AcceptanceCategoryReport,
    read_text: ArtifactTextReader,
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

    profile_decisions = tuple(
        _assess_profile_execution(
            dataset_id,
            card=card_index.get(dataset_id),
            records=records,
            static_accepted=dataset_id in profile_static_ids,
            read_text=read_text,
        )
        for dataset_id in records.dataset_ids_for_scope("profile_execution")
    )
    pytorch_decisions = tuple(
        _assess_pytorch_execution(
            dataset_id,
            card=card_index.get(dataset_id),
            records=records,
            static_accepted=dataset_id in pytorch_static_ids,
            read_text=read_text,
        )
        for dataset_id in records.dataset_ids_for_scope("pytorch_execution")
    )
    profile_report = AcceptanceCategoryReport.from_decisions(profile_decisions)
    pytorch_report = AcceptanceCategoryReport.from_decisions(pytorch_decisions)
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
        pytorch_execution=pytorch_report,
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
) -> AcceptanceDecision:
    inspection = _ProfileInspection()

    def verify(record: Mapping[str, Any]) -> Sequence[str]:
        return _inspect_profile_record(
            record,
            card=card,
            inspection=inspection,
            read_text=read_text,
        )

    approval_verified = records.execution_verified(
        dataset_id,
        "profile_execution",
        verify,
    )
    checks = (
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
            "실행 보고서 중 하나가 현재 카드의 local_profile 근거에 연결되어 있습니다.",
            "실행 보고서가 현재 카드 근거와 연결되지 않았습니다.",
        ),
        _boolean_check(
            "PROFILE_EXECUTION_STATIC_ARTIFACT",
            static_accepted,
            "연결된 profile artifact의 정적 감사를 통과했습니다.",
            "연결된 profile artifact의 정적 감사를 통과하지 못했습니다.",
        ),
    )
    return AcceptanceDecision(item_id=dataset_id, checks=checks)


def _inspect_profile_record(
    record: Mapping[str, Any],
    *,
    card: AuditableCard | None,
    inspection: _ProfileInspection,
    read_text: ArtifactTextReader,
) -> tuple[str, ...]:
    dataset_id = cast(str, record["dataset_id"])
    assertions = cast(Mapping[str, Any], record["assertions"])
    runs = cast(Sequence[Mapping[str, Any]], assertions["runs"])
    reviewed_at = date.fromisoformat(cast(str, assertions["reviewed_at"]))
    inspection.two_runs = (
        len(runs) == 2
        and len({cast(str, run["report_path"]) for run in runs}) == 2
        and len({cast(str, run["executed_at"]) for run in runs}) == 2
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

    documents: list[Mapping[str, Any]] = []
    for snapshot in snapshots:
        assert snapshot is not None
        document, validation = parse_and_validate_profile_content(snapshot.content, suffix=".json")
        if not validation.is_valid or not isinstance(document, Mapping):
            break
        documents.append(cast(Mapping[str, Any], document))
    inspection.schema_valid = len(documents) == 2
    if not inspection.schema_valid:
        return ("profile run report가 profile-report 스키마 또는 불변식과 일치하지 않습니다.",)

    metadata_matches = True
    for run, snapshot, document in zip(runs, snapshots, documents, strict=True):
        assert snapshot is not None
        executed_at = datetime.fromisoformat(cast(str, run["executed_at"]).replace("Z", "+00:00"))
        metadata_matches = metadata_matches and all(
            (
                cast(str, run["report_sha256"]) == _sha256(snapshot.content),
                run["command"] == document.get("reproduction_command"),
                run["environment"] == document.get("execution_environment"),
                run["input_fingerprint"] == document.get("input_fingerprint"),
                document.get("dataset_id") == dataset_id,
                document.get("column_name_mode") == "sha256",
                document.get("label_value_mode") == "sha256",
                executed_at.date() <= reviewed_at,
                _safe_reproduction_command(cast(str, run["command"])),
            )
        )
    inspection.metadata_matches = metadata_matches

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
    inspection.card_linked = any(cast(str, run["report_path"]) in card_uris for run in runs)

    issues: list[str] = []
    if not inspection.metadata_matches:
        issues.append(
            "profile run 선언의 명령·환경·날짜·fingerprint·보고서 해시가 실제 보고서와 다릅니다."
        )
    if not inspection.same_input:
        issues.append("profile run 두 건의 input_fingerprint가 같지 않습니다.")
    if not inspection.same_aggregate:
        issues.append("profile run 두 건의 집계 결과 또는 aggregate_sha256이 같지 않습니다.")
    if not inspection.card_linked:
        issues.append(
            "profile run report가 현재 카드의 local_profile evidence에 연결되지 않았습니다."
        )
    return tuple(issues)


def _assess_pytorch_execution(
    dataset_id: str,
    *,
    card: AuditableCard | None,
    records: AcceptanceRecordRegistry,
    static_accepted: bool,
    read_text: ArtifactTextReader,
) -> AcceptanceDecision:
    inspection = _PytorchInspection()

    def verify(record: Mapping[str, Any]) -> Sequence[str]:
        return _inspect_pytorch_record(
            record,
            card=card,
            inspection=inspection,
            read_text=read_text,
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
            "PYTORCH_EXECUTION_CI",
            inspection.ci_matches,
            "공개 CI 근거와 실행 보고서를 대조했습니다.",
            "CI URL 선언이 보고서와 일치하지 않거나 안전한 공개 URL이 아닙니다.",
        ),
        _boolean_check(
            "PYTORCH_EXECUTION_CARD_STATUS",
            inspection.card_status_valid,
            "현재 카드가 loader_verified 또는 baseline_verified 상태입니다.",
            "현재 카드가 검증된 loader 상태가 아닙니다.",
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
            "PYTORCH_EXECUTION_STATIC_ARTIFACT",
            static_accepted,
            "PyTorch artifact의 정적 감사를 통과했습니다.",
            "PyTorch artifact의 정적 감사를 통과하지 못했습니다.",
        ),
    )
    return AcceptanceDecision(item_id=dataset_id, checks=checks)


def _inspect_pytorch_record(
    record: Mapping[str, Any],
    *,
    card: AuditableCard | None,
    inspection: _PytorchInspection,
    read_text: ArtifactTextReader,
) -> tuple[str, ...]:
    dataset_id = cast(str, record["dataset_id"])
    assertions = cast(Mapping[str, Any], record["assertions"])
    runs = cast(Sequence[Mapping[str, Any]], assertions["runs"])
    reviewed_at = date.fromisoformat(cast(str, assertions["reviewed_at"]))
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

    documents: list[Mapping[str, Any]] = []
    for snapshot in snapshots:
        assert snapshot is not None
        document, validation = parse_and_validate_pytorch_run_report_content(snapshot.content)
        if not validation.is_valid or not isinstance(document, Mapping):
            break
        documents.append(cast(Mapping[str, Any], document))
    inspection.schema_valid = len(documents) == 2
    if not inspection.schema_valid:
        return ("PyTorch run report가 스키마 또는 교차 불변식과 일치하지 않습니다.",)

    report_metadata_matches = True
    ci_checks: list[bool] = []
    for run, snapshot, document in zip(runs, snapshots, documents, strict=True):
        assert snapshot is not None
        executed_at = datetime.fromisoformat(
            cast(str, document["executed_at"]).replace("Z", "+00:00")
        )
        ci_reference = cast(str, run["ci_reference"])
        try:
            validate_public_url(ci_reference, field="ci_reference")
            ci_valid = True
        except NormalizationError:
            ci_valid = False
        report_metadata_matches = report_metadata_matches and all(
            (
                cast(str, run["report_sha256"]) == _sha256(snapshot.content),
                document.get("dataset_id") == dataset_id,
                executed_at.date() <= reviewed_at,
            )
        )
        ci_checks.append(ci_valid and ci_reference == document.get("ci_reference"))
    inspection.metadata_matches = report_metadata_matches
    inspection.ci_matches = all(ci_checks)
    scopes = {document.get("run_scope") for document in documents}
    inspection.scopes_valid = "synthetic_fixture" in scopes and bool(scopes & AUTHORIZED_RUN_SCOPES)

    pytorch = card.card.get("pytorch") if card is not None else None
    pytorch_mapping = cast(Mapping[str, Any], pytorch) if isinstance(pytorch, Mapping) else {}
    inspection.card_status_valid = pytorch_mapping.get("status") in {
        "loader_verified",
        "baseline_verified",
    }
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
            snapshot = _read_stable_snapshot(
                read_text,
                path.parts,
                MAX_EXECUTION_ARTIFACT_BYTES,
            )
            if snapshot is None:
                artifacts_stable = False
                break
            artifact_snapshots[kind] = snapshot
        inspection.stable_files = inspection.stable_files and artifacts_stable
        if artifacts_stable:
            inspection.artifact_digests_match = all(
                cast(Mapping[str, Any], declared[kind]).get("sha256")
                == _sha256(artifact_snapshots[kind].content)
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
    if not inspection.scopes_valid:
        issues.append(
            "synthetic_fixture와 승인된 로컬 표본 또는 전체 데이터 실행이 모두 필요합니다."
        )
    if not inspection.card_status_valid:
        issues.append(
            "현재 카드의 pytorch.status가 loader_verified 또는 baseline_verified가 아닙니다."
        )
    if not inspection.card_artifacts_match:
        issues.append(
            "실행 보고서의 Dataset/DataLoader 경로가 현재 카드 artifact와 일치하지 않습니다."
        )
    if not inspection.artifact_digests_match:
        issues.append("실행 보고서의 Dataset/DataLoader SHA-256이 현재 source와 일치하지 않습니다.")
    return tuple(issues)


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


def _safe_reproduction_command(command: str) -> bool:
    if any(character in command for character in ("\n", "\r", "\x00", "$", "`")):
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    if tokens[:2] != ["kodfc", "profile"]:
        return False
    return all(
        not token.startswith(("/", "~", "file://"))
        and ABSOLUTE_WINDOWS_PATH.match(token) is None
        and "\\" not in token
        for token in tokens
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
