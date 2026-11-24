"""카탈로그와 Fitness Card를 안전하게 조회하는 읽기 전용 서비스 계층."""

from __future__ import annotations

import copy
import hashlib
import os
import re
import stat
import weakref
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Final, cast

import yaml

from kodfc.catalog import CatalogEntry, catalog_entry_digest, search_catalog
from kodfc.catalog_backend import validate_search_window
from kodfc.errors import KODFCError, UnsafeURLError
from kodfc.schema_store import available_schemas, load_schema
from kodfc.secure_io import ArtifactFileSnapshot, ArtifactTextSnapshot, secure_open_flags
from kodfc.urls import validate_public_url
from kodfc.validation import (
    MAX_CARD_BYTES,
    MAX_CATALOG_BYTES,
    ValidationIssue,
    load_yaml_document,
    parse_and_validate_card_content,
    parse_and_validate_catalog_content,
)

if TYPE_CHECKING:
    # 지원사업 수락·증거 감사 모듈은 audit_repository에서만 쓴다.
    # 조회 경로(MCP)가 이 모듈들을 불러오지 않도록 타입 검사에서만 가져온다.
    from kodfc.program.acceptance import AcceptanceCategoryReport, AcceptanceDecision
    from kodfc.program.acceptance_records import AcceptanceRecordReport
    from kodfc.program.artifact_audit import ArtifactAuditReport, AuditableCard
    from kodfc.program.execution_evidence import ExecutionEvidenceReport

