"""고정 저장소 경로의 사람 검토 acceptance record를 안전하게 읽고 대조한다."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final, Literal, cast

from jsonschema import Draft202012Validator, FormatChecker

from kodfc.acceptance import looks_automated_reviewer
from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import validate_public_url
from kodfc.evidence_references import is_pull_request_reference
from kodfc.json_safety import loads_finite_json
from kodfc.schema_store import load_schema
from kodfc.validation import ValidationIssue

ACCEPTANCE_RECORD_PATH: Final = "acceptance/records.jsonl"
MAX_ACCEPTANCE_RECORD_BYTES: Final = 8 * 1024 * 1024
MAX_ACCEPTANCE_RECORD_DEPTH: Final = 32
type AcceptanceRecordScope = Literal[
    "catalog",
    "fitness_card",
    "profile_execution",
    "large_profile_execution",
    "pytorch_execution",
]
type ExecutionRecordScope = Literal[
    "profile_execution",
    "large_profile_execution",
    "pytorch_execution",
]
type RecordKey = tuple[str, AcceptanceRecordScope]


class _DuplicateKeyError(ValueError):
    """JSON 객체에 중복 키가 있을 때 발생한다."""


@dataclass(frozen=True, slots=True)
class AcceptanceRecordReport:
    """고정 acceptance record 파일의 읽기·검증 결과."""

    present: bool
    checked_items: int
    record_count: int
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """파일이 없거나 모든 레코드가 유효하면 ``True``이다."""

        return not self.issues

    def as_dict(self) -> dict[str, object]:
        """결정적인 JSON 직렬화 형태를 반환한다."""

        ordered_issues = sorted(
            self.issues,
            key=lambda issue: (issue.location, issue.message),
        )
        return {
            "path": ACCEPTANCE_RECORD_PATH,
            "present": self.present,
            "checked_items": self.checked_items,
            "record_count": self.record_count,
            "issue_count": len(ordered_issues),
            "is_valid": not ordered_issues,
            "issues": [
                {"location": issue.location, "message": issue.message} for issue in ordered_issues
            ],
        }


class AcceptanceRecordRegistry:
    """스키마 검증된 레코드를 실제 카탈로그·카드 값과 한 번씩 대조한다."""

    def __init__(
        self,
        *,
        present: bool,
        checked_items: int,
        records: dict[RecordKey, dict[str, Any]],
        issues: list[ValidationIssue],
    ) -> None:
        self.present = present
        self.checked_items = checked_items
        self._records = records
        self._issues = issues
        self._syntax_is_valid = not issues
        self._semantic_results: dict[RecordKey, bool] = {}

    @property
    def report(self) -> AcceptanceRecordReport:
        """현재까지 수행한 대조를 포함한 검증 보고서를 반환한다."""

        return AcceptanceRecordReport(
            present=self.present,
            checked_items=self.checked_items,
            record_count=len(self._records),
            issues=tuple(self._issues),
        )

    def reject_unknown_dataset_ids(self, known_dataset_ids: set[str]) -> None:
        """카탈로그에 없는 dataset_id를 결정적인 순서로 거부한다."""

        for dataset_id, scope in sorted(self._records):
            if dataset_id not in known_dataset_ids:
                self._add_issue(
                    dataset_id,
                    scope,
                    "카탈로그에 존재하지 않는 dataset_id입니다.",
                )
        if self._issues:
            self._syntax_is_valid = False

    def catalog_verified(self, entry: Mapping[str, Any]) -> bool:
        """카탈로그 레코드의 선언이 현재 항목과 일치하는지 확인한다."""

        dataset_id = cast(str, entry["dataset_id"])
        key: RecordKey = (dataset_id, "catalog")
        return self._verify_once(key, lambda record: self._verify_catalog(record, entry))

    def fitness_card_verified(
        self,
        dataset_id: str,
        card: Mapping[str, Any] | None,
    ) -> bool:
        """Fitness Card 레코드의 선언이 현재 카드와 일치하는지 확인한다."""

        key: RecordKey = (dataset_id, "fitness_card")
        return self._verify_once(key, lambda record: self._verify_fitness_card(record, card))

    def dataset_ids_for_scope(self, scope: AcceptanceRecordScope) -> tuple[str, ...]:
        """지정 scope 레코드의 dataset_id를 결정적 순서로 반환한다."""

        return tuple(
            sorted(dataset_id for dataset_id, item_scope in self._records if item_scope == scope)
        )

    def execution_verified(
        self,
        dataset_id: str,
        scope: ExecutionRecordScope,
        verifier: Callable[[Mapping[str, Any]], Sequence[str]],
    ) -> bool:
        """실행 레코드의 사람 승인과 호출자가 제공한 의미 검증을 함께 수행한다."""

        key: RecordKey = (dataset_id, scope)
        return self._verify_once(
            key,
            lambda record: self._verify_execution(record, scope=scope, verifier=verifier),
        )

    def _verify_once(
        self,
        key: RecordKey,
        verifier: Any,
    ) -> bool:
        cached = self._semantic_results.get(key)
        if cached is not None:
            return cached
        record = self._records.get(key)
        if record is None or not self._syntax_is_valid:
            self._semantic_results[key] = False
            return False
        issue_count = len(self._issues)
        verifier(record)
        result = len(self._issues) == issue_count
        self._semantic_results[key] = result
        return result

    def _verify_catalog(
        self,
        record: Mapping[str, Any],
        entry: Mapping[str, Any],
    ) -> None:
        dataset_id = cast(str, record["dataset_id"])
        assertions = cast(Mapping[str, Any], record["assertions"])
        provenance = cast(Mapping[str, Any], record["provenance"])
        source = entry.get("source")
        catalog_provenance = entry.get("provenance")
        source_mapping = cast(Mapping[str, Any], source) if isinstance(source, Mapping) else {}
        catalog_provenance_mapping = (
            cast(Mapping[str, Any], catalog_provenance)
            if isinstance(catalog_provenance, Mapping)
            else {}
        )

        if assertions.get("status") != entry.get("status"):
            self._add_issue(
                dataset_id,
                "catalog",
                "assertions.status가 현재 카탈로그 status와 일치하지 않습니다.",
            )
        official_source_url = assertions.get("official_source_url")
        source_urls = catalog_provenance_mapping.get("source_urls")
        if (
            official_source_url != source_mapping.get("dataset_url")
            or not isinstance(source_urls, list)
            or official_source_url not in source_urls
        ):
            self._add_issue(
                dataset_id,
                "catalog",
                (
                    "assertions.official_source_url은 현재 source.dataset_url과 같고 "
                    "provenance.source_urls에도 포함되어야 합니다."
                ),
            )
        if assertions.get("verified_at") != catalog_provenance_mapping.get("last_verified_at"):
            self._add_issue(
                dataset_id,
                "catalog",
                "assertions.verified_at이 현재 provenance.last_verified_at과 일치하지 않습니다.",
            )
        self._verify_people_and_provenance(
            dataset_id=dataset_id,
            scope="catalog",
            reviewer=assertions.get("reviewer"),
            reviewed_at=assertions.get("verified_at"),
            provenance=provenance,
        )
        self._verify_public_url(
            dataset_id,
            "catalog",
            official_source_url,
            field="assertions.official_source_url",
        )

    def _verify_fitness_card(
        self,
        record: Mapping[str, Any],
        card: Mapping[str, Any] | None,
    ) -> None:
        dataset_id = cast(str, record["dataset_id"])
        assertions = cast(Mapping[str, Any], record["assertions"])
        provenance = cast(Mapping[str, Any], record["provenance"])
        if card is None:
            self._add_issue(
                dataset_id,
                "fitness_card",
                "연결되고 스키마가 유효한 Fitness Card가 없습니다.",
            )
            return

        review = card.get("review")
        review_mapping = cast(Mapping[str, Any], review) if isinstance(review, Mapping) else {}
        reviewer = assertions.get("reviewer")
        reviewers = review_mapping.get("reviewers")
        if assertions.get("status") != review_mapping.get("status"):
            self._add_issue(
                dataset_id,
                "fitness_card",
                "assertions.status가 현재 review.status와 일치하지 않습니다.",
            )
        if assertions.get("reviewed_at") != review_mapping.get("reviewed_at"):
            self._add_issue(
                dataset_id,
                "fitness_card",
                "assertions.reviewed_at이 현재 review.reviewed_at과 일치하지 않습니다.",
            )
        if not isinstance(reviewers, list) or reviewer not in reviewers:
            self._add_issue(
                dataset_id,
                "fitness_card",
                "assertions.reviewer가 현재 review.reviewers에 기록되어 있지 않습니다.",
            )
        self._verify_people_and_provenance(
            dataset_id=dataset_id,
            scope="fitness_card",
            reviewer=reviewer,
            reviewed_at=assertions.get("reviewed_at"),
            provenance=provenance,
        )

    def _verify_execution(
        self,
        record: Mapping[str, Any],
        *,
        scope: ExecutionRecordScope,
        verifier: Callable[[Mapping[str, Any]], Sequence[str]],
    ) -> None:
        dataset_id = cast(str, record["dataset_id"])
        assertions = cast(Mapping[str, Any], record["assertions"])
        provenance = cast(Mapping[str, Any], record["provenance"])
        reviewed_at = assertions.get("reviewed_at")
        self._verify_people_and_provenance(
            dataset_id=dataset_id,
            scope=scope,
            reviewer=assertions.get("reviewer"),
            reviewed_at=reviewed_at,
            provenance=provenance,
        )
        for message in verifier(record):
            self._add_issue(dataset_id, scope, message)

    def _verify_people_and_provenance(
        self,
        *,
        dataset_id: str,
        scope: AcceptanceRecordScope,
        reviewer: object,
        reviewed_at: object,
        provenance: Mapping[str, Any],
    ) -> None:
        if not _is_human_identity(reviewer):
            self._add_issue(
                dataset_id,
                scope,
                "자동화 reviewer 토큰은 실제 사람 검토 근거로 사용할 수 없습니다.",
            )
        owner = provenance.get("owner")
        if not _is_human_identity(owner):
            self._add_issue(
                dataset_id,
                scope,
                "자동화 토큰 또는 빈 값은 owner 승인 주체로 사용할 수 없습니다.",
            )

        approved_at = provenance.get("approved_at")
        if isinstance(reviewed_at, str) and isinstance(approved_at, str):
            try:
                if date.fromisoformat(approved_at[:10]) < date.fromisoformat(reviewed_at):
                    self._add_issue(
                        dataset_id,
                        scope,
                        "provenance.approved_at은 검토·확인 날짜보다 빠를 수 없습니다.",
                    )
            except ValueError:
                # JSON Schema format 검사가 날짜 형식 오류를 이미 보고한다.
                pass

        evidence = provenance.get("evidence")
        evidence_mapping = (
            cast(Mapping[str, Any], evidence) if isinstance(evidence, Mapping) else {}
        )
        self._verify_public_url(
            dataset_id,
            scope,
            evidence_mapping.get("reference"),
            field="provenance.evidence.reference",
        )
        if not is_pull_request_reference(evidence_mapping.get("reference")):
            self._add_issue(
                dataset_id,
                scope,
                (
                    "provenance.evidence.reference는 실제 pull 또는 merge request 형태의 "
                    "공개 HTTPS URL이어야 합니다."
                ),
            )

    def _verify_public_url(
        self,
        dataset_id: str,
        scope: AcceptanceRecordScope,
        value: object,
        *,
        field: str,
    ) -> None:
        if not isinstance(value, str):
            return
        try:
            validate_public_url(value, field=field)
        except NormalizationError as error:
            self._add_issue(dataset_id, scope, str(error))

    def _add_issue(
        self,
        dataset_id: str,
        scope: AcceptanceRecordScope,
        message: str,
    ) -> None:
        self._issues.append(
            ValidationIssue(
                location=f"{ACCEPTANCE_RECORD_PATH}:{dataset_id}.{scope}",
                message=message,
            )
        )


def load_acceptance_records(
    repository_root: Path,
    *,
    known_dataset_ids: set[str],
) -> AcceptanceRecordRegistry:
    """고정 경로의 record JSONL을 안전한 descriptor로 읽고 스키마 검증한다."""

    present, content, read_issue = _read_fixed_record_snapshot(repository_root)
    if read_issue is not None:
        return AcceptanceRecordRegistry(
            present=present,
            checked_items=0,
            records={},
            issues=[read_issue],
        )
    if content is None:
        return AcceptanceRecordRegistry(
            present=False,
            checked_items=0,
            records={},
            issues=[],
        )

    checked_items, records, issues = _parse_records(content)
    registry = AcceptanceRecordRegistry(
        present=True,
        checked_items=checked_items,
        records=records,
        issues=issues,
    )
    registry.reject_unknown_dataset_ids(known_dataset_ids)
    return registry


def _parse_records(
    content: str,
) -> tuple[int, dict[RecordKey, dict[str, Any]], list[ValidationIssue]]:
    validator = Draft202012Validator(
        load_schema("acceptance-record"),
        format_checker=FormatChecker(),
    )
    records: dict[RecordKey, dict[str, Any]] = {}
    issues: list[ValidationIssue] = []
    checked_items = 0

    for line_number, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        checked_items += 1
        location = f"{ACCEPTANCE_RECORD_PATH}:line {line_number}"
        try:
            instance = loads_finite_json(line, object_pairs_hook=_unique_json_object)
            _ensure_document_depth(instance)
        except (_DuplicateKeyError, ValueError, RecursionError) as error:
            issues.append(
                ValidationIssue(
                    location=location,
                    message=f"acceptance record JSON을 안전하게 해석할 수 없습니다: {error}",
                )
            )
            continue

        schema_errors = sorted(
            validator.iter_errors(instance),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
        for schema_error in schema_errors:
            path = ".".join(str(part) for part in schema_error.absolute_path) or "$"
            issues.append(
                ValidationIssue(
                    location=f"{location}:{path}",
                    message=(
                        f"acceptance record 스키마와 일치하지 않습니다: {schema_error.message}"
                    ),
                )
            )
        if schema_errors or not isinstance(instance, dict):
            continue

        record = cast(dict[str, Any], instance)
        dataset_id = cast(str, record["dataset_id"])
        scope = cast(AcceptanceRecordScope, record["scope"])
        key = (dataset_id, scope)
        if key in records:
            issues.append(
                ValidationIssue(
                    location=f"{location}:dataset_id",
                    message=(f"dataset_id와 scope 조합이 중복됩니다: {dataset_id}.{scope}"),
                )
            )
            continue
        records[key] = record

    return checked_items, records, issues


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
        if depth > MAX_ACCEPTANCE_RECORD_DEPTH:
            raise ValueError(
                f"문서 중첩 깊이는 {MAX_ACCEPTANCE_RECORD_DEPTH}단계를 초과할 수 없습니다."
            )
        if isinstance(current, dict):
            stack.extend((child, depth + 1) for child in current.values())
        elif isinstance(current, list):
            stack.extend((child, depth + 1) for child in current)


def _read_fixed_record_snapshot(
    repository_root: Path,
) -> tuple[bool, str | None, ValidationIssue | None]:
    root_descriptor = -1
    acceptance_descriptor = -1
    record_descriptor = -1
    present = False
    try:
        flags = _secure_open_flags(directory=True)
        initial = repository_root.lstat()
        root_descriptor = os.open(repository_root, flags)
        opened = os.fstat(root_descriptor)
        if not stat.S_ISDIR(opened.st_mode) or _identity(initial) != _identity(opened):
            raise OSError("저장소 루트가 읽는 중 변경되었습니다.")
        try:
            acceptance_descriptor = os.open(
                "acceptance",
                _secure_open_flags(directory=True),
                dir_fd=root_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        try:
            record_descriptor = os.open(
                "records.jsonl",
                _secure_open_flags(),
                dir_fd=acceptance_descriptor,
            )
        except FileNotFoundError:
            return False, None, None
        present = True
        before = os.fstat(record_descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise OSError("acceptance record는 일반 파일이어야 합니다.")
        if before.st_size > MAX_ACCEPTANCE_RECORD_BYTES:
            raise OSError(
                f"acceptance record가 {MAX_ACCEPTANCE_RECORD_BYTES}바이트 한도를 초과합니다."
            )
        with os.fdopen(record_descriptor, "rb", closefd=True) as handle:
            record_descriptor = -1
            payload = handle.read(MAX_ACCEPTANCE_RECORD_BYTES + 1)
            after = os.fstat(handle.fileno())
        if len(payload) > MAX_ACCEPTANCE_RECORD_BYTES:
            raise OSError(
                f"acceptance record가 {MAX_ACCEPTANCE_RECORD_BYTES}바이트 한도를 초과합니다."
            )
        if _identity(before) != _identity(after):
            raise OSError("acceptance record가 읽는 중 변경되었습니다.")
        return True, payload.decode("utf-8"), None
    except (OSError, UnicodeDecodeError) as error:
        return (
            present,
            None,
            ValidationIssue(
                location=ACCEPTANCE_RECORD_PATH,
                message=f"acceptance record를 안전하게 읽을 수 없습니다: {error}",
            ),
        )
    finally:
        for descriptor in (record_descriptor, acceptance_descriptor, root_descriptor):
            if descriptor >= 0:
                os.close(descriptor)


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


def _identity(status_result: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        status_result.st_dev,
        status_result.st_ino,
        status_result.st_mode,
        status_result.st_size,
        status_result.st_mtime_ns,
    )


def _is_human_identity(value: object) -> bool:
    return (
        isinstance(value, str)
        and value == value.strip()
        and bool(value)
        and not looks_automated_reviewer(value)
    )
