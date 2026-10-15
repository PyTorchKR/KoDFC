"""카탈로그 항목과 Fitness Card를 0.1.0에서 0.2.0으로 결정적으로 변환한다.

변환은 원본을 바꾸지 않고 새 문서를 돌려준다. 값을 추정하지 않는다.

- 계층(``tier``)은 호출자가 명시한다.
- 수집기 기본값(``other``·``und`` 한 개)은 ``inventory`` 계층에서만 빈 배열(미분류)로 바꾼다.
- 근거 종류는 기존 값과 증거 유형에서만 정한다. ``reviewer_checked``는 사람이 확인했다는
  증거(``reviewer_observation``)가 있을 때만 붙이고, 카탈로그 항목에는 붙이지 않는다.
- 제공처 문서만 근거인 ``verified``·``partially_verified`` 판정은 ``not_verified``로 낮춘다.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from kodfc.catalog import CatalogEntry, catalog_entry_digest
from kodfc.errors import KODFCError
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object

if TYPE_CHECKING:
    from kodfc.validation import ValidationIssue

TARGET_VERSION = "0.2.0"
SOURCE_VERSION = "0.1.0"
type Tier = Literal["inventory", "curated"]
TIERS: tuple[Tier, ...] = ("inventory", "curated")

# collectors.normalize.CatalogDefaults가 원 제공처가 밝히지 않은 분류에 채운 자리표시 값.
COLLECTOR_PLACEHOLDERS: dict[str, list[str]] = {
    "domains": ["other"],
    "modalities": ["other"],
    "tasks": ["other"],
    "languages": ["und"],
}
_MEASURED_EVIDENCE = frozenset({"local_profile", "baseline", "public_sample"})
_CHECKED_STATUSES = frozenset({"verified", "partially_verified"})


def migrate_catalog_entry(entry: CatalogEntry, *, tier: Tier) -> tuple[CatalogEntry, list[str]]:
    """카탈로그 항목 하나를 0.2.0으로 바꾸고 변경 내용을 설명하는 메모를 돌려준다."""

    if tier not in TIERS:
        raise KODFCError("MIGRATION_TIER_INVALID: tier는 inventory 또는 curated여야 합니다.")
    version = entry.get("schema_version")
    if version == TARGET_VERSION:
        return copy.deepcopy(entry), []
    if version != SOURCE_VERSION:
        raise KODFCError(f"MIGRATION_UNSUPPORTED: {version!r} 버전 항목은 변환하지 않습니다.")

    migrated: CatalogEntry = {}
    notes: list[str] = []
    for key, value in copy.deepcopy(entry).items():
        migrated[key] = value
        if key == "dataset_id":
            migrated["tier"] = tier
    migrated["schema_version"] = TARGET_VERSION
    schema_ref = migrated.get("$schema")
    if isinstance(schema_ref, str) and schema_ref.endswith("dataset-catalog.schema.json"):
        migrated["$schema"] = schema_ref.removesuffix("dataset-catalog.schema.json") + (
            "dataset-catalog-0.2.schema.json"
        )

    if tier == "inventory":
        for field, placeholder in COLLECTOR_PLACEHOLDERS.items():
            if migrated.get(field) == placeholder:
                migrated[field] = []
                notes.append(f"{field}: 수집기 기본값 {placeholder}를 미분류(빈 배열)로 변환")

    metadata = _split_embedded_metadata(migrated)
    if metadata is not None:
        if "provider_metadata" in migrated:
            raise KODFCError("MIGRATION_CONFLICT: provider_metadata가 이미 있습니다.")
        migrated["provider_metadata"] = metadata
        notes.append("description.ko 뒤의 제공처 메타데이터 JSON을 provider_metadata로 이동")

    access = cast(dict[str, Any], migrated.get("access"))
    access["basis"] = "unknown" if access.get("type") == "unknown" else "provider_declared"
    license_ = cast(dict[str, Any], migrated.get("license"))
    unknown_license = (
        license_.get("name") is None
        and license_.get("redistribution") == "unknown"
        and license_.get("commercial_use") == "unknown"
        and license_.get("attribution_required") is None
    )
    license_["basis"] = "unknown" if unknown_license else "provider_declared"
    return migrated, notes


def migrate_card(
    card: Mapping[str, Any], *, catalog_entry: CatalogEntry
) -> tuple[dict[str, Any], list[str]]:
    """Fitness Card를 0.2.0으로 바꾼다. ``catalog_entry``는 카드가 기준으로 삼을 항목이다."""

    version = card.get("schema_version")
    if version == TARGET_VERSION:
        return copy.deepcopy(dict(card)), []
    if version != SOURCE_VERSION:
        raise KODFCError(f"MIGRATION_UNSUPPORTED: {version!r} 버전 카드는 변환하지 않습니다.")
    dataset_id = card.get("dataset_id")
    if dataset_id != catalog_entry.get("dataset_id"):
        raise KODFCError(
            "MIGRATION_SUBJECT_MISMATCH: 카드와 카탈로그 항목의 dataset_id가 다릅니다."
        )

    migrated: dict[str, Any] = {}
    for key, value in copy.deepcopy(dict(card)).items():
        migrated[key] = value
        if key == "dataset_id":
            migrated["subject"] = {
                "dataset_id": dataset_id,
                "catalog_schema_version": catalog_entry.get("schema_version"),
                "catalog_entry_sha256": catalog_entry_digest(catalog_entry),
            }
    migrated["schema_version"] = TARGET_VERSION
    schema_ref = migrated.get("$schema")
    if isinstance(schema_ref, str):
        migrated["$schema"] = schema_ref.replace(
            "fitness-card.schema.json", "fitness-card-0.2.schema.json"
        ).replace("/schemas/v0.1/", "/schemas/v0.2/")

    review = cast(dict[str, Any], migrated["review"])
    evidence_types = {
        item.get("id"): item.get("type")
        for item in review.get("evidence", [])
        if isinstance(item, Mapping)
    }
    notes: list[str] = []
    for section in ("access", "usage_rights", "documentation"):
        assessment = cast(dict[str, Any], migrated[section])
        basis = _basis(assessment.get("evidence_refs"), evidence_types)
        notes += _apply_basis(section, assessment, basis)

    quality = cast(dict[str, Any], migrated["quality_signals"])
    review_types = set(evidence_types.values())
    quality_basis = "measured" if review_types & _MEASURED_EVIDENCE else "provider_declared"
    for finding in quality.get("findings", []):
        finding["basis"] = _observation_basis(finding.get("evidence_refs"), evidence_types)
    notes += _apply_basis("quality_signals", quality, quality_basis)

    for observation in migrated["data_profile"].get("observations", []):
        observation["basis"] = _observation_basis(observation.get("evidence_refs"), evidence_types)

    if any("not_verified" in note for note in notes):
        cast(list[str], review["limitations"]).append(
            "0.2.0 변환에서 제공처 문서만 근거인 verified·partially_verified 판정을 "
            "not_verified로 낮췄습니다."
        )
    return migrated, notes


def _basis(refs: object, evidence_types: Mapping[object, object]) -> str:
    types = {evidence_types.get(ref) for ref in refs} if isinstance(refs, list) else set()
    types.discard(None)
    if types & _MEASURED_EVIDENCE:
        return "measured"
    if "reviewer_observation" in types:
        return "reviewer_checked"
    return "provider_declared" if types else "not_assessed"


def _observation_basis(refs: object, evidence_types: Mapping[object, object]) -> str:
    basis = _basis(refs, evidence_types)
    return "provider_declared" if basis == "not_assessed" else basis


def _apply_basis(section: str, assessment: dict[str, Any], basis: str) -> list[str]:
    status = assessment.get("status")
    notes: list[str] = []
    if status == "not_assessed":
        assessment["basis"] = "not_assessed"
        return notes
    if status == "not_applicable":
        assessment["basis"] = basis
        return notes
    if basis == "not_assessed":
        assessment["status"] = "not_assessed"
        notes.append(f"{section}: 근거 참조가 없어 {status} → not_assessed")
    elif status in _CHECKED_STATUSES and basis == "provider_declared":
        assessment["status"] = "not_verified"
        notes.append(f"{section}: 제공처 문서만 근거라 {status} → not_verified")
    assessment["basis"] = basis
    return notes


def _split_embedded_metadata(entry: CatalogEntry) -> dict[str, Any] | None:
    description = entry.get("description")
    if not isinstance(description, dict):
        return None
    korean = description.get("ko")
    if not isinstance(korean, str) or "\n" not in korean:
        return None
    head, tail = korean.split("\n", 1)
    try:
        document = loads_finite_json(tail, object_pairs_hook=unique_json_object)
        ensure_document_depth(document, max_depth=40)
    except (ValueError, RecursionError):
        return None
    if not isinstance(document, dict):
        return None
    if head.strip():
        description["ko"] = head
    else:
        description.pop("ko")
        if not description:
            entry.pop("description")
    return cast(dict[str, Any], document)


def migrate_catalog_file(input_path: Path, output_path: Path, *, tier: Tier) -> dict[str, Any]:
    """검증된 카탈로그 JSONL 전체를 0.2.0으로 바꿔 새 파일에 쓴다.

    입력과 기존 파일은 바꾸지 않는다.
    """

    import json

    from kodfc.collector_workflow import read_local_text, write_catalog_jsonl
    from kodfc.validation import parse_and_validate_catalog_content

    content = read_local_text(input_path, label="변환할 카탈로그")
    parsed, report = parse_and_validate_catalog_content(content)
    if not report.is_valid:
        raise KODFCError(
            "MIGRATION_INPUT_INVALID: 입력 카탈로그가 검증을 통과하지 못했습니다. "
            f"문제 {len(report.issues)}개"
        )
    migrated: list[CatalogEntry] = []
    notes: dict[str, list[str]] = {}
    for entry in parsed:
        updated, entry_notes = migrate_catalog_entry(entry, tier=tier)
        migrated.append(updated)
        if entry_notes:
            notes[str(updated["dataset_id"])] = entry_notes
    # 입력 항목의 키 순서를 유지해 변환 diff를 읽기 쉽게 한다. U+2028·U+2029는 escape한다.
    serialized = "".join(
        json.dumps(entry, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
        + "\n"
        for entry in migrated
    )
    _, check = parse_and_validate_catalog_content(serialized)
    if not check.is_valid:
        raise KODFCError(_output_issues("변환한 카탈로그", check.issues))
    write_catalog_jsonl(output_path, serialized)
    return {
        "to_schema_version": TARGET_VERSION,
        "tier": tier,
        "entry_count": len(migrated),
        "changed_entry_count": len(notes),
        "notes": notes,
    }


def migrate_card_file(card_path: Path, catalog_path: Path, output_path: Path) -> dict[str, Any]:
    """카드를 0.2.0으로 바꿔 새 YAML 파일에 쓴다. 기준 항목은 ``catalog_path``에서 찾는다."""

    import yaml

    from kodfc.card_template import write_card_draft
    from kodfc.collector_workflow import read_local_text
    from kodfc.validation import parse_and_validate_card_content, parse_and_validate_catalog_content

    if output_path.suffix.casefold() not in {".yaml", ".yml"}:
        raise KODFCError("MIGRATION_OUTPUT_INVALID: 변환한 카드는 .yaml 또는 .yml로 씁니다.")
    card, card_report = parse_and_validate_card_content(
        read_local_text(card_path, label="변환할 카드"), suffix=card_path.suffix
    )
    if not card_report.is_valid or not isinstance(card, dict):
        raise KODFCError(
            "MIGRATION_INPUT_INVALID: 입력 카드가 검증을 통과하지 못했습니다. "
            f"문제 {len(card_report.issues)}개"
        )
    entries, catalog_report = parse_and_validate_catalog_content(
        read_local_text(catalog_path, label="기준 카탈로그")
    )
    if not catalog_report.is_valid:
        raise KODFCError("MIGRATION_INPUT_INVALID: 기준 카탈로그가 검증을 통과하지 못했습니다.")
    matches = [entry for entry in entries if entry.get("dataset_id") == card.get("dataset_id")]
    if len(matches) != 1:
        raise KODFCError(
            "MIGRATION_SUBJECT_MISMATCH: 카드 dataset_id와 일치하는 카탈로그 항목이 "
            "하나여야 합니다."
        )
    migrated, notes = migrate_card(cast(dict[str, Any], card), catalog_entry=matches[0])
    serialized = yaml.safe_dump(migrated, allow_unicode=True, sort_keys=False)
    _, check = parse_and_validate_card_content(serialized, suffix=".yaml")
    if not check.is_valid:
        raise KODFCError(_output_issues("변환한 카드", check.issues))
    write_card_draft(output_path, migrated)
    return {
        "dataset_id": migrated["dataset_id"],
        "to_schema_version": TARGET_VERSION,
        "catalog_entry_sha256": migrated["subject"]["catalog_entry_sha256"],
        "notes": notes,
    }


def _output_issues(label: str, issues: Sequence[ValidationIssue]) -> str:
    listed = "; ".join(f"{issue.location}: {issue.message}" for issue in issues[:5])
    more = f" 외 {len(issues) - 5}개" if len(issues) > 5 else ""
    return f"MIGRATION_OUTPUT_INVALID: {label}이 0.2.0 검증을 통과하지 못했습니다. {listed}{more}"