DATASET_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9._-]{2,127}$")
CARD_SUFFIXES: Final[frozenset[str]] = frozenset({".yaml", ".yml", ".json"})
MAX_METADATA_BYTES = 4 * 1024 * 1024
MAX_PUBLIC_SOURCES = 1_000
MAX_TAXONOMY_VALUES = 1_000
MAX_CARD_FILES = 10_000
MAX_CARD_DIRECTORY_DEPTH = 4
PUBLIC_METADATA_SCHEMA_VERSION = "0.1.0"
SOURCE_DOCUMENT_FIELDS: Final[frozenset[str]] = frozenset({"schema_version", "sources"})
SOURCE_ITEM_FIELDS: Final[frozenset[str]] = frozenset({"id", "name", "homepage", "kind"})
TAXONOMY_DOCUMENT_FIELDS: Final[frozenset[str]] = frozenset(
    {"schema_version", "modalities", "tasks", "domains"}
)
TAXONOMY_VALUE_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
type CardFileSnapshot = tuple[ArtifactTextSnapshot, str, tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class RepositoryConfig:
    """KODFC 데이터 저장소의 명시적 실행 설정."""

    repository_root: Path
    max_results: int = 50

    def __post_init__(self) -> None:
        root = self.repository_root.expanduser().resolve()
        object.__setattr__(self, "repository_root", root)
        if not 1 <= self.max_results <= 100:
            raise ValueError("max_results는 1 이상 100 이하여야 합니다.")


@dataclass(frozen=True, slots=True)
class RepositoryReport:
    """카탈로그와 연결된 카드 전체의 무결성 검사 결과."""

    dataset_count: int
    linked_card_count: int
    valid_card_count: int
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """저장소 연결 무결성 문제가 없으면 ``True``이다."""

        return not self.issues

    def as_dict(self) -> dict[str, Any]:
        """MCP와 CLI가 공유할 수 있는 JSON 직렬화 형태를 반환한다."""

        return {
            "dataset_count": self.dataset_count,
            "linked_card_count": self.linked_card_count,
            "valid_card_count": self.valid_card_count,
            "issue_count": len(self.issues),
            "is_valid": self.is_valid,
            "issues": [
                {"location": issue.location, "message": issue.message} for issue in self.issues
            ],
        }


@dataclass(frozen=True, slots=True)
class RepositoryAuditReport:
    """구조 상태와 로드맵 목표 수량 판정을 분리한 읽기 전용 보고서."""

    structural_status: RepositoryReport
    acceptance_records: AcceptanceRecordReport
    catalog: AcceptanceCategoryReport
    fitness_cards: AcceptanceCategoryReport
    artifacts: ArtifactAuditReport
    execution_evidence: ExecutionEvidenceReport

    @property
    def is_structurally_valid(self) -> bool:
        """기존 저장소 구조 검증을 통과했는지 반환한다."""

        return self.structural_status.is_valid

    @property
    def is_valid(self) -> bool:
        """저장소 구조, acceptance record와 audit 스냅샷이 모두 유효한지 반환한다."""

        return (
            self.structural_status.is_valid
            and self.acceptance_records.is_valid
            and self.artifacts.is_valid
        )

    def as_dict(self) -> dict[str, Any]:
        """결정적인 CLI JSON 문서를 반환한다."""

        from kodfc.program.acceptance import ELIGIBLE_CARD_STATUSES, ELIGIBLE_CATALOG_STATUSES
        from kodfc.program.artifact_audit import (
            MAX_PROFILE_REPORT_REFERENCES,
            MAX_PYTORCH_ARTIFACT_REFERENCES,
        )
        from kodfc.program.execution_evidence import (
            LARGE_PROFILE_MAX_DURATION_SECONDS,
            LARGE_PROFILE_MAX_RESOURCE_BYTES,
            LARGE_PROFILE_MIN_RECORD_COUNT,
            LARGE_PROFILE_MIN_TOTAL_SIZE_BYTES,
        )

        return {
            "schema_version": "0.1.0",
            "policy": {
                "name": "v0.1-roadmap-acceptance",
                "catalog_eligible_statuses": sorted(ELIGIBLE_CATALOG_STATUSES),
                "card_eligible_statuses": sorted(ELIGIBLE_CARD_STATUSES),
                "final_release_card_status": "published",
                "unverifiable_evidence_is_excluded": True,
                "artifact_acceptance_is_final_goal_count": False,
                "final_profile_count_requires_fitness_card_acceptance": True,
                "profile_report_reference_limit_per_card": MAX_PROFILE_REPORT_REFERENCES,
                "pytorch_artifact_reference_limit_per_card": MAX_PYTORCH_ARTIFACT_REFERENCES,
                "profile_execution_requires_two_same_input_runs": True,
                "profile_execution_requires_resource_usage": True,
                "profile_execution_requires_committed_reports_and_card": True,
                "large_profile_min_total_size_bytes": LARGE_PROFILE_MIN_TOTAL_SIZE_BYTES,
                "large_profile_min_record_count": LARGE_PROFILE_MIN_RECORD_COUNT,
                "large_profile_max_duration_seconds": LARGE_PROFILE_MAX_DURATION_SECONDS,
                "large_profile_max_resource_bytes": LARGE_PROFILE_MAX_RESOURCE_BYTES,
                "pytorch_execution_requires_synthetic_and_authorized_runs": True,
            },
            "read_only": True,
            "structural_status": self.structural_status.as_dict(),
            "acceptance_records": self.acceptance_records.as_dict(),
            "artifact_snapshot_integrity": self.artifacts.snapshot_integrity.as_dict(),
            "acceptance": {
                "catalog": self.catalog.as_dict(),
                "fitness_cards": self.fitness_cards.as_dict(),
                "profile_reports": self.artifacts.profile_reports.as_dict(),
                "pytorch_artifacts": self.artifacts.pytorch_artifacts.as_dict(),
                "profile_execution": self.execution_evidence.profile_execution.as_dict(),
                "large_profile_execution": (
                    self.execution_evidence.large_profile_execution.as_dict()
                ),
                "profile_execution_source_commits": dict(
                    self.execution_evidence.profile_source_commits
                ),
                "profile_execution_repository_urls": dict(
                    self.execution_evidence.profile_repository_urls
                ),
                "large_profile_execution_source_commits": dict(
                    self.execution_evidence.large_profile_source_commits
                ),
                "large_profile_execution_repository_urls": dict(
                    self.execution_evidence.large_profile_repository_urls
                ),
                "pytorch_execution": self.execution_evidence.pytorch_execution.as_dict(),
                "pytorch_execution_source_commits": dict(
                    self.execution_evidence.pytorch_source_commits
                ),
                "pytorch_execution_repository_urls": dict(
                    self.execution_evidence.pytorch_repository_urls
                ),
            },
            "final_goal_intersections": {
                "profile_cards": self.execution_evidence.final_profile_cards.as_dict(),
                "large_profile_executions": (
                    self.execution_evidence.final_large_profile_executions.as_dict()
                ),
                "pytorch_cpu_examples": (
                    self.execution_evidence.final_pytorch_cpu_examples.as_dict()
                ),
            },
            "limitations": [
                (
                    "acceptance record는 저장소에 기록된 검토 선언이며 전자서명이나 "
                    "외부 신원 인증이 아닙니다. 최종 책임은 Git pull request review에 있습니다."
                ),
                (
                    "레코드가 없거나 실제 카탈로그·카드 값과 일치하지 않으면 사람 검토와 "
                    "owner 승인을 추정하지 않습니다."
                ),
                (
                    "PyTorch source artifact는 import하지 않습니다. CPU 실행 인정은 별도 "
                    "실행 보고서, 현재 source digest와 사람 승인 기록의 교집합으로만 계산합니다."
                ),
                (
                    "profile report에서는 집계 보고서만 읽고 원본 데이터 경로는 열지 않으며, "
                    "공개용 해시 모드도 익명화를 보장하지 않습니다."
                ),
            ],
        }


class DatasetCatalogService:
    """검증된 카탈로그 스냅샷과 연결 카드를 읽기 전용으로 제공한다."""

    def __init__(self, config: RepositoryConfig) -> None:
        self.config = config
        self.root = config.repository_root
        try:
            root_descriptor = _open_repository_root(self.root)
            catalog_descriptor = _open_child_directory(
                root_descriptor,
                "catalog",
                missing_code="CATALOG_NOT_FOUND",
            )
            cards_descriptor = _open_child_directory(
                root_descriptor,
                "cards",
                missing_code="CARDS_ROOT_NOT_FOUND",
            )
        except BaseException:
            _close_descriptors(
                tuple(
                    descriptor
                    for descriptor in (
                        locals().get("cards_descriptor", -1),
                        locals().get("catalog_descriptor", -1),
                        locals().get("root_descriptor", -1),
                    )
                    if isinstance(descriptor, int) and descriptor >= 0
                )
            )
            raise

        self._root_descriptor = root_descriptor
        self._catalog_descriptor = catalog_descriptor
        self._cards_descriptor = cards_descriptor
        try:
            self._sources = normalize_sources_document(
                self._load_yaml_mapping("sources.yaml", label="제공처 목록")
            )
            self._taxonomy = normalize_taxonomy_document(
                self._load_yaml_mapping("taxonomy.yaml", label="분류체계")
            )
            self._entries = self._load_validated_entries()
            self._index = {
                cast(str, entry["dataset_id"]): entry
                for entry in self._entries
                if isinstance(entry.get("dataset_id"), str)
            }
            self._validate_references()
        except BaseException:
            _close_descriptors(
                (self._cards_descriptor, self._catalog_descriptor, self._root_descriptor)
            )
            raise
        self._descriptor_finalizer = weakref.finalize(
            self,
            _close_descriptors,
            (self._cards_descriptor, self._catalog_descriptor, self._root_descriptor),
        )

    def _load_yaml_mapping(self, filename: str, *, label: str) -> dict[str, Any]:
        try:
            content = _read_relative_text(
                self._catalog_descriptor,
                (filename,),
                max_bytes=MAX_METADATA_BYTES,
                missing_code="REPOSITORY_INVALID",
                invalid_code="REPOSITORY_INVALID",
                label=label,
            )
            document = load_yaml_document(Path(filename), content=content)
        except (OSError, RecursionError, ValueError, yaml.YAMLError) as error:
            raise KODFCError(f"REPOSITORY_INVALID: {label}을 읽을 수 없습니다.") from error
        if not isinstance(document, dict):
            raise KODFCError(f"REPOSITORY_INVALID: {label}의 최상위 값은 객체여야 합니다.")
        return cast(dict[str, Any], document)

    def _load_validated_entries(self) -> list[CatalogEntry]:
        content = _read_relative_text(
            self._catalog_descriptor,
            ("datasets.jsonl",),
            max_bytes=MAX_CATALOG_BYTES,
            missing_code="CATALOG_NOT_FOUND",
            invalid_code="REPOSITORY_INVALID",
            label="데이터셋 카탈로그",
        )
        self.catalog_sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
        entries, report = parse_and_validate_catalog_content(content)
        if not report.is_valid:
            raise KODFCError(
                "CATALOG_INVALID: 카탈로그 검증에 실패했습니다. "
                f"문제 {len(report.issues)}개를 로컬 CLI로 확인하세요."
            )
        return entries

    def _validate_references(self) -> None:
        source_ids = _object_ids(self._sources.get("sources"))
        taxonomy_values = {
            "domains": _string_set(self._taxonomy.get("domains")),
            "modalities": _string_set(self._taxonomy.get("modalities")),
            "tasks": _string_set(self._taxonomy.get("tasks")),
        }
        issues: list[str] = []
        for entry in self._entries:
            dataset_id = cast(str, entry["dataset_id"])
            source = entry.get("source")
            source_id = source.get("id") if isinstance(source, dict) else None
            if source_id not in source_ids:
                issues.append(f"{dataset_id}: 알 수 없는 source.id {source_id!r}")
            for field, allowed in taxonomy_values.items():
                for value in _string_list(entry.get(field)):
                    if value not in allowed:
                        issues.append(f"{dataset_id}: 알 수 없는 {field} 값 {value!r}")

        if issues:
            details = "; ".join(issues[:5])
            if len(issues) > 5:
                details += f"; 그 외 {len(issues) - 5}개"
            raise KODFCError(f"CATALOG_INVALID: 분류체계 참조가 올바르지 않습니다. {details}")

    def search_datasets(
        self,
        *,
        query: str | None = None,
        source: str | None = None,
        modality: str | None = None,
        task: str | None = None,
        language: str | None = None,
        access_type: str | None = None,
        domain: str | None = None,
        status: str | None = None,
        has_card: bool | None = None,
        tier: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """조건에 맞는 데이터셋을 안정적인 카탈로그 순서로 검색한다."""

        limit = validate_search_window(
            query=query, offset=offset, limit=limit, max_results=self.config.max_results
        )
        matches = search_catalog(
            self._entries,
            query=query,
            source=source,
            modality=modality,
            task=task,
            language=language,
            domain=domain,
            status=status,
            has_card=has_card,
            tier=tier,
        )
        if access_type:
            matches = [
                entry for entry in matches if _nested_text(entry, "access", "type") == access_type
            ]

        page = matches[offset : offset + limit]
        return {
            "items": copy.deepcopy(page),
            "total": len(matches),
            "offset": offset,
            "limit": limit,
        }

    @property
    def max_results(self) -> int:
        return self.config.max_results

    def get_dataset(self, dataset_id: str) -> CatalogEntry:
        """안정적인 ID로 카탈로그 항목 하나를 조회한다."""

        _validate_dataset_id(dataset_id)
        try:
            entry = self._index[dataset_id]
        except KeyError as error:
            raise KODFCError(
                f"DATASET_NOT_FOUND: 데이터셋을 찾을 수 없습니다: {dataset_id}"
            ) from error
        return copy.deepcopy(entry)

    def get_fitness_card(self, dataset_id: str) -> dict[str, Any]:
        """카탈로그가 연결한 Fitness Card를 안전하게 읽고 검증한다."""

        entry = self.get_dataset(dataset_id)
        card_path = entry.get("card_path")
        if not isinstance(card_path, str):
            raise KODFCError(f"CARD_NOT_AVAILABLE: 연결된 Fitness Card가 없습니다: {dataset_id}")

        content, suffix = self._read_card_snapshot(card_path)
        document, report = parse_and_validate_card_content(content, suffix=suffix)
        if not report.is_valid:
            raise KODFCError(
                f"CARD_INVALID: Fitness Card 구조·무결성 검증에 실패했습니다: {dataset_id}. "
                f"문제 {len(report.issues)}개를 로컬 CLI로 확인하세요."
            )
        if not isinstance(document, dict):
            raise KODFCError(f"CARD_INVALID: Fitness Card는 객체여야 합니다: {dataset_id}")
        if document.get("dataset_id") != dataset_id:
            raise KODFCError(
                f"CARD_INVALID: 카드의 dataset_id가 카탈로그와 일치하지 않습니다: {dataset_id}"
            )
        if card_subject_is_stale(cast(dict[str, Any], document), entry):
            raise KODFCError(
                "CARD_STALE: 카드가 기준으로 삼은 카탈로그 항목 내용이 바뀌었습니다: "
                f"{dataset_id}. 카드를 갱신해야 합니다."
            )
        return copy.deepcopy(cast(dict[str, Any], document))

    def _read_card_snapshot(self, card_path: str) -> tuple[str, str]:
        snapshot, suffix, _parts = self._read_card_file_snapshot(card_path)
        return snapshot.content, suffix

    def _read_card_file_snapshot(self, card_path: str) -> CardFileSnapshot:
        candidate = PurePosixPath(card_path)
        if (
            candidate.is_absolute()
            or candidate.parts[:1] != ("cards",)
            or ".." in candidate.parts
            or "\\" in card_path
            or candidate.suffix.casefold() not in CARD_SUFFIXES
        ):
            raise KODFCError("CARD_PATH_INVALID: 안전하지 않은 Fitness Card 경로입니다.")

        return (
            _read_relative_text_snapshot(
                self._cards_descriptor,
                candidate.parts[1:],
                max_bytes=MAX_CARD_BYTES,
                missing_code="CARD_NOT_AVAILABLE",
                invalid_code="CARD_PATH_INVALID",
                label="Fitness Card",
            ),
            candidate.suffix.casefold(),
            tuple(candidate.parts),
        )

    def validate_repository(
        self,
        *,
        _card_snapshots: dict[str, CardFileSnapshot] | None = None,
        _parsed_cards: dict[str, dict[str, Any]] | None = None,
    ) -> RepositoryReport:
        """연결된 카드와 연결되지 않은 카드 파일의 무결성을 모두 검사한다."""

        discovered_cards, discovery_issues = _discover_card_paths(self._cards_descriptor)
        issues: list[ValidationIssue] = list(discovery_issues)
        linked_card_count = 0
        valid_card_count = 0
        seen_card_ids: dict[str, str] = {}
        linked_card_paths: set[str] = set()

        for entry in self._entries:
            dataset_id = cast(str, entry["dataset_id"])
            card_path = entry.get("card_path")
            if not isinstance(card_path, str):
                continue
            linked_card_count += 1
            linked_card_paths.add(card_path)
            try:
                snapshot, suffix, path_parts = self._read_card_file_snapshot(card_path)
                if _card_snapshots is not None:
                    _card_snapshots[dataset_id] = (snapshot, suffix, path_parts)
                document, report = parse_and_validate_card_content(
                    snapshot.content,
                    suffix=suffix,
                )
            except KODFCError as error:
                issues.append(
                    ValidationIssue(location=f"{dataset_id}.card_path", message=str(error))
                )
                continue

            if (
                _parsed_cards is not None
                and isinstance(document, dict)
                and document.get("dataset_id") == dataset_id
            ):
                _parsed_cards[dataset_id] = cast(dict[str, Any], document)
            if not report.is_valid:
                issues.append(
                    ValidationIssue(
                        location=f"{dataset_id}.card",
                        message=(
                            "Fitness Card 구조·무결성 검증에 실패했습니다. "
                            f"로컬 CLI에서 문제 {len(report.issues)}개를 확인하세요."
                        ),
                    )
                )
                continue

            if not isinstance(document, dict):
                issues.append(
                    ValidationIssue(
                        location=f"{dataset_id}.card",
                        message="Fitness Card의 최상위 값은 객체여야 합니다.",
                    )
                )
                continue
            card_dataset_id = document.get("dataset_id")
            if card_dataset_id != dataset_id:
                issues.append(
                    ValidationIssue(
                        location=f"{dataset_id}.card.dataset_id",
                        message="카드의 dataset_id가 카탈로그와 일치하지 않습니다.",
                    )
                )
                continue
            if card_subject_is_stale(cast(dict[str, Any], document), entry):
                issues.append(
                    ValidationIssue(
                        location=f"{dataset_id}.card.subject",
                        message=(
                            "카드가 기준으로 삼은 카탈로그 항목 내용이 바뀌었습니다. "
                            "카드를 갱신해야 합니다."
                        ),
                    )
                )
                continue
            card_id = document.get("card_id")
            if isinstance(card_id, str):
                first_dataset = seen_card_ids.get(card_id)
                if first_dataset is not None:
                    issues.append(
                        ValidationIssue(
                            location=f"{dataset_id}.card.card_id",
                            message=f"card_id가 {first_dataset} 카드와 중복됩니다.",
                        )
                    )
                    continue
                seen_card_ids[card_id] = dataset_id
            valid_card_count += 1

        orphan_cards = sorted(discovered_cards - linked_card_paths)
        for card_path in orphan_cards:
            issues.append(
                ValidationIssue(
                    location=card_path,
                    message=(
                        "카탈로그의 card_path에 연결되지 않은 Fitness Card입니다. "
                        "해당 데이터셋 항목에 카드 경로를 연결하세요."
                    ),
                )
            )

        return RepositoryReport(
            dataset_count=len(self._entries),
            linked_card_count=linked_card_count,
            valid_card_count=valid_card_count,
            issues=tuple(issues),
        )

    def get_catalog_status(self) -> dict[str, Any]:
        """카탈로그와 카드 연결 상태 요약을 반환한다."""

        report = self.validate_repository()
        return {
            **report.as_dict(),
            "schema_version": "0.1.0",
            "read_only": True,
        }

    def audit_repository(self) -> RepositoryAuditReport:
        """구조 상태와 공개 목표 인정 후보를 보수적으로 판정한다.

        catalog·card 스냅샷과 고정 ``acceptance/records.jsonl``을 검증한다. 카드가
        연결한 공개 profile report만 고정 저장소 루트 FD로 읽고, PyTorch artifact는
        일반 파일 여부만 확인한다. Python artifact와 원본 데이터는 열거나 실행하지 않는다.
        검증된 record가 없는 사람 검토·owner 승인과 실제 CPU 실행은
        ``not_verifiable``로 제외한다.
        """

        from kodfc.program.acceptance import (
            AcceptanceCategoryReport,
            assess_catalog_entry,
            assess_fitness_card,
        )
        from kodfc.program.acceptance_records import load_acceptance_records
        from kodfc.program.artifact_audit import AuditableCard, audit_card_artifacts
        from kodfc.program.execution_evidence import audit_execution_evidence
        from kodfc.program.git_evidence import LocalGitEvidence

        card_snapshots: dict[str, CardFileSnapshot] = {}
        parsed_cards: dict[str, dict[str, Any]] = {}
        structural_status = self.validate_repository(
            _card_snapshots=card_snapshots,
            _parsed_cards=parsed_cards,
        )
        acceptance_records = load_acceptance_records(
            self.root,
            known_dataset_ids=set(self._index),
        )
        catalog_decisions: list[AcceptanceDecision] = []
        card_decisions: list[AcceptanceDecision] = []
        auditable_cards: list[AuditableCard] = []

        for entry in self._entries:
            dataset_id = cast(str, entry["dataset_id"])
            repository_integrity = not _has_dataset_issues(
                structural_status.issues,
                dataset_id=dataset_id,
            )
            catalog_record_verified = acceptance_records.catalog_verified(entry)
            catalog_decisions.append(
                assess_catalog_entry(
                    entry,
                    repository_integrity=repository_integrity,
                    official_source_verified=catalog_record_verified,
                    owner_approval_verified=catalog_record_verified,
                )
            )

            card_path = entry.get("card_path")
            if not isinstance(card_path, str):
                acceptance_records.fitness_card_verified(dataset_id, None)
                continue

            card: dict[str, Any] | None = None
            card_snapshot = card_snapshots.get(dataset_id)
            if card_snapshot is None:
                repository_integrity = False
            else:
                snapshot, _suffix, path_parts = card_snapshot
                card = parsed_cards.get(dataset_id)
                if card is None:
                    repository_integrity = False

            card_record_verified = acceptance_records.fitness_card_verified(dataset_id, card)
            if card is not None:
                auditable_cards.append(
                    AuditableCard(
                        dataset_id=dataset_id,
                        card=card,
                        repository_integrity=repository_integrity,
                        card_path_parts=path_parts,
                        snapshot_identity=snapshot.identity,
                        snapshot_state=snapshot.state,
                    )
                )
            card_decisions.append(
                assess_fitness_card(
                    dataset_id,
                    card,
                    repository_integrity=repository_integrity,
                    human_review_verified=card_record_verified,
                    owner_approval_verified=card_record_verified,
                )
            )

        artifact_report = audit_card_artifacts(
            auditable_cards,
            read_text=self._read_audit_artifact,
            inspect_file=self._inspect_audit_artifact,
        )
        auditable_card_ids = {card.dataset_id for card in auditable_cards}
        unstable_card_ids = set(artifact_report.snapshot_integrity.unstable_card_ids)
        card_decisions = [
            _with_card_snapshot_integrity(
                decision,
                stable=decision.item_id not in unstable_card_ids,
            )
            if decision.item_id in auditable_card_ids
            else decision
            for decision in card_decisions
        ]
        fitness_card_report = AcceptanceCategoryReport.from_decisions(card_decisions)
        execution_evidence = audit_execution_evidence(
            auditable_cards,
            records=acceptance_records,
            artifacts=artifact_report,
            fitness_cards=fitness_card_report,
            read_text=self._read_audit_artifact,
            git_evidence=LocalGitEvidence(self.root),
        )
        return RepositoryAuditReport(
            structural_status=structural_status,
            acceptance_records=acceptance_records.report,
            catalog=AcceptanceCategoryReport.from_decisions(catalog_decisions),
            fitness_cards=fitness_card_report,
            artifacts=artifact_report,
            execution_evidence=execution_evidence,
        )

    def _read_audit_artifact(
        self,
        parts: tuple[str, ...],
        max_bytes: int,
    ) -> ArtifactTextSnapshot | None:
        try:
            return _read_relative_text_snapshot(
                self._root_descriptor,
                parts,
                max_bytes=max_bytes,
                missing_code="ARTIFACT_NOT_FOUND",
                invalid_code="ARTIFACT_INVALID",
                label="artifact",
            )
        except KODFCError:
            return None

    def _inspect_audit_artifact(
        self,
        parts: tuple[str, ...],
    ) -> ArtifactFileSnapshot | None:
        descriptor = -1
        try:
            descriptor = _open_relative_file(self._root_descriptor, parts)
            status_result = os.fstat(descriptor)
            if not stat.S_ISREG(status_result.st_mode):
                return None
            return ArtifactFileSnapshot(
                identity=(status_result.st_dev, status_result.st_ino),
                state=_snapshot_identity(status_result),
            )
        except (KODFCError, OSError):
            return None
        finally:
            if descriptor >= 0:
                os.close(descriptor)

    def get_schema(self, name: str, version: str | None = None) -> dict[str, Any]:
        """번들된 KODFC JSON Schema를 반환한다."""

        if name not in available_schemas():
            choices = ", ".join(available_schemas())
            raise KODFCError(f"SCHEMA_NOT_FOUND: name은 {choices} 중 하나여야 합니다.")
        return copy.deepcopy(load_schema(name, version))

    def dataset_access_types(self) -> dict[str, str | None]:
        """모든 dataset_id의 카탈로그 ``access.type``을 돌려준다.

        검색 결과 수 제한 없이 전체 ID를 대조해야 하는 ledger validator가 쓴다.
        """

        return {
            dataset_id: _nested_text(entry, "access", "type")
            for dataset_id, entry in self._index.items()
        }

    def get_taxonomy(self) -> dict[str, Any]:
        """출처, 도메인, 모달리티와 태스크 분류체계를 반환한다."""

        return {
            "sources": copy.deepcopy(self._sources),
            "taxonomy": copy.deepcopy(self._taxonomy),
        }


def card_subject_is_stale(card: dict[str, Any], entry: CatalogEntry) -> bool:
    """0.2.0 카드의 ``subject``가 현재 카탈로그 항목과 다르면 ``True``.

    0.1.0 카드에는 기준 항목 기록이 없으므로 대상이 아니다.
    """

    if card.get("schema_version") != "0.2.0":
        return False
    subject = card.get("subject")
    return (
        not isinstance(subject, dict)
        or subject.get("catalog_schema_version") != entry.get("schema_version")
        or subject.get("catalog_entry_sha256") != catalog_entry_digest(entry)
    )


def _has_dataset_issues(
    issues: tuple[ValidationIssue, ...],
    *,
    dataset_id: str,
) -> bool:
    prefix = f"{dataset_id}."
    return any(
        issue.location == dataset_id or issue.location.startswith(prefix) for issue in issues
    )


def _with_card_snapshot_integrity(
    decision: AcceptanceDecision,
    *,
    stable: bool,
) -> AcceptanceDecision:
    """최종 카드 경로 재검사 결과를 Fitness Card 판정에 반영한다."""

    from kodfc.program.acceptance import AcceptanceCheck, AcceptanceDecision

    checks = tuple(
        AcceptanceCheck(
            code=check.code,
            status="failed",
            message="artifact 검사 중 카드 파일 스냅샷이 변경되었습니다.",
        )
        if check.code == "CARD_REPOSITORY_INTEGRITY" and not stable
        else check
        for check in decision.checks
    )
    return AcceptanceDecision(
        item_id=decision.item_id,
        checks=(
            *checks,
            AcceptanceCheck(
                code="CARD_SNAPSHOT_STABILITY",
                status="passed" if stable else "failed",
                message=(
                    "artifact 검사 후 카드 경로가 같은 파일 스냅샷을 가리킵니다."
                    if stable
                    else "artifact 검사 중 카드 파일 스냅샷이 변경되었습니다."
                ),
            ),
        ),
    )


def normalize_sources_document(document: dict[str, Any]) -> dict[str, Any]:
    if set(document) != SOURCE_DOCUMENT_FIELDS:
        raise _public_metadata_error("제공처 목록")
    if document.get("schema_version") != PUBLIC_METADATA_SCHEMA_VERSION:
        raise _public_metadata_error("제공처 목록")

    source_items = document.get("sources")
    if not isinstance(source_items, list) or len(source_items) > MAX_PUBLIC_SOURCES:
        raise _public_metadata_error("제공처 목록")

    normalized_sources: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for item in source_items:
        if not isinstance(item, dict) or set(item) != SOURCE_ITEM_FIELDS:
            raise _public_metadata_error("제공처 목록")
        source_id = _public_text(item, "id", max_length=128)
        name = _public_text(item, "name", max_length=200)
        homepage_value = _public_text(item, "homepage", max_length=2_048)
        kind = _public_text(item, "kind", max_length=64)
        if (
            not DATASET_ID_PATTERN.fullmatch(source_id)
            or not TAXONOMY_VALUE_PATTERN.fullmatch(kind)
            or source_id in seen_ids
        ):
            raise _public_metadata_error("제공처 목록")
        try:
            homepage = validate_public_url(homepage_value, field="source homepage")
        except UnsafeURLError as error:
            raise _public_metadata_error("제공처 목록") from error
        seen_ids.add(source_id)
        normalized_sources.append(
            {
                "id": source_id,
                "name": name,
                "homepage": homepage,
                "kind": kind,
            }
        )

    return {
        "schema_version": PUBLIC_METADATA_SCHEMA_VERSION,
        "sources": normalized_sources,
    }


def normalize_taxonomy_document(document: dict[str, Any]) -> dict[str, Any]:
    if set(document) != TAXONOMY_DOCUMENT_FIELDS:
        raise _public_metadata_error("분류체계")
    if document.get("schema_version") != PUBLIC_METADATA_SCHEMA_VERSION:
        raise _public_metadata_error("분류체계")

    normalized: dict[str, Any] = {"schema_version": PUBLIC_METADATA_SCHEMA_VERSION}
    for field in ("modalities", "tasks", "domains"):
        values = document.get(field)
        if not isinstance(values, list) or len(values) > MAX_TAXONOMY_VALUES:
            raise _public_metadata_error("분류체계")
        normalized_values: list[str] = []
        seen_values: set[str] = set()
        for value in values:
            if (
                not isinstance(value, str)
                or not TAXONOMY_VALUE_PATTERN.fullmatch(value)
                or value in seen_values
            ):
                raise _public_metadata_error("분류체계")
            seen_values.add(value)
            normalized_values.append(value)
        normalized[field] = normalized_values
    return normalized


def _public_text(
    document: dict[object, object],
    key: str,
    *,
    max_length: int,
) -> str:
    value = document.get(key)
    if (
        not isinstance(value, str)
        or not value
        or len(value) > max_length
        or not value.isprintable()
    ):
        raise _public_metadata_error("공개 메타데이터")
    return value


def _public_metadata_error(label: str) -> KODFCError:
    return KODFCError(f"REPOSITORY_INVALID: {label} 구조가 공개 허용목록과 일치하지 않습니다.")


def _secure_open_flags(*, directory: bool = False) -> int:
    """공용 no-follow flag를 쓰되 저장소 서비스의 오류 계약(``KODFCError``)으로 바꾼다.

    공용 flag는 일반 파일에 ``O_NONBLOCK``을 더하므로 카드 경로에 FIFO가 있어도 열기에서
    멈추지 않는다.
    """

    try:
        return secure_open_flags(directory=directory)
    except OSError:
        raise KODFCError(
            "REPOSITORY_INVALID: 안전한 저장소 파일 열기를 지원하지 않는 환경입니다."
        ) from None


def _open_repository_root(path: Path) -> int:
    flags = _secure_open_flags(directory=True)
    descriptor = -1
    try:
        initial = path.lstat()
        if not stat.S_ISDIR(initial.st_mode):
            raise KODFCError("REPOSITORY_NOT_FOUND: 지정한 저장소 루트를 찾을 수 없습니다.")
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if not stat.S_ISDIR(opened.st_mode) or (opened.st_dev, opened.st_ino) != (
            initial.st_dev,
            initial.st_ino,
        ):
            raise KODFCError("REPOSITORY_INVALID: 저장소 루트가 검사 중 변경되었습니다.")
        return descriptor
    except KODFCError:
        if descriptor >= 0:
            os.close(descriptor)
        raise
    except FileNotFoundError as error:
        if descriptor >= 0:
            os.close(descriptor)
        raise KODFCError("REPOSITORY_NOT_FOUND: 지정한 저장소 루트를 찾을 수 없습니다.") from error
    except OSError as error:
        if descriptor >= 0:
            os.close(descriptor)
        raise KODFCError("REPOSITORY_INVALID: 저장소 루트를 안전하게 열 수 없습니다.") from error


def _open_child_directory(
    parent_descriptor: int,
    name: str,
    *,
    missing_code: str,
) -> int:
    descriptor = -1
    try:
        descriptor = os.open(
            name,
            _secure_open_flags(directory=True),
            dir_fd=parent_descriptor,
        )
        if not stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise KODFCError(f"{missing_code}: 필수 디렉터리를 찾을 수 없습니다.")
        return descriptor
    except KODFCError:
        if descriptor >= 0:
            os.close(descriptor)
        raise
    except FileNotFoundError as error:
        if descriptor >= 0:
            os.close(descriptor)
        raise KODFCError(f"{missing_code}: 필수 디렉터리를 찾을 수 없습니다.") from error
    except OSError as error:
        if descriptor >= 0:
            os.close(descriptor)
        raise KODFCError(
            "REPOSITORY_INVALID: 저장소 디렉터리를 안전하게 열 수 없습니다."
        ) from error


def _open_relative_file(directory_descriptor: int, parts: tuple[str, ...]) -> int:
    if not parts or any(part in {"", ".", ".."} or "/" in part or "\\" in part for part in parts):
        raise KODFCError("REPOSITORY_INVALID: 안전하지 않은 저장소 상대경로입니다.")

    current_descriptor = os.dup(directory_descriptor)
    try:
        for component in parts[:-1]:
            next_descriptor = os.open(
                component,
                _secure_open_flags(directory=True),
                dir_fd=current_descriptor,
            )
            if not stat.S_ISDIR(os.fstat(next_descriptor).st_mode):
                os.close(next_descriptor)
                raise OSError("not a directory")
            os.close(current_descriptor)
            current_descriptor = next_descriptor
        return os.open(
            parts[-1],
            _secure_open_flags() | getattr(os, "O_NONBLOCK", 0),
            dir_fd=current_descriptor,
        )
    finally:
        os.close(current_descriptor)


def _discover_card_paths(
    cards_descriptor: int,
) -> tuple[set[str], tuple[ValidationIssue, ...]]:
    """고정된 cards 디렉터리 FD 아래의 카드 후보를 안전하게 열거한다."""

    discovered: set[str] = set()
    issues: list[ValidationIssue] = []
    stack: list[tuple[int, tuple[str, ...], int]] = [(os.dup(cards_descriptor), (), 0)]
    try:
        while stack:
            directory_descriptor, relative_parts, depth = stack.pop()
            try:
                try:
                    names = sorted(os.listdir(directory_descriptor))
                except OSError:
                    issues.append(
                        ValidationIssue(
                            location="cards",
                            message="카드 디렉터리 내용을 안전하게 열거할 수 없습니다.",
                        )
                    )
                    continue
                for name in names:
                    if name in {".", ".."} or "/" in name or "\\" in name:
                        issues.append(
                            ValidationIssue(
                                location="cards",
                                message="안전하지 않은 카드 저장소 항목을 발견했습니다.",
                            )
                        )
                        continue
                    try:
                        status_result = os.stat(
                            name,
                            dir_fd=directory_descriptor,
                            follow_symlinks=False,
                        )
                    except OSError:
                        issues.append(
                            ValidationIssue(
                                location="cards",
                                message="카드 저장소 항목을 안전하게 확인할 수 없습니다.",
                            )
                        )
                        continue

                    if stat.S_ISLNK(status_result.st_mode):
                        issues.append(
                            ValidationIssue(
                                location="cards",
                                message="카드 저장소의 심볼릭 링크는 지원하지 않습니다.",
                            )
                        )
                        continue

                    if stat.S_ISDIR(status_result.st_mode):
                        if depth >= MAX_CARD_DIRECTORY_DEPTH or not DATASET_ID_PATTERN.fullmatch(
                            name
                        ):
                            issues.append(
                                ValidationIssue(
                                    location="cards",
                                    message="지원하지 않는 카드 디렉터리 구조를 발견했습니다.",
                                )
                            )
                            continue
                        try:
                            child_descriptor = os.open(
                                name,
                                _secure_open_flags(directory=True),
                                dir_fd=directory_descriptor,
                            )
                            if not stat.S_ISDIR(os.fstat(child_descriptor).st_mode):
                                os.close(child_descriptor)
                                raise OSError("not a directory")
                        except OSError:
                            issues.append(
                                ValidationIssue(
                                    location="cards",
                                    message="카드 디렉터리를 안전하게 열 수 없습니다.",
                                )
                            )
                            continue
                        stack.append(
                            (
                                child_descriptor,
                                (*relative_parts, name),
                                depth + 1,
                            )
                        )
                        continue

                    suffix = PurePosixPath(name).suffix.casefold()
                    if suffix not in CARD_SUFFIXES:
                        continue
                    if not stat.S_ISREG(status_result.st_mode) or not DATASET_ID_PATTERN.fullmatch(
                        PurePosixPath(name).stem
                    ):
                        issues.append(
                            ValidationIssue(
                                location="cards",
                                message=(
                                    "안전하지 않거나 이름이 잘못된 Fitness Card를 "
                                    + "발견했습니다."
                                ),
                            )
                        )
                        continue

                    discovered.add(PurePosixPath("cards", *relative_parts, name).as_posix())
                    if len(discovered) > MAX_CARD_FILES:
                        issues.append(
                            ValidationIssue(
                                location="cards",
                                message=(
                                    "Fitness Card 수가 허용 한도 "
                                    + f"{MAX_CARD_FILES}개를 초과합니다."
                                ),
                            )
                        )
                        return discovered, tuple(issues)
            finally:
                os.close(directory_descriptor)
    finally:
        _close_descriptors(tuple(item[0] for item in stack))

    return discovered, tuple(issues)


def _read_relative_text(
    directory_descriptor: int,
    parts: tuple[str, ...],
    *,
    max_bytes: int,
    missing_code: str,
    invalid_code: str,
    label: str,
) -> str:
    return _read_relative_text_snapshot(
        directory_descriptor,
        parts,
        max_bytes=max_bytes,
        missing_code=missing_code,
        invalid_code=invalid_code,
        label=label,
    ).content


def _read_relative_text_snapshot(
    directory_descriptor: int,
    parts: tuple[str, ...],
    *,
    max_bytes: int,
    missing_code: str,
    invalid_code: str,
    label: str,
) -> ArtifactTextSnapshot:
    descriptor = -1
    try:
        descriptor = _open_relative_file(directory_descriptor, parts)
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise KODFCError(f"{invalid_code}: {label}은 일반 파일이어야 합니다.")
        if before.st_size > max_bytes:
            raise KODFCError(f"{invalid_code}: {label}이 허용 크기를 초과합니다.")

        with os.fdopen(descriptor, "rb", closefd=True) as handle:
            descriptor = -1
            payload = handle.read(max_bytes + 1)
            after = os.fstat(handle.fileno())
        if _snapshot_identity(before) != _snapshot_identity(after):
            raise KODFCError(f"{invalid_code}: {label}이 읽는 중 변경되었습니다.")
    except KODFCError:
        raise
    except FileNotFoundError as error:
        raise KODFCError(f"{missing_code}: {label} 파일을 찾을 수 없습니다.") from error
    except OSError as error:
        raise KODFCError(f"{invalid_code}: {label}을 안전하게 읽을 수 없습니다.") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)

    if len(payload) > max_bytes:
        raise KODFCError(f"{invalid_code}: {label}이 허용 크기를 초과합니다.")
    try:
        content = payload.decode("utf-8")
    except UnicodeDecodeError as error:
        raise KODFCError(f"{invalid_code}: {label}은 UTF-8이어야 합니다.") from error
    return ArtifactTextSnapshot(
        content=content,
        identity=(after.st_dev, after.st_ino),
        state=_snapshot_identity(after),
    )


def _snapshot_identity(status_result: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        status_result.st_dev,
        status_result.st_ino,
        status_result.st_size,
        status_result.st_mtime_ns,
        status_result.st_ctime_ns,
    )


def _close_descriptors(descriptors: tuple[int, ...]) -> None:
    for descriptor in descriptors:
        try:
            os.close(descriptor)
        except OSError:
            pass


def _validate_dataset_id(dataset_id: str) -> None:
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise KODFCError("INVALID_DATASET_ID: dataset_id 형식이 올바르지 않습니다.")


def _object_ids(value: object) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {
        cast(str, item["id"])
        for item in value
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }


def _string_set(value: object) -> set[str]:
    return set(_string_list(value))


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _nested_text(entry: CatalogEntry, parent: str, child: str) -> str | None:
    value = entry.get(parent)
    if not isinstance(value, dict):
        return None
    nested = value.get(child)
    return nested if isinstance(nested, str) else None
