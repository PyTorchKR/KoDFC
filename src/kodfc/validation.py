"""카탈로그와 Fitness Card 검증."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any, cast

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.protocols import Validator
from yaml.nodes import MappingNode, Node, SequenceNode

from kodfc.artifact_paths import PROFILE_SUFFIXES, PYTORCH_SUFFIXES, inspect_artifact_path
from kodfc.errors import UnsafeURLError
from kodfc.identities import is_human_identity
from kodfc.json_safety import (
    DocumentDepthError,
    DuplicateJSONKeyError,
    ensure_document_depth,
    ensure_finite_numbers,
    iter_jsonl_lines,
    loads_finite_json,
    unique_json_object,
)
from kodfc.profile_invariants import validate_profile_report_invariants
from kodfc.pytorch_run_invariants import validate_pytorch_run_report_invariants
from kodfc.schema_store import document_schema_version, load_schema, schema_versions
from kodfc.urls import validate_public_url

MAX_CATALOG_BYTES = 64 * 1024 * 1024
MAX_CARD_BYTES = 16 * 1024 * 1024
MAX_PROFILE_REPORT_BYTES = 16 * 1024 * 1024
MAX_PYTORCH_RUN_REPORT_BYTES = 4 * 1024 * 1024
MAX_DOCUMENT_DEPTH = 100


class DuplicateKeyError(ValueError):
    """JSON/YAML 문서에서 중복 키를 발견했을 때 발생한다."""


class UnsupportedYamlAliasError(ValueError):
    """공유 또는 재귀 YAML alias를 발견했을 때 발생한다."""


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """스키마 검증에서 발견한 한 가지 문제."""

    location: str
    message: str


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """파일 하나에 대한 검증 결과."""

    checked_items: int
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        """문제가 없으면 ``True``를 반환한다."""

        return not self.issues


def _format_path(path: Iterable[object]) -> str:
    parts = [str(part) for part in path]
    return ".".join(parts) if parts else "$"


def _validate_instance(
    instance: object,
    *,
    schema_name: str,
    prefix: str = "",
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    supported = schema_versions(schema_name)
    version = document_schema_version(schema_name, instance)
    declared = instance.get("schema_version") if isinstance(instance, dict) else None
    if version is None and isinstance(declared, str) and len(supported) > 1:
        # 여러 버전이 있는 스키마는 선언한 버전으로만 검증한다. 모르는 버전은 추측하지 않는다.
        location = f"{prefix}:schema_version" if prefix else "schema_version"
        return [
            ValidationIssue(
                location=location,
                message=(
                    f"지원하지 않는 schema_version입니다: {declared!r}. "
                    f"지원 버전: {', '.join(supported)}"
                ),
            )
        ]
    validator = _schema_validator(schema_name, version or supported[-1])
    for error in sorted(
        validator.iter_errors(cast(Any, instance)), key=lambda item: list(item.path)
    ):
        location = _format_path(error.path)
        if prefix:
            location = f"{prefix}:{location}"
        issues.append(ValidationIssue(location=location, message=error.message))
    return issues


@cache
def _schema_validator(schema_name: str, version: str) -> Validator:
    return Draft202012Validator(load_schema(schema_name, version), format_checker=FormatChecker())


def _read_text_limited(path: Path, *, max_bytes: int) -> str:
    size = path.stat().st_size
    if size > max_bytes:
        raise OSError(f"파일 크기가 허용 한도 {max_bytes}바이트를 초과합니다.")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        # 호출자는 OSError를 ValidationIssue로 바꾼다. CP949 같은 입력도 같은 경로로 보고한다.
        raise OSError("UTF-8 텍스트가 아닙니다. 파일 인코딩을 확인하세요.") from error


def _ensure_unique_yaml_keys(
    node: Node,
    *,
    location: str = "$",
    seen_nodes: set[int] | None = None,
) -> None:
    seen_nodes = seen_nodes if seen_nodes is not None else set()
    node_identity = id(node)
    if node_identity in seen_nodes:
        raise UnsupportedYamlAliasError("YAML alias는 지원하지 않습니다.")
    seen_nodes.add(node_identity)

    if isinstance(node, MappingNode):
        seen: set[str] = set()
        for key_node, value_node in node.value:
            key = getattr(key_node, "value", None)
            if isinstance(key, str):
                if key in seen:
                    raise DuplicateKeyError(f"{location}의 중복 YAML 키: {key}")
                seen.add(key)
                child_location = f"{location}.{key}"
            else:
                child_location = location
            _ensure_unique_yaml_keys(
                value_node,
                location=child_location,
                seen_nodes=seen_nodes,
            )
    elif isinstance(node, SequenceNode):
        for index, child in enumerate(node.value):
            _ensure_unique_yaml_keys(
                child,
                location=f"{location}.{index}",
                seen_nodes=seen_nodes,
            )


def parse_and_validate_catalog_content(
    content: str,
) -> tuple[list[dict[str, Any]], ValidationReport]:
    """한 번 읽은 JSONL 문자열을 파싱하고 v0.1 스키마로 검증한다.

    반환된 항목과 검증 결과는 동일한 ``content`` 스냅샷에서 만들어진다.
    """

    entries: list[dict[str, Any]] = []
    issues: list[ValidationIssue] = []
    checked_items = 0
    seen_dataset_ids: dict[str, int] = {}

    for line_number, line in iter_jsonl_lines(content):
        if not line.strip():
            continue
        checked_items += 1
        try:
            instance = loads_finite_json(line, object_pairs_hook=unique_json_object)
        except DuplicateJSONKeyError as error:
            issues.append(
                ValidationIssue(
                    location=f"line {line_number}",
                    message=f"JSON 객체 키가 중복됩니다: 중복 JSON 키: {error.key}",
                )
            )
            continue
        except RecursionError:
            issues.append(
                ValidationIssue(
                    location=f"line {line_number}",
                    message="JSON 문서의 중첩 깊이가 너무 큽니다.",
                )
            )
            continue
        except ValueError as error:
            issues.append(
                ValidationIssue(
                    location=f"line {line_number}",
                    message=f"JSON을 해석할 수 없습니다: {error}",
                )
            )
            continue
        try:
            ensure_document_depth(instance, max_depth=MAX_DOCUMENT_DEPTH)
        except DocumentDepthError as error:
            issues.append(ValidationIssue(location=f"line {line_number}", message=str(error)))
            continue
        issues.extend(
            _validate_instance(instance, schema_name="catalog", prefix=f"line {line_number}")
        )
        if not isinstance(instance, dict):
            continue
        entry = cast(dict[str, Any], instance)
        entries.append(entry)
        issues.extend(_validate_catalog_public_urls(entry, line_number=line_number))

        dataset_id = entry.get("dataset_id")
        if isinstance(dataset_id, str):
            first_line = seen_dataset_ids.get(dataset_id)
            if first_line is not None:
                issues.append(
                    ValidationIssue(
                        location=f"line {line_number}:dataset_id",
                        message=f"dataset_id가 line {first_line}과 중복됩니다: {dataset_id}",
                    )
                )
            else:
                seen_dataset_ids[dataset_id] = line_number

        card_path = entry.get("card_path")
        if isinstance(card_path, str) and not _is_safe_card_path(card_path):
            issues.append(
                ValidationIssue(
                    location=f"line {line_number}:card_path",
                    message="card_path는 cards/ 아래의 안전한 YAML 또는 JSON 상대경로여야 합니다.",
                )
            )

    return entries, ValidationReport(checked_items=checked_items, issues=tuple(issues))


def validate_catalog_file(path: Path) -> ValidationReport:
    """JSONL 카탈로그의 각 행을 v0.1 스키마로 검증한다."""

    try:
        content = _read_text_limited(path, max_bytes=MAX_CATALOG_BYTES)
    except OSError as error:
        return ValidationReport(
            checked_items=0,
            issues=(ValidationIssue(location=str(path), message=str(error)),),
        )
    _, report = parse_and_validate_catalog_content(content)
    return report


def _is_safe_card_path(value: str) -> bool:
    candidate = PurePosixPath(value)
    return (
        not candidate.is_absolute()
        and candidate.parts[:1] == ("cards",)
        and ".." not in candidate.parts
        and candidate.suffix.casefold() in {".yaml", ".yml", ".json"}
    )


def _validate_catalog_public_urls(
    entry: dict[str, object],
    *,
    line_number: int,
) -> list[ValidationIssue]:
    locations: list[tuple[str, object]] = []
    source = entry.get("source")
    access = entry.get("access")
    license_document = entry.get("license")
    provenance = entry.get("provenance")
    if isinstance(source, dict):
        locations.append(("source.dataset_url", source.get("dataset_url")))
    if isinstance(access, dict):
        locations.extend(
            (
                ("access.public_sample_url", access.get("public_sample_url")),
                ("access.instructions_url", access.get("instructions_url")),
            )
        )
    if isinstance(license_document, dict):
        locations.append(("license.url", license_document.get("url")))
    if isinstance(provenance, dict):
        source_urls = provenance.get("source_urls")
        if isinstance(source_urls, list):
            locations.extend(
                (f"provenance.source_urls.{index}", value)
                for index, value in enumerate(source_urls)
            )

    issues: list[ValidationIssue] = []
    for location, value in locations:
        if not isinstance(value, str):
            continue
        try:
            validate_public_url(value, field=location)
        except UnsafeURLError as error:
            issues.append(
                ValidationIssue(
                    location=f"line {line_number}:{location}",
                    message=str(error),
                )
            )
    return issues


def load_card_document(path: Path) -> object:
    """YAML 또는 JSON Fitness Card 문서를 파싱한다."""

    content = _read_text_limited(path, max_bytes=MAX_CARD_BYTES)
    if path.suffix.casefold() == ".json":
        return loads_finite_json(content, object_pairs_hook=unique_json_object)
    return load_yaml_document(path, content=content)


def load_yaml_document(
    path: Path,
    *,
    max_bytes: int = MAX_CARD_BYTES,
    content: str | None = None,
) -> object:
    """중복 키와 YAML alias를 거부하며 YAML 문서를 읽는다."""

    yaml_content = content if content is not None else _read_text_limited(path, max_bytes=max_bytes)
    loader: Any = yaml.SafeLoader(yaml_content)
    try:
        yaml_node = loader.get_single_node()
        if yaml_node is None:
            document = None
        else:
            _ensure_unique_yaml_keys(yaml_node)
            document = cast(object, loader.construct_document(yaml_node))
    finally:
        loader.dispose()
    ensure_document_depth(document, max_depth=MAX_DOCUMENT_DEPTH)
    ensure_finite_numbers(document)
    return document


def _evidence_reference_locations(card: dict[str, Any]) -> Iterable[tuple[str, object]]:
    for section_name in ("access", "usage_rights", "documentation"):
        section = card.get(section_name)
        if isinstance(section, dict):
            yield f"{section_name}.evidence_refs", section.get("evidence_refs")

    data_profile = card.get("data_profile")
    if isinstance(data_profile, dict):
        observations = data_profile.get("observations")
        if isinstance(observations, list):
            for index, observation in enumerate(observations):
                if isinstance(observation, dict):
                    yield (
                        f"data_profile.observations.{index}.evidence_refs",
                        observation.get("evidence_refs"),
                    )

    quality_signals = card.get("quality_signals")
    if isinstance(quality_signals, dict):
        findings = quality_signals.get("findings")
        if isinstance(findings, list):
            for index, finding in enumerate(findings):
                if isinstance(finding, dict):
                    yield (
                        f"quality_signals.findings.{index}.evidence_refs",
                        finding.get("evidence_refs"),
                    )


def _validate_evidence_integrity(card: object) -> list[ValidationIssue]:
    if not isinstance(card, dict):
        return []

    evidence_ids: set[str] = set()
    issues: list[ValidationIssue] = []
    review = card.get("review")
    evidence = review.get("evidence") if isinstance(review, dict) else None
    if isinstance(evidence, list):
        for index, item in enumerate(evidence):
            if not isinstance(item, dict):
                continue
            evidence_id = item.get("id")
            if not isinstance(evidence_id, str):
                continue
            if evidence_id in evidence_ids:
                issues.append(
                    ValidationIssue(
                        location=f"review.evidence.{index}.id",
                        message=f"근거 ID가 중복됩니다: {evidence_id}",
                    )
                )
            evidence_ids.add(evidence_id)

    for location, references in _evidence_reference_locations(cast(dict[str, Any], card)):
        if not isinstance(references, list):
            continue
        for index, reference in enumerate(references):
            if isinstance(reference, str) and reference not in evidence_ids:
                issues.append(
                    ValidationIssue(
                        location=f"{location}.{index}",
                        message=f"존재하지 않는 근거 ID를 참조합니다: {reference}",
                    )
                )
    return issues


def _validate_card_public_urls(card: object) -> list[ValidationIssue]:
    if not isinstance(card, dict):
        return []
    issues: list[ValidationIssue] = []
    references = card.get("references")
    if isinstance(references, list):
        for index, reference in enumerate(references):
            if not isinstance(reference, dict):
                continue
            value = reference.get("url")
            if not isinstance(value, str):
                continue
            try:
                validate_public_url(value, field="references.url")
            except UnsafeURLError as error:
                issues.append(
                    ValidationIssue(
                        location=f"references.{index}.url",
                        message=str(error),
                    )
                )
    return issues


def _validate_card_artifact_paths(card: object) -> list[ValidationIssue]:
    """카드의 로컬 artifact 참조를 파일 시스템 접근 없이 검증한다."""

    if not isinstance(card, dict):
        return []
    dataset_id = card.get("dataset_id")
    if not isinstance(dataset_id, str):
        return []

    issues: list[ValidationIssue] = []
    review = card.get("review")
    evidence = review.get("evidence") if isinstance(review, dict) else None
    if isinstance(evidence, list):
        expected_prefix = ("reports", "profiles", dataset_id)
        for index, item in enumerate(evidence):
            if not isinstance(item, dict) or item.get("type") != "local_profile":
                continue
            uri = item.get("uri")
            if uri is None:
                continue
            inspection = inspect_artifact_path(
                uri,
                expected_prefix=expected_prefix,
                supported_suffixes=PROFILE_SUFFIXES,
            )
            if not inspection.expected_root or not inspection.supported_suffix:
                issues.append(
                    ValidationIssue(
                        location=f"review.evidence.{index}.uri",
                        message=(
                            "local_profile uri는 reports/profiles/<dataset_id>/ 아래의 "
                            "안전한 JSON/YAML 저장소 상대경로여야 합니다."
                        ),
                    )
                )

    pytorch = card.get("pytorch")
    artifacts = pytorch.get("artifacts") if isinstance(pytorch, dict) else None
    if isinstance(artifacts, list):
        expected_prefix = ("examples", "pytorch", dataset_id)
        for index, item in enumerate(artifacts):
            if not isinstance(item, dict):
                continue
            kind = item.get("kind")
            path = item.get("path")
            if not isinstance(kind, str) or kind not in PYTORCH_SUFFIXES:
                continue
            inspection = inspect_artifact_path(
                path,
                expected_prefix=expected_prefix,
                supported_suffixes=PYTORCH_SUFFIXES[kind],
            )
            if not inspection.expected_root or not inspection.supported_suffix:
                issues.append(
                    ValidationIssue(
                        location=f"pytorch.artifacts.{index}.path",
                        message=(
                            "PyTorch artifact path는 examples/pytorch/<dataset_id>/ 아래의 "
                            "안전한 kind별 저장소 상대경로여야 합니다."
                        ),
                    )
                )
    return issues


def parse_and_validate_card_content(
    content: str,
    *,
    suffix: str,
    error_location: str = "$",
) -> tuple[object | None, ValidationReport]:
    """한 번 읽은 카드 문자열을 파싱하고 v0.1 스키마로 검증한다."""

    try:
        if suffix.casefold() == ".json":
            instance = loads_finite_json(content, object_pairs_hook=unique_json_object)
        else:
            instance = load_yaml_document(Path(f"card{suffix}"), content=content)
        ensure_document_depth(instance, max_depth=MAX_DOCUMENT_DEPTH)
    except (
        UnsupportedYamlAliasError,
        ValueError,
        yaml.YAMLError,
    ) as error:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message=f"문서를 해석할 수 없습니다: {error}",
                ),
            ),
        )
    except RecursionError:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message="문서의 중첩 깊이가 너무 커서 안전하게 해석할 수 없습니다.",
                ),
            ),
        )

    issues = _validate_instance(instance, schema_name="fitness-card")
    issues.extend(_validate_evidence_integrity(instance))
    issues.extend(_validate_card_public_urls(instance))
    issues.extend(_validate_card_artifact_paths(instance))
    issues.extend(_validate_card_subject_and_reviewers(instance))
    return instance, ValidationReport(checked_items=1, issues=tuple(issues))


def _validate_card_subject_and_reviewers(card: object) -> list[ValidationIssue]:
    """0.2.0 카드의 기준 항목과 게시 reviewer 규칙. 0.1.0 카드는 이전 규칙 그대로 둔다."""

    if not isinstance(card, dict) or card.get("schema_version") != "0.2.0":
        return []
    issues: list[ValidationIssue] = []
    subject = card.get("subject")
    if isinstance(subject, dict) and subject.get("dataset_id") != card.get("dataset_id"):
        issues.append(
            ValidationIssue(
                location="subject.dataset_id",
                message="카드의 dataset_id와 같아야 합니다.",
            )
        )
    review = card.get("review")
    if isinstance(review, dict) and review.get("status") == "published":
        reviewers = review.get("reviewers")
        if isinstance(reviewers, list) and not all(is_human_identity(item) for item in reviewers):
            issues.append(
                ValidationIssue(
                    location="review.reviewers",
                    message=(
                        "published 카드의 reviewer는 모두 사람이어야 합니다. 자동화 도구의 보조는 "
                        "review.limitations에 기록하세요."
                    ),
                )
            )
    return issues


def validate_card_file(path: Path) -> ValidationReport:
    """YAML 또는 JSON Fitness Card를 v0.1 스키마로 검증한다."""

    try:
        content = _read_text_limited(path, max_bytes=MAX_CARD_BYTES)
    except OSError as error:
        return ValidationReport(
            checked_items=0,
            issues=(ValidationIssue(location=str(path), message=str(error)),),
        )
    _, report = parse_and_validate_card_content(
        content,
        suffix=path.suffix,
        error_location=str(path),
    )
    return report


def parse_and_validate_profile_content(
    content: str,
    *,
    suffix: str,
    error_location: str = "$",
) -> tuple[object | None, ValidationReport]:
    """한 번 읽은 JSON/YAML 프로파일 보고서를 v0.1 스키마로 검증한다."""

    normalized_suffix = suffix.casefold()
    if normalized_suffix not in {".json", ".yaml", ".yml"}:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message="프로파일 보고서는 JSON 또는 YAML이어야 합니다.",
                ),
            ),
        )
    try:
        if normalized_suffix == ".json":
            instance = loads_finite_json(content, object_pairs_hook=unique_json_object)
        else:
            instance = load_yaml_document(Path(f"profile{normalized_suffix}"), content=content)
        ensure_document_depth(instance, max_depth=MAX_DOCUMENT_DEPTH)
    except (
        UnsupportedYamlAliasError,
        ValueError,
        yaml.YAMLError,
    ) as error:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message=f"문서를 해석할 수 없습니다: {error}",
                ),
            ),
        )
    except RecursionError:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message="문서의 중첩 깊이가 너무 커서 안전하게 해석할 수 없습니다.",
                ),
            ),
        )

    issues = _validate_instance(instance, schema_name="profile-report")
    if not issues and isinstance(instance, Mapping):
        issues.extend(
            ValidationIssue(location=issue.location, message=issue.message)
            for issue in validate_profile_report_invariants(instance)
        )
    return instance, ValidationReport(checked_items=1, issues=tuple(issues))


def validate_profile_report_file(path: Path) -> ValidationReport:
    """JSON/YAML 프로파일 보고서를 크기 제한과 v0.1 스키마로 검증한다."""

    try:
        content = _read_text_limited(path, max_bytes=MAX_PROFILE_REPORT_BYTES)
    except OSError as error:
        return ValidationReport(
            checked_items=0,
            issues=(ValidationIssue(location=str(path), message=str(error)),),
        )
    _, report = parse_and_validate_profile_content(
        content,
        suffix=path.suffix,
        error_location=str(path),
    )
    return report


def parse_and_validate_pytorch_run_report_content(
    content: str,
    *,
    error_location: str = "$",
) -> tuple[object | None, ValidationReport]:
    """한 번 읽은 JSON PyTorch CPU 실행 보고서를 검증한다."""

    try:
        instance = loads_finite_json(content, object_pairs_hook=unique_json_object)
        ensure_document_depth(instance, max_depth=MAX_DOCUMENT_DEPTH)
    except ValueError as error:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message=f"문서를 해석할 수 없습니다: {error}",
                ),
            ),
        )
    except RecursionError:
        return None, ValidationReport(
            checked_items=0,
            issues=(
                ValidationIssue(
                    location=error_location,
                    message="문서의 중첩 깊이가 너무 커서 안전하게 해석할 수 없습니다.",
                ),
            ),
        )

    issues = _validate_instance(instance, schema_name="pytorch-run-report")
    if not issues and isinstance(instance, Mapping):
        issues.extend(
            ValidationIssue(location=issue.location, message=issue.message)
            for issue in validate_pytorch_run_report_invariants(instance)
        )
    return instance, ValidationReport(checked_items=1, issues=tuple(issues))


def validate_pytorch_run_report_file(path: Path) -> ValidationReport:
    """JSON PyTorch 실행 보고서를 크기 제한과 함께 검증한다."""

    try:
        content = _read_text_limited(path, max_bytes=MAX_PYTORCH_RUN_REPORT_BYTES)
    except OSError as error:
        return ValidationReport(
            checked_items=0,
            issues=(ValidationIssue(location=str(path), message=str(error)),),
        )
    _, report = parse_and_validate_pytorch_run_report_content(
        content,
        error_location=str(path),
    )
    return report
