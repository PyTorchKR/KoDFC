"""실제 분석 후보와 공개 대체 후보의 접근·이용 조건 ledger를 읽기 전용으로 검증한다.

8월 gate는 9월에 분석할 실제 데이터셋 후보마다 적법한 로컬 접근 경로와, 승인이 늦어질 때
쓸 공개 대체 후보를 요구한다. 이 validator는 그 선언을 현재 카탈로그 값과 로컬 Git commit에
대조할 뿐이며, 접근 신청이나 이용 조건 판단을 대신하지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final, cast

from kodfc.errors import KODFCError
from kodfc.program.git_evidence import LocalGitEvidence
from kodfc.program.program_evidence import (
    EvidenceFileReport,
    check_human_identity,
    check_public_url,
    check_pull_request_url,
    load_evidence_ledger,
)
from kodfc.program.roadmap_plan import ROADMAP_MONTHS
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.timestamps import instant_precedes_date, parse_rfc3339
from kodfc.validation import ValidationIssue

ANALYSIS_CANDIDATE_PATH: Final = "evidence/program/analysis-candidates.jsonl"
ANALYSIS_CANDIDATE_TARGET_COUNT: Final = 2
# 승인 절차 없이 바로 확보할 수 있어야 "공개 대체 후보"다.
PUBLIC_FALLBACK_ACCESS_TYPES: Final = frozenset({"open", "registration_required"})


@dataclass(frozen=True, slots=True)
class AnalysisCandidateReport:
    """분석 후보 ledger의 검증 결과와 인정된 후보."""

    ledger: EvidenceFileReport
    accepted_candidate_ids: tuple[str, ...]
    accepted_dataset_ids: tuple[str, ...]
    target_count: int = ANALYSIS_CANDIDATE_TARGET_COUNT

    @property
    def is_valid(self) -> bool:
        """ledger가 없거나 모든 record가 검증을 통과하면 참이다."""

        return self.ledger.is_valid

    @property
    def is_ready(self) -> bool:
        """유효한 ledger에 목표 수 이상의 서로 다른 분석 후보가 있으면 참이다."""

        return self.is_valid and len(self.accepted_dataset_ids) >= self.target_count

    def as_dict(self) -> dict[str, object]:
        """결정적 JSON 직렬화 형태를 반환한다."""

        return {
            "schema_version": "0.1.0",
            "ledger": self.ledger.as_dict(),
            "target_count": self.target_count,
            "accepted_count": len(self.accepted_dataset_ids),
            "remaining_count": max(0, self.target_count - len(self.accepted_dataset_ids)),
            "accepted_candidate_ids": list(self.accepted_candidate_ids),
            "accepted_dataset_ids": list(self.accepted_dataset_ids),
            "is_valid": self.is_valid,
            "is_ready": self.is_ready,
        }


def validate_analysis_candidates(repository_root: Path) -> AnalysisCandidateReport:
    """고정 경로의 분석 후보 ledger를 현재 카탈로그와 로컬 Git commit에 대조한다."""

    context = _CatalogContext.load(repository_root)
    parsed = load_evidence_ledger(
        repository_root,
        path=ANALYSIS_CANDIDATE_PATH,
        schema_name="analysis-candidate-record",
        identity_field="candidate_id",
        semantic_validator=context.validate_record,
        semantic_key_factory=_semantic_key,
        semantic_key_label="분석 후보 데이터셋과 대상 gate",
    )
    if not parsed.report.is_valid:
        return AnalysisCandidateReport(parsed.report, (), ())
    return AnalysisCandidateReport(
        ledger=parsed.report,
        accepted_candidate_ids=tuple(
            sorted(cast(str, record["candidate_id"]) for record in parsed.records)
        ),
        accepted_dataset_ids=tuple(
            sorted({cast(str, record["dataset_id"]) for record in parsed.records})
        ),
    )


def _semantic_key(record: Mapping[str, Any]) -> tuple[str, ...]:
    return (cast(str, record["dataset_id"]), cast(str, record["target_gate"]))


@dataclass(frozen=True, slots=True)
class _CatalogContext:
    access_types: Mapping[str, str | None]
    catalog_error: str | None
    git: LocalGitEvidence

    @classmethod
    def load(cls, repository_root: Path) -> _CatalogContext:
        git = LocalGitEvidence(repository_root)
        try:
            service = DatasetCatalogService(RepositoryConfig(repository_root=repository_root))
        except (KODFCError, OSError, ValueError):
            return cls({}, "현재 카탈로그를 읽을 수 없어 후보 데이터셋을 대조할 수 없습니다.", git)
        return cls(service.dataset_access_types(), None, git)

    def validate_record(self, record: Mapping[str, Any], location: str) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []

        def add(field: str, message: str) -> None:
            issues.append(ValidationIssue(location=f"{location}:{field}", message=message))

        if record["target_gate"] not in ROADMAP_MONTHS:
            add("target_gate", "target_gate는 v0.1 지원기간의 월별 gate여야 합니다.")

        dataset_id = cast(str, record["dataset_id"])
        fallback_id = cast(str, record["fallback_dataset_id"])
        if dataset_id == fallback_id:
            add("fallback_dataset_id", "대체 후보는 분석 후보와 다른 데이터셋이어야 합니다.")

        access = cast(Mapping[str, Any], record["access_review"])
        fallback = cast(Mapping[str, Any], record["fallback_review"])
        if self.catalog_error is not None:
            add("dataset_id", self.catalog_error)
        else:
            self._check_catalog_match(dataset_id, access, "access_review", "dataset_id", add)
            self._check_catalog_match(
                fallback_id, fallback, "fallback_review", "fallback_dataset_id", add
            )
        if fallback["access_type"] not in PUBLIC_FALLBACK_ACCESS_TYPES:
            add(
                "fallback_review.access_type",
                "공개 대체 후보는 승인 절차 없이 확보할 수 있는 open 또는 "
                "registration_required 데이터셋이어야 합니다.",
            )

        for name, block in (("access_review", access), ("fallback_review", fallback)):
            check_public_url(
                block["conditions_url"],
                location=f"{location}:{name}.conditions_url",
                issues=issues,
            )

        if not self.git.commit_exists(cast(str, record["catalog_commit_sha"])):
            add(
                "catalog_commit_sha",
                "catalog_commit_sha를 로컬 Git commit으로 확인할 수 없습니다.",
            )

        review = cast(Mapping[str, Any], record["review"])
        for role in ("reviewer", "owner"):
            check_human_identity(review[role], location=f"{location}:review.{role}", issues=issues)
        check_pull_request_url(
            review["pull_request_url"],
            location=f"{location}:review.pull_request_url",
            issues=issues,
            subject="분석 후보 검토",
        )
        reviewed_at = parse_rfc3339(review["reviewed_at"])
        for name, block in (("access_review", access), ("fallback_review", fallback)):
            checked_on = date.fromisoformat(cast(str, block["checked_on"]))
            if reviewed_at is not None and instant_precedes_date(reviewed_at, checked_on):
                add(
                    "review.reviewed_at",
                    f"reviewed_at은 {name}.checked_on보다 빠를 수 없습니다.",
                )
        return issues

    def _check_catalog_match(
        self,
        dataset_id: str,
        block: Mapping[str, Any],
        block_name: str,
        field: str,
        add: Callable[[str, str], None],
    ) -> None:
        if dataset_id not in self.access_types:
            add(field, "현재 카탈로그에 없는 dataset_id입니다.")
            return
        if block["access_type"] != self.access_types[dataset_id]:
            add(
                f"{block_name}.access_type",
                "access_type이 현재 카탈로그의 access.type과 일치하지 않습니다.",
            )
