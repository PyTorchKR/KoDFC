"""로드맵 목표 수량을 위한 보수적인 acceptance 판정 모델."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

type AcceptanceCheckStatus = Literal["passed", "failed", "not_verifiable"]

ELIGIBLE_CATALOG_STATUSES = frozenset({"indexed", "reviewed"})
ELIGIBLE_CARD_STATUSES = frozenset({"in_review", "published"})
CARD_REVIEW_LEVELS = frozenset(
    {"metadata", "documentation", "public_sample", "local_profile", "baseline"}
)
AUTOMATION_REVIEWER_TOKENS = frozenset({"automated", "automation", "bot", "codex"})
AUTOMATION_REVIEWER_PHRASES = (
    "ai-assisted",
    "ai_assisted",
    "machine-generated",
)


@dataclass(frozen=True, slots=True)
class AcceptanceCheck:
    """한 항목의 수량 인정 조건 하나와 판정 결과."""

    code: str
    status: AcceptanceCheckStatus
    message: str

    @property
    def passed(self) -> bool:
        """조건을 명시적인 근거로 통과했는지 반환한다."""

        return self.status == "passed"

    def as_dict(self) -> dict[str, object]:
        """결정적인 JSON 직렬화 형태를 반환한다."""

        return {
            "code": self.code,
            "status": self.status,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class AcceptanceDecision:
    """카탈로그 또는 카드 한 건의 acceptance 판정."""

    item_id: str
    checks: tuple[AcceptanceCheck, ...]

    @property
    def accepted(self) -> bool:
        """모든 조건이 근거로 확인됐을 때만 ``True``이다."""

        return bool(self.checks) and all(check.passed for check in self.checks)

    @property
    def reasons(self) -> tuple[AcceptanceCheck, ...]:
        """통과하지 못한 조건을 안정적인 검사 순서로 반환한다."""

        return tuple(check for check in self.checks if not check.passed)

    def as_dict(self) -> dict[str, object]:
        """조건과 제외 사유를 함께 담은 JSON 직렬화 형태를 반환한다."""

        return {
            "id": self.item_id,
            "accepted": self.accepted,
            "checks": [check.as_dict() for check in self.checks],
            "reasons": [reason.as_dict() for reason in self.reasons],
        }


@dataclass(frozen=True, slots=True)
class AcceptanceCategoryReport:
    """한 목표 카테고리의 결정적 acceptance 집계."""

    decisions: tuple[AcceptanceDecision, ...]

    @classmethod
    def from_decisions(
        cls,
        decisions: Sequence[AcceptanceDecision],
    ) -> AcceptanceCategoryReport:
        """ID순으로 정렬하고 중복 ID를 거부해 보고서를 만든다."""

        ordered = tuple(sorted(decisions, key=lambda decision: decision.item_id))
        item_ids = [decision.item_id for decision in ordered]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("acceptance 판정의 item_id는 중복될 수 없습니다.")
        return cls(decisions=ordered)

    @property
    def accepted(self) -> tuple[AcceptanceDecision, ...]:
        """인정된 항목을 ID순으로 반환한다."""

        return tuple(decision for decision in self.decisions if decision.accepted)

    @property
    def excluded(self) -> tuple[AcceptanceDecision, ...]:
        """제외된 항목을 ID순으로 반환한다."""

        return tuple(decision for decision in self.decisions if not decision.accepted)

    def as_dict(self) -> dict[str, object]:
        """수량, ID와 판정 근거를 담은 JSON 직렬화 형태를 반환한다."""

        accepted = self.accepted
        excluded = self.excluded
        return {
            "total_count": len(self.decisions),
            "accepted_count": len(accepted),
            "excluded_count": len(excluded),
            "accepted_ids": [decision.item_id for decision in accepted],
            "excluded_ids": [decision.item_id for decision in excluded],
            "accepted": [decision.as_dict() for decision in accepted],
            "excluded": [decision.as_dict() for decision in excluded],
        }


def assess_catalog_entry(
    entry: Mapping[str, Any],
    *,
    repository_integrity: bool,
    official_source_verified: bool = False,
    owner_approval_verified: bool = False,
) -> AcceptanceDecision:
    """카탈로그 한 건을 v0.1 로드맵 기준으로 순수 판정한다.

    ``official_source_verified``와 ``owner_approval_verified``는 현재 catalog
    스키마만으로는 참으로 만들 수 없다. 향후 별도 승인 레코드를 검증하는 계층이 생기면
    그 결과를 명시적으로 전달할 수 있도록 분리해 둔다.
    """

    dataset_id = _required_identifier(entry.get("dataset_id"), label="dataset_id")
    provenance = entry.get("provenance")
    last_verified_at = provenance.get("last_verified_at") if isinstance(provenance, dict) else None

    checks = (
        _boolean_check(
            code="CATALOG_REPOSITORY_INTEGRITY",
            passed=repository_integrity,
            passed_message="카탈로그 스키마와 저장소 의미 검증을 통과했습니다.",
            failed_message="이 항목과 연결된 저장소 무결성 문제가 있습니다.",
        ),
        _boolean_check(
            code="CATALOG_RELEASE_STATUS",
            passed=entry.get("status") in ELIGIBLE_CATALOG_STATUSES,
            passed_message="status가 indexed 또는 reviewed입니다.",
            failed_message="status가 indexed 또는 reviewed가 아니어서 목표 수량에서 제외합니다.",
        ),
        _boolean_check(
            code="CATALOG_VERIFICATION_DATE",
            passed=isinstance(last_verified_at, str) and bool(last_verified_at),
            passed_message="provenance.last_verified_at이 기록되어 있습니다.",
            failed_message=(
                "provenance.last_verified_at이 없어 공식 출처 확인일을 증명할 수 없습니다."
            ),
        ),
        _manual_check(
            code="CATALOG_OFFICIAL_SOURCE_REVIEW",
            verified=official_source_verified,
            passed_message="공식 1차 출처 대조 기록을 확인했습니다.",
            missing_message=(
                "현재 catalog 스키마만으로는 URL이 공식 1차 출처인지 대조한 기록을 "
                "증명할 수 없습니다."
            ),
        ),
        _manual_check(
            code="CATALOG_OWNER_APPROVAL",
            verified=owner_approval_verified,
            passed_message="catalog owner의 상태 승격 승인 기록을 확인했습니다.",
            missing_message=(
                "현재 catalog 스키마에는 catalog owner의 상태 승격 승인 기록이 없습니다."
            ),
        ),
    )
    return AcceptanceDecision(item_id=dataset_id, checks=checks)


def assess_fitness_card(
    dataset_id: str,
    card: Mapping[str, Any] | None,
    *,
    repository_integrity: bool,
    human_review_verified: bool = False,
    owner_approval_verified: bool = False,
) -> AcceptanceDecision:
    """Fitness Card 한 건을 v0.1 중간 gate 기준으로 순수 판정한다.

    카드의 ``reviewers``는 자유 문자열 배열이므로 현재 스키마만으로 사람 여부를 증명하지
    않는다. 최종 릴리스는 이 판정에 더해 ``review.status == published``를 요구한다.
    """

    _required_identifier(dataset_id, label="dataset_id")
    review = card.get("review") if isinstance(card, Mapping) else None
    review_mapping = cast(Mapping[str, Any], review) if isinstance(review, Mapping) else {}
    reviewers = _string_items(review_mapping.get("reviewers"))
    evidence = review_mapping.get("evidence")
    limitations = review_mapping.get("limitations")
    content_available = card is not None

    checks = (
        _boolean_check(
            code="CARD_REPOSITORY_INTEGRITY",
            passed=repository_integrity,
            passed_message="카드 스키마와 카탈로그 연결 검증을 통과했습니다.",
            failed_message="카드 구조 또는 카탈로그 연결 무결성 문제가 있습니다.",
        ),
        _content_check(
            code="CARD_REVIEW_STATUS",
            content_available=content_available,
            passed=review_mapping.get("status") in ELIGIBLE_CARD_STATUSES,
            passed_message="review.status가 in_review 또는 published입니다.",
            failed_message=(
                "review.status가 in_review 또는 published가 아니어서 목표 수량에서 제외합니다."
            ),
        ),
        _content_check(
            code="CARD_REVIEW_SCOPE",
            content_available=content_available,
            passed=review_mapping.get("level") in CARD_REVIEW_LEVELS,
            passed_message="review.level에 실제 검토 범위가 기록되어 있습니다.",
            failed_message="review.level이 없어 실제 검토 범위를 확인할 수 없습니다.",
        ),
        _content_check(
            code="CARD_REVIEW_EVIDENCE",
            content_available=content_available,
            passed=_has_items(evidence),
            passed_message="review.evidence가 기록되어 있습니다.",
            failed_message="review.evidence가 비어 있어 검토 근거를 증명할 수 없습니다.",
        ),
        _content_check(
            code="CARD_REVIEW_LIMITATIONS",
            content_available=content_available,
            passed=_has_items(limitations),
            passed_message="review.limitations가 기록되어 있습니다.",
            failed_message="review.limitations가 비어 있어 검토 한계를 증명할 수 없습니다.",
        ),
        _human_reviewer_check(
            content_available=content_available,
            reviewers=reviewers,
            verified=human_review_verified,
        ),
        _manual_check(
            code="CARD_REVIEW_OWNER_APPROVAL",
            verified=owner_approval_verified,
            passed_message="card review owner의 승인 기록을 확인했습니다.",
            missing_message=(
                "현재 Fitness Card 스키마에는 card review owner의 승인 기록이 없습니다."
            ),
        ),
    )
    return AcceptanceDecision(item_id=dataset_id, checks=checks)


def _required_identifier(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label}은 비어 있지 않은 문자열이어야 합니다.")
    return value


def _boolean_check(
    *,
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
    *,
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


def _content_check(
    *,
    code: str,
    content_available: bool,
    passed: bool,
    passed_message: str,
    failed_message: str,
) -> AcceptanceCheck:
    if not content_available:
        return AcceptanceCheck(
            code=code,
            status="not_verifiable",
            message="카드 구조·연결 검증을 통과하지 않아 이 조건을 확인할 수 없습니다.",
        )
    return _boolean_check(
        code=code,
        passed=passed,
        passed_message=passed_message,
        failed_message=failed_message,
    )


def _human_reviewer_check(
    *,
    content_available: bool,
    reviewers: tuple[str, ...],
    verified: bool,
) -> AcceptanceCheck:
    if not content_available:
        return AcceptanceCheck(
            code="CARD_HUMAN_REVIEW",
            status="not_verifiable",
            message="카드 구조·연결 검증을 통과하지 않아 reviewer를 확인할 수 없습니다.",
        )
    if not reviewers:
        return AcceptanceCheck(
            code="CARD_HUMAN_REVIEW",
            status="failed",
            message="review.reviewers가 비어 있어 사람 검토자를 확인할 수 없습니다.",
        )
    if all(_looks_automated_reviewer(reviewer) for reviewer in reviewers):
        return AcceptanceCheck(
            code="CARD_HUMAN_REVIEW",
            status="failed",
            message="자동화 reviewer만 기록되어 있어 사람 검토 목표에서 제외합니다.",
        )
    return _manual_check(
        code="CARD_HUMAN_REVIEW",
        verified=verified,
        passed_message="실제 사람 reviewer의 식별 및 검토 기록을 확인했습니다.",
        missing_message=(
            "review.reviewers는 자유 문자열이므로 현재 스키마만으로 실제 사람인지 "
            "증명할 수 없습니다."
        ),
    )


def _looks_automated_reviewer(reviewer: str) -> bool:
    normalized = reviewer.casefold()
    tokens = set(re.findall(r"[a-z0-9]+", normalized))
    return bool(tokens & AUTOMATION_REVIEWER_TOKENS) or any(
        phrase in normalized for phrase in AUTOMATION_REVIEWER_PHRASES
    )


def _string_items(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item)


def _has_items(value: object) -> bool:
    return isinstance(value, list) and bool(value)
