"""저장소에 연결된 profile·PyTorch artifact의 정적 acceptance 판정."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Literal, cast

from kodfc.acceptance import (
    ELIGIBLE_CARD_STATUSES,
    AcceptanceCategoryReport,
    AcceptanceCheck,
    AcceptanceDecision,
)
from kodfc.validation import MAX_PROFILE_REPORT_BYTES, parse_and_validate_profile_content

type CheckStatus = Literal["passed", "failed", "not_verifiable"]
type ArtifactTextReader = Callable[[tuple[str, ...], int], ArtifactTextSnapshot | None]
type ArtifactFileInspector = Callable[[tuple[str, ...]], ArtifactFileSnapshot | None]

PROFILE_REVIEW_LEVELS = frozenset({"local_profile", "baseline"})
PYTORCH_VERIFIED_STATUSES = frozenset({"loader_verified", "baseline_verified"})
PROFILE_SUFFIXES = frozenset({".json", ".yaml", ".yml"})
MAX_PROFILE_REPORT_REFERENCES = 16
MAX_PYTORCH_ARTIFACT_REFERENCES = 32
PYTORCH_SUFFIXES = {
    "dataset": frozenset({".py"}),
    "dataloader": frozenset({".py"}),
    "notebook": frozenset({".ipynb"}),
    "baseline": frozenset({".py", ".ipynb"}),
    "report": frozenset({".json", ".yaml", ".yml", ".md"}),
    "other": frozenset({".py", ".ipynb", ".json", ".yaml", ".yml", ".md", ".txt"}),
}
MAX_ARTIFACT_PATH_LENGTH = 4_096
MAX_ARTIFACT_PATH_DEPTH = 16
_PATH_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True, slots=True)
class ArtifactTextSnapshot:
    """고정 루트 FD에서 읽은 텍스트와 파일 시스템 식별자."""

    content: str
    identity: tuple[int, int]
    state: tuple[int, int, int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class ArtifactFileSnapshot:
    """내용을 읽지 않고 확인한 일반 파일의 파일 시스템 식별자."""

    identity: tuple[int, int]
    state: tuple[int, int, int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class AuditableCard:
    """구조 검증과 함께 artifact 판정에 전달되는 카드 스냅샷."""

    dataset_id: str
    card: Mapping[str, Any]
    repository_integrity: bool
    card_path_parts: tuple[str, ...]
    snapshot_identity: tuple[int, int]
    snapshot_state: tuple[int, int, int, int, int] | None = None


@dataclass(frozen=True, slots=True)
class ArtifactSnapshotIntegrityReport:
    """artifact 검사 경계에서 다시 확인한 카드 파일 스냅샷 상태."""

    checked_card_count: int
    unstable_card_ids: tuple[str, ...]

    @property
    def is_valid(self) -> bool:
        """검사 중 교체되거나 변경된 카드가 없으면 ``True``이다."""

        return not self.unstable_card_ids

    def as_dict(self) -> dict[str, object]:
        """경로를 노출하지 않는 결정적 무결성 결과를 반환한다."""

        return {
            "checked_card_count": self.checked_card_count,
            "issue_count": len(self.unstable_card_ids),
            "is_valid": self.is_valid,
            "unstable_card_ids": list(self.unstable_card_ids),
            "issues": [
                {
                    "location": f"{dataset_id}.card_path",
                    "message": "artifact 검사 중 카드 파일 스냅샷이 변경되었습니다.",
                }
                for dataset_id in self.unstable_card_ids
            ],
        }


@dataclass(frozen=True, slots=True)
class ArtifactAuditReport:
    """프로파일 보고서와 PyTorch artifact의 결정적 acceptance 집계."""

    profile_reports: AcceptanceCategoryReport
    pytorch_artifacts: AcceptanceCategoryReport
    snapshot_integrity: ArtifactSnapshotIntegrityReport

    @property
    def is_valid(self) -> bool:
        """artifact 검사가 사용한 카드 스냅샷이 끝까지 안정적이면 ``True``이다."""

        return self.snapshot_integrity.is_valid

    def as_dict(self) -> dict[str, object]:
        """Repository audit JSON에 합칠 수 있는 직렬화 형태를 반환한다."""

        return {
            "snapshot_integrity": self.snapshot_integrity.as_dict(),
            "profile_reports": self.profile_reports.as_dict(),
            "pytorch_artifacts": self.pytorch_artifacts.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class _PathInspection:
    expected_root: bool
    supported_suffix: bool
    canonical_path: str | None
    parts: tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class _ProfileEvidenceInspection:
    path_status: CheckStatus
    suffix_status: CheckStatus
    file_status: CheckStatus
    schema_status: CheckStatus
    dataset_status: CheckStatus
    environment_status: CheckStatus
    redaction_status: CheckStatus
    canonical_path: str | None
    identity: tuple[int, int] | None
    input_fingerprint: str | None


@dataclass(frozen=True, slots=True)
class _ProfileCandidate:
    card: AuditableCard
    review_status_eligible: bool
    review_level_eligible: bool
    evidence_count: int
    reference_limit_passed: bool
    evidence: tuple[_ProfileEvidenceInspection, ...]


@dataclass(frozen=True, slots=True)
class _PytorchArtifactInspection:
    kind: str | None
    path_status: CheckStatus
    suffix_status: CheckStatus
    file_status: CheckStatus
    canonical_path: str | None
    identity: tuple[int, int] | None


@dataclass(frozen=True, slots=True)
class _PytorchCandidate:
    card: AuditableCard
    status: str | None
    cpu_environment_declared: bool
    artifact_count: int
    reference_limit_passed: bool
    artifacts: tuple[_PytorchArtifactInspection, ...]


def audit_card_artifacts(
    cards: Sequence[AuditableCard],
    *,
    read_text: ArtifactTextReader,
    inspect_file: ArtifactFileInspector,
) -> ArtifactAuditReport:
    """카드가 주장하는 artifact만 읽기 전용·비실행 방식으로 판정한다.

    콜백 구현은 저장소 루트에 고정된 디렉터리 descriptor를 사용해야 한다. 이 함수는
    안전한 경로와 suffix를 먼저 확인하고, Python artifact는 내용조차 읽지 않는다.
    """

    ordered_cards = sorted(cards, key=lambda item: item.dataset_id)
    text_cache: dict[tuple[tuple[str, ...], int], ArtifactTextSnapshot | None] = {}
    file_cache: dict[tuple[str, ...], ArtifactFileSnapshot | None] = {}

    def cached_read_text(parts: tuple[str, ...], max_bytes: int) -> ArtifactTextSnapshot | None:
        key = (parts, max_bytes)
        if key not in text_cache:
            text_cache[key] = read_text(parts, max_bytes)
        return text_cache[key]

    def cached_inspect_file(parts: tuple[str, ...]) -> ArtifactFileSnapshot | None:
        if parts not in file_cache:
            file_cache[parts] = inspect_file(parts)
        return file_cache[parts]

    profile_candidate_items: list[_ProfileCandidate] = []
    pytorch_candidate_items: list[_PytorchCandidate] = []
    for card in ordered_cards:
        profile_candidate = _inspect_profile_candidate(card, read_text=cached_read_text)
        if profile_candidate is not None:
            profile_candidate_items.append(profile_candidate)
        pytorch_candidate = _inspect_pytorch_candidate(card, inspect_file=cached_inspect_file)
        if pytorch_candidate is not None:
            pytorch_candidate_items.append(pytorch_candidate)
    profile_candidates = tuple(profile_candidate_items)
    pytorch_candidates = tuple(pytorch_candidate_items)

    profile_path_counts = Counter(
        evidence.canonical_path
        for candidate in profile_candidates
        for evidence in candidate.evidence
        if evidence.canonical_path is not None
    )
    profile_identity_counts = Counter(
        evidence.identity
        for candidate in profile_candidates
        for evidence in candidate.evidence
        if evidence.identity is not None
    )
    profile_fingerprint_counts = Counter(
        evidence.input_fingerprint
        for candidate in profile_candidates
        for evidence in candidate.evidence
        if evidence.input_fingerprint is not None
    )
    pytorch_path_counts = Counter(
        artifact.canonical_path
        for candidate in pytorch_candidates
        for artifact in candidate.artifacts
        if artifact.canonical_path is not None
    )
    pytorch_identity_counts = Counter(
        artifact.identity
        for candidate in pytorch_candidates
        for artifact in candidate.artifacts
        if artifact.identity is not None
    )
    card_snapshot_stability = {
        card.dataset_id: (
            (current := inspect_file(card.card_path_parts)) is not None
            and current.identity == card.snapshot_identity
            and current.state == card.snapshot_state
        )
        for card in ordered_cards
    }
    snapshot_integrity = ArtifactSnapshotIntegrityReport(
        checked_card_count=len(ordered_cards),
        unstable_card_ids=tuple(
            dataset_id
            for dataset_id, stable in sorted(card_snapshot_stability.items())
            if not stable
        ),
    )

    profile_decisions = [
        _profile_decision(
            candidate,
            path_counts=profile_path_counts,
            identity_counts=profile_identity_counts,
            fingerprint_counts=profile_fingerprint_counts,
            card_snapshot_stable=card_snapshot_stability[candidate.card.dataset_id],
        )
        for candidate in profile_candidates
    ]
    pytorch_decisions = [
        _pytorch_decision(
            candidate,
            path_counts=pytorch_path_counts,
            identity_counts=pytorch_identity_counts,
            card_snapshot_stable=card_snapshot_stability[candidate.card.dataset_id],
        )
        for candidate in pytorch_candidates
    ]
    return ArtifactAuditReport(
        profile_reports=AcceptanceCategoryReport.from_decisions(profile_decisions),
        pytorch_artifacts=AcceptanceCategoryReport.from_decisions(pytorch_decisions),
        snapshot_integrity=snapshot_integrity,
    )


def _inspect_profile_candidate(
    card_snapshot: AuditableCard,
    *,
    read_text: ArtifactTextReader,
) -> _ProfileCandidate | None:
    card = card_snapshot.card
    review = card.get("review")
    review_mapping = cast(Mapping[str, Any], review) if isinstance(review, Mapping) else {}
    review_status_eligible = review_mapping.get("status") in ELIGIBLE_CARD_STATUSES
    review_level_eligible = review_mapping.get("level") in PROFILE_REVIEW_LEVELS
    evidence_value = review_mapping.get("evidence")
    evidence_items = evidence_value if isinstance(evidence_value, list) else []
    local_profile_evidence = tuple(
        cast(Mapping[str, Any], item)
        for item in evidence_items
        if isinstance(item, Mapping) and item.get("type") == "local_profile"
    )
    if not review_level_eligible and not local_profile_evidence:
        return None

    expected_prefix = ("reports", "profiles", card_snapshot.dataset_id)
    reference_limit_passed = len(local_profile_evidence) <= MAX_PROFILE_REPORT_REFERENCES
    inspected = (
        tuple(
            _inspect_profile_evidence(
                evidence,
                dataset_id=card_snapshot.dataset_id,
                expected_prefix=expected_prefix,
                read_text=read_text,
            )
            for evidence in local_profile_evidence
        )
        if reference_limit_passed
        else ()
    )
    return _ProfileCandidate(
        card=card_snapshot,
        review_status_eligible=review_status_eligible,
        review_level_eligible=review_level_eligible,
        evidence_count=len(local_profile_evidence),
        reference_limit_passed=reference_limit_passed,
        evidence=inspected,
    )


def _inspect_profile_evidence(
    evidence: Mapping[str, Any],
    *,
    dataset_id: str,
    expected_prefix: tuple[str, ...],
    read_text: ArtifactTextReader,
) -> _ProfileEvidenceInspection:
    path = _inspect_path(
        evidence.get("uri"),
        expected_prefix=expected_prefix,
        supported_suffixes=PROFILE_SUFFIXES,
    )
    if not path.expected_root or path.parts is None:
        return _ProfileEvidenceInspection(
            path_status="failed",
            suffix_status="not_verifiable",
            file_status="not_verifiable",
            schema_status="not_verifiable",
            dataset_status="not_verifiable",
            environment_status="not_verifiable",
            redaction_status="not_verifiable",
            canonical_path=path.canonical_path,
            identity=None,
            input_fingerprint=None,
        )
    if not path.supported_suffix:
        return _ProfileEvidenceInspection(
            path_status="passed",
            suffix_status="failed",
            file_status="not_verifiable",
            schema_status="not_verifiable",
            dataset_status="not_verifiable",
            environment_status="not_verifiable",
            redaction_status="not_verifiable",
            canonical_path=path.canonical_path,
            identity=None,
            input_fingerprint=None,
        )

    snapshot = read_text(path.parts, MAX_PROFILE_REPORT_BYTES)
    if snapshot is None:
        return _ProfileEvidenceInspection(
            path_status="passed",
            suffix_status="passed",
            file_status="failed",
            schema_status="not_verifiable",
            dataset_status="not_verifiable",
            environment_status="not_verifiable",
            redaction_status="not_verifiable",
            canonical_path=path.canonical_path,
            identity=None,
            input_fingerprint=None,
        )

    suffix = PurePosixPath(path.parts[-1]).suffix.casefold()
    document, validation = parse_and_validate_profile_content(snapshot.content, suffix=suffix)
    if not validation.is_valid or not isinstance(document, Mapping):
        return _ProfileEvidenceInspection(
            path_status="passed",
            suffix_status="passed",
            file_status="passed",
            schema_status="failed",
            dataset_status="not_verifiable",
            environment_status="not_verifiable",
            redaction_status="not_verifiable",
            canonical_path=path.canonical_path,
            identity=snapshot.identity,
            input_fingerprint=None,
        )

    return _ProfileEvidenceInspection(
        path_status="passed",
        suffix_status="passed",
        file_status="passed",
        schema_status="passed",
        dataset_status="passed" if document.get("dataset_id") == dataset_id else "failed",
        environment_status=(
            "passed" if isinstance(document.get("execution_environment"), Mapping) else "failed"
        ),
        redaction_status=(
            "passed"
            if document.get("column_name_mode") == "sha256"
            and document.get("label_value_mode") == "sha256"
            else "failed"
        ),
        canonical_path=path.canonical_path,
        identity=snapshot.identity,
        input_fingerprint=(
            cast(str, document["input_fingerprint"])
            if isinstance(document.get("input_fingerprint"), str)
            else None
        ),
    )


def _inspect_pytorch_candidate(
    card_snapshot: AuditableCard,
    *,
    inspect_file: ArtifactFileInspector,
) -> _PytorchCandidate | None:
    pytorch = card_snapshot.card.get("pytorch")
    pytorch_mapping = cast(Mapping[str, Any], pytorch) if isinstance(pytorch, Mapping) else {}
    status_value = pytorch_mapping.get("status")
    status = status_value if isinstance(status_value, str) else None
    if status not in PYTORCH_VERIFIED_STATUSES:
        return None

    environments_value = pytorch_mapping.get("tested_environments")
    environments = environments_value if isinstance(environments_value, list) else []
    cpu_environment_declared = any(
        isinstance(environment, Mapping) and environment.get("device") == "cpu"
        for environment in environments
    )
    artifacts_value = pytorch_mapping.get("artifacts")
    artifacts = artifacts_value if isinstance(artifacts_value, list) else []
    expected_prefix = ("examples", "pytorch", card_snapshot.dataset_id)
    reference_limit_passed = len(artifacts) <= MAX_PYTORCH_ARTIFACT_REFERENCES
    inspected = (
        tuple(
            _inspect_pytorch_artifact(
                cast(Mapping[str, Any], artifact),
                expected_prefix=expected_prefix,
                inspect_file=inspect_file,
            )
            for artifact in artifacts
            if isinstance(artifact, Mapping)
        )
        if reference_limit_passed
        else ()
    )
    return _PytorchCandidate(
        card=card_snapshot,
        status=status,
        cpu_environment_declared=cpu_environment_declared,
        artifact_count=len(artifacts),
        reference_limit_passed=reference_limit_passed,
        artifacts=inspected,
    )


def _inspect_pytorch_artifact(
    artifact: Mapping[str, Any],
    *,
    expected_prefix: tuple[str, ...],
    inspect_file: ArtifactFileInspector,
) -> _PytorchArtifactInspection:
    kind_value = artifact.get("kind")
    kind = kind_value if isinstance(kind_value, str) else None
    supported_suffixes = PYTORCH_SUFFIXES.get(kind or "", frozenset())
    path = _inspect_path(
        artifact.get("path"),
        expected_prefix=expected_prefix,
        supported_suffixes=supported_suffixes,
    )
    if not path.expected_root or path.parts is None:
        return _PytorchArtifactInspection(
            kind=kind,
            path_status="failed",
            suffix_status="not_verifiable",
            file_status="not_verifiable",
            canonical_path=path.canonical_path,
            identity=None,
        )
    if not path.supported_suffix:
        return _PytorchArtifactInspection(
            kind=kind,
            path_status="passed",
            suffix_status="failed",
            file_status="not_verifiable",
            canonical_path=path.canonical_path,
            identity=None,
        )
    snapshot = inspect_file(path.parts)
    return _PytorchArtifactInspection(
        kind=kind,
        path_status="passed",
        suffix_status="passed",
        file_status="passed" if snapshot is not None else "failed",
        canonical_path=path.canonical_path,
        identity=snapshot.identity if snapshot is not None else None,
    )


def _profile_decision(
    candidate: _ProfileCandidate,
    *,
    path_counts: Counter[str],
    identity_counts: Counter[tuple[int, int]],
    fingerprint_counts: Counter[str],
    card_snapshot_stable: bool,
) -> AcceptanceDecision:
    evidence = candidate.evidence
    uniqueness = _uniqueness_status(
        paths=tuple(item.canonical_path for item in evidence),
        identities=tuple(item.identity for item in evidence),
        path_counts=path_counts,
        identity_counts=identity_counts,
        fingerprints=tuple(item.input_fingerprint for item in evidence),
        fingerprint_counts=fingerprint_counts,
    )
    checks = (
        _check(
            "PROFILE_CARD_REPOSITORY_INTEGRITY",
            "passed" if candidate.card.repository_integrity else "failed",
            "카드 구조와 카탈로그 연결 검증을 통과했습니다.",
            "카드 구조 또는 카탈로그 연결 무결성 문제가 있습니다.",
        ),
        _check(
            "PROFILE_CARD_SNAPSHOT_STABILITY",
            "passed" if card_snapshot_stable else "failed",
            "artifact 검사 후 카드 경로가 같은 파일 스냅샷을 가리킵니다.",
            "artifact 검사 중 카드 경로의 파일 스냅샷이 변경되었습니다.",
        ),
        _check(
            "PROFILE_REVIEW_STATUS",
            "passed" if candidate.review_status_eligible else "failed",
            "review.status가 in_review 또는 published입니다.",
            "review.status가 in_review 또는 published가 아니어서 artifact 수량에서 제외합니다.",
        ),
        _check(
            "PROFILE_REVIEW_LEVEL",
            "passed" if candidate.review_level_eligible else "failed",
            "review.level이 local_profile 또는 baseline입니다.",
            "review.level이 실제 로컬 분석 범위를 나타내지 않습니다.",
        ),
        _check(
            "PROFILE_EVIDENCE_PRESENT",
            "passed" if candidate.evidence_count else "failed",
            "local_profile evidence가 연결되어 있습니다.",
            "local_profile evidence가 없어 저장소 보고서를 확인할 수 없습니다.",
        ),
        _check(
            "PROFILE_EVIDENCE_LIMIT",
            "passed" if candidate.reference_limit_passed else "failed",
            f"local_profile evidence 수가 {MAX_PROFILE_REPORT_REFERENCES}개 이하입니다.",
            f"local_profile evidence 수가 {MAX_PROFILE_REPORT_REFERENCES}개 한도를 초과합니다.",
        ),
        _aggregate_check(
            "PROFILE_REPORT_PATH",
            tuple(item.path_status for item in evidence),
            "모든 보고서가 해당 dataset_id의 reports/profiles 아래 안전한 상대경로입니다.",
            "하나 이상의 보고서 경로가 허용된 저장소 범위를 벗어납니다.",
        ),
        _aggregate_check(
            "PROFILE_REPORT_SUFFIX",
            tuple(item.suffix_status for item in evidence),
            "모든 보고서가 지원하는 JSON/YAML suffix를 사용합니다.",
            "하나 이상의 보고서 suffix가 지원되지 않습니다.",
        ),
        _check(
            "PROFILE_REPORT_UNIQUE",
            uniqueness,
            "각 보고서는 하나의 카드에서 한 번만 사용됩니다.",
            "같은 경로 또는 같은 파일의 보고서가 중복 연결되어 있습니다.",
        ),
        _aggregate_check(
            "PROFILE_REPORT_FILE",
            tuple(item.file_status for item in evidence),
            "모든 보고서를 일반 파일로 안전하게 읽었습니다.",
            "하나 이상의 보고서가 없거나 일반 파일이 아니거나 크기 제한을 초과합니다.",
        ),
        _aggregate_check(
            "PROFILE_REPORT_SCHEMA",
            tuple(item.schema_status for item in evidence),
            "모든 보고서가 profile-report 스키마와 일치합니다.",
            "하나 이상의 보고서가 profile-report 스키마와 일치하지 않습니다.",
        ),
        _aggregate_check(
            "PROFILE_DATASET_ID",
            tuple(item.dataset_status for item in evidence),
            "모든 보고서의 dataset_id가 카드와 일치합니다.",
            "하나 이상의 보고서 dataset_id가 없거나 카드와 일치하지 않습니다.",
        ),
        _aggregate_check(
            "PROFILE_EXECUTION_ENVIRONMENT",
            tuple(item.environment_status for item in evidence),
            "모든 보고서에 execution_environment가 기록되어 있습니다.",
            "하나 이상의 보고서에 execution_environment가 없습니다.",
        ),
        _aggregate_check(
            "PROFILE_PUBLIC_REDACTION",
            tuple(item.redaction_status for item in evidence),
            "모든 보고서가 공개 기본값으로 열 이름과 라벨 값을 해시 처리했습니다.",
            "하나 이상의 보고서가 공개용 해시 처리 모드를 사용하지 않습니다.",
        ),
    )
    return AcceptanceDecision(item_id=candidate.card.dataset_id, checks=checks)


def _pytorch_decision(
    candidate: _PytorchCandidate,
    *,
    path_counts: Counter[str],
    identity_counts: Counter[tuple[int, int]],
    card_snapshot_stable: bool,
) -> AcceptanceDecision:
    artifacts = candidate.artifacts
    kinds = {item.kind for item in artifacts}
    uniqueness = _uniqueness_status(
        paths=tuple(item.canonical_path for item in artifacts),
        identities=tuple(item.identity for item in artifacts),
        path_counts=path_counts,
        identity_counts=identity_counts,
    )
    checks = (
        _check(
            "PYTORCH_CARD_REPOSITORY_INTEGRITY",
            "passed" if candidate.card.repository_integrity else "failed",
            "카드 구조와 카탈로그 연결 검증을 통과했습니다.",
            "카드 구조 또는 카탈로그 연결 무결성 문제가 있습니다.",
        ),
        _check(
            "PYTORCH_CARD_SNAPSHOT_STABILITY",
            "passed" if card_snapshot_stable else "failed",
            "artifact 검사 후 카드 경로가 같은 파일 스냅샷을 가리킵니다.",
            "artifact 검사 중 카드 경로의 파일 스냅샷이 변경되었습니다.",
        ),
        _check(
            "PYTORCH_VERIFIED_STATUS",
            "passed" if candidate.status in PYTORCH_VERIFIED_STATUSES else "failed",
            "pytorch.status가 loader_verified 또는 baseline_verified입니다.",
            "pytorch.status가 정적 artifact 검사 대상이 아닙니다.",
        ),
        _check(
            "PYTORCH_ARTIFACTS_PRESENT",
            "passed" if candidate.artifact_count else "failed",
            "PyTorch artifact가 연결되어 있습니다.",
            "PyTorch artifact가 비어 있습니다.",
        ),
        _check(
            "PYTORCH_ARTIFACT_LIMIT",
            "passed" if candidate.reference_limit_passed else "failed",
            f"PyTorch artifact 수가 {MAX_PYTORCH_ARTIFACT_REFERENCES}개 이하입니다.",
            f"PyTorch artifact 수가 {MAX_PYTORCH_ARTIFACT_REFERENCES}개 한도를 초과합니다.",
        ),
        _check(
            "PYTORCH_REQUIRED_KINDS",
            "passed" if {"dataset", "dataloader"}.issubset(kinds) else "failed",
            "dataset과 dataloader artifact가 모두 연결되어 있습니다.",
            "dataset 또는 dataloader artifact가 없습니다.",
        ),
        _aggregate_check(
            "PYTORCH_ARTIFACT_PATH",
            tuple(item.path_status for item in artifacts),
            "모든 artifact가 해당 dataset_id의 examples/pytorch 아래 안전한 상대경로입니다.",
            "하나 이상의 artifact 경로가 허용된 저장소 범위를 벗어납니다.",
        ),
        _aggregate_check(
            "PYTORCH_ARTIFACT_SUFFIX",
            tuple(item.suffix_status for item in artifacts),
            "모든 artifact kind와 파일 suffix가 일치합니다.",
            "하나 이상의 artifact가 kind에 맞지 않는 suffix를 사용합니다.",
        ),
        _check(
            "PYTORCH_ARTIFACT_UNIQUE",
            uniqueness,
            "각 PyTorch artifact는 한 번만 연결되어 있습니다.",
            "같은 경로 또는 같은 파일의 PyTorch artifact가 중복 연결되어 있습니다.",
        ),
        _aggregate_check(
            "PYTORCH_ARTIFACT_FILE",
            tuple(item.file_status for item in artifacts),
            "모든 artifact가 심볼릭 링크가 아닌 일반 파일입니다.",
            "하나 이상의 artifact가 없거나 심볼릭 링크이거나 일반 파일이 아닙니다.",
        ),
        _check(
            "PYTORCH_CPU_ENVIRONMENT_DECLARED",
            "passed" if candidate.cpu_environment_declared else "failed",
            "tested_environments에 CPU 환경이 선언되어 있습니다.",
            "tested_environments에 CPU 환경이 선언되어 있지 않습니다.",
        ),
        AcceptanceCheck(
            code="PYTORCH_CPU_EXECUTION",
            status="not_verifiable",
            message=(
                "정적 저장소 audit는 Python artifact를 import·실행하지 않으므로 실제 CPU "
                "실행 성공을 증명하지 않습니다. 별도 실행 증거와 검토가 필요합니다."
            ),
        ),
    )
    return AcceptanceDecision(item_id=candidate.card.dataset_id, checks=checks)


def _inspect_path(
    value: object,
    *,
    expected_prefix: tuple[str, ...],
    supported_suffixes: frozenset[str],
) -> _PathInspection:
    if not isinstance(value, str) or not value or len(value) > MAX_ARTIFACT_PATH_LENGTH:
        return _PathInspection(False, False, None, None)
    if "\\" in value or "?" in value or "#" in value or any(ord(char) < 32 for char in value):
        return _PathInspection(False, False, None, None)

    candidate = PurePosixPath(value)
    parts = candidate.parts
    generic_safe = (
        not candidate.is_absolute()
        and candidate.as_posix() == value
        and 1 <= len(parts) <= MAX_ARTIFACT_PATH_DEPTH
        and all(part not in {"", ".", ".."} and _PATH_COMPONENT.fullmatch(part) for part in parts)
    )
    if not generic_safe:
        return _PathInspection(False, False, None, None)

    canonical_path = candidate.as_posix()
    expected_root = (
        len(parts) > len(expected_prefix) and parts[: len(expected_prefix)] == expected_prefix
    )
    supported_suffix = candidate.suffix.casefold() in supported_suffixes
    return _PathInspection(
        expected_root=expected_root,
        supported_suffix=supported_suffix,
        canonical_path=canonical_path,
        parts=tuple(parts) if expected_root else None,
    )


def _uniqueness_status(
    *,
    paths: tuple[str | None, ...],
    identities: tuple[tuple[int, int] | None, ...],
    path_counts: Counter[str],
    identity_counts: Counter[tuple[int, int]],
    fingerprints: tuple[str | None, ...] = (),
    fingerprint_counts: Counter[str] | None = None,
) -> CheckStatus:
    if any(path is not None and path_counts[path] > 1 for path in paths):
        return "failed"
    if any(identity is not None and identity_counts[identity] > 1 for identity in identities):
        return "failed"
    if fingerprint_counts is not None and any(
        fingerprint is not None and fingerprint_counts[fingerprint] > 1
        for fingerprint in fingerprints
    ):
        return "failed"
    if not paths or any(path is None for path in paths):
        return "not_verifiable"
    return "passed"


def _aggregate_check(
    code: str,
    statuses: tuple[CheckStatus, ...],
    passed_message: str,
    failed_message: str,
) -> AcceptanceCheck:
    if "failed" in statuses:
        status: CheckStatus = "failed"
    elif not statuses or "not_verifiable" in statuses:
        status = "not_verifiable"
    else:
        status = "passed"
    return _check(code, status, passed_message, failed_message)


def _check(
    code: str,
    status: CheckStatus,
    passed_message: str,
    failed_message: str,
) -> AcceptanceCheck:
    if status == "not_verifiable":
        message = "선행 경로·파일 검사를 통과하지 않아 이 조건을 안전하게 확인할 수 없습니다."
    else:
        message = passed_message if status == "passed" else failed_message
    return AcceptanceCheck(code=code, status=status, message=message)
