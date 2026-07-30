"""검증된 카탈로그 항목에서 Fitness Card 초안을 생성한다."""

from __future__ import annotations

import os
import tempfile
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any, cast

import yaml

from kodfc.catalog import CatalogEntry
from kodfc.errors import KODFCError
from kodfc.validation import validate_card_file

FITNESS_CARD_SCHEMA_URI = "https://pytorch.kr/kodfc/schemas/v0.1/fitness-card.schema.json"


def create_card_draft(
    entry: CatalogEntry,
    *,
    reviewer: str,
    reviewed_at: date,
) -> dict[str, Any]:
    """카탈로그 사실만 반영한, 사람이 검토해야 하는 카드 초안을 만든다."""

    dataset_id = _required_text(entry, "dataset_id")
    source = _required_mapping(entry, "source")
    source_url = _required_text(source, "dataset_url")
    name = _required_mapping(entry, "name")
    description = entry.get("description")
    localized_summary = (
        cast(dict[str, Any], description)
        if isinstance(description, dict)
        else {"ko": f"{_localized_name(name)}의 카탈로그 기반 Fitness Card 초안입니다."}
    )
    evidence_id = "source-page"
    tasks = _string_list(entry.get("tasks"))
    license_data = _required_mapping(entry, "license")
    access_data = _required_mapping(entry, "access")
    metadata = entry.get("metadata")

    return {
        "$schema": FITNESS_CARD_SCHEMA_URI,
        "schema_version": "0.1.0",
        "card_id": dataset_id,
        "dataset_id": dataset_id,
        "title": _draft_title(name),
        "summary": localized_summary,
        "review": {
            "status": "draft",
            "level": "metadata",
            "reviewed_at": reviewed_at.isoformat(),
            "reviewers": [reviewer],
            "evidence": [
                {
                    "id": evidence_id,
                    "type": "source_documentation",
                    "description": "카탈로그에 등록된 원 제공처 데이터셋 페이지",
                    "uri": source_url,
                }
            ],
            "limitations": [
                "자동 생성된 초안이며 공식 문서의 세부 내용과 원본 데이터는 검토하지 않았습니다.",
                "접근 및 이용 조건은 게시 전 사람이 원문을 다시 확인해야 합니다.",
            ],
        },
        "access": {
            "status": _metadata_assessment_status(access_data.get("type")),
            "summary": _access_summary(access_data.get("type")),
            "requirements": _access_requirements(access_data.get("type")),
            "evidence_refs": [evidence_id],
        },
        "usage_rights": {
            "status": _license_assessment_status(license_data),
            "summary": (
                "카탈로그의 이용조건 필드를 옮긴 값이며, 공식 라이선스 원문 검토가 필요합니다."
            ),
            "requirements": ["게시 전 공식 이용조건과 출처표기 의무를 확인하세요."],
            "evidence_refs": [evidence_id],
            "redistribution": license_data.get("redistribution", "unknown"),
            "commercial_use": license_data.get("commercial_use", "unknown"),
            "attribution_required": license_data.get("attribution_required"),
        },
        "documentation": {
            "status": "not_assessed",
            "summary": "카탈로그 외 문서의 완성도는 아직 검토하지 않았습니다.",
            "requirements": ["스키마, 라벨 명세, 품질 절차와 샘플 제공 여부를 확인하세요."],
            "evidence_refs": [evidence_id],
            "available_items": ["overview"],
            "missing_items": [
                "schema",
                "label_specification",
                "quality_process",
                "license",
                "sample",
            ],
        },
        "data_profile": {
            "scope": "metadata_only",
            "sample_strategy": None,
            "sample_size": None,
            "observations": _metadata_observations(metadata, evidence_id=evidence_id),
        },
        "quality_signals": {
            "status": "not_assessed",
            "summary": "원본 또는 공개 샘플을 분석하지 않아 품질 신호를 평가하지 않았습니다.",
            "findings": [],
        },
        "pytorch": {
            "status": "not_assessed",
            "supported_tasks": tasks,
            "tested_environments": [],
            "artifacts": [],
            "notes": ["PyTorch Dataset/DataLoader와 베이스라인은 아직 검증하지 않았습니다."],
        },
        "use_cases": {
            "recommended": [
                (
                    f"카탈로그 태스크({', '.join(tasks) or '미분류'}) 기반 활용 후보. "
                    "실제 사용 전 데이터와 이용조건 검토가 필요합니다."
                )
            ],
            "not_recommended": [
                "원본 데이터와 이용조건을 확인하지 않은 운영·상용 사용",
                "이 초안만을 근거로 한 데이터 품질 판정",
            ],
        },
        "caveats": [
            "이 문서는 자동 생성된 metadata 수준의 초안이며 편집 검토가 완료되지 않았습니다."
        ],
        "references": [
            {
                "title": f"{_localized_name(name)} 원 제공처 페이지",
                "url": source_url,
                "accessed_at": reviewed_at.isoformat(),
            }
        ],
    }


def default_card_path(repository_root: Path, entry: CatalogEntry) -> Path:
    """카탈로그 연결 경로 또는 제공처별 기본 카드 경로를 안전하게 계산한다."""

    dataset_id = _required_text(entry, "dataset_id")
    card_path = entry.get("card_path")
    if isinstance(card_path, str):
        relative = PurePosixPath(card_path)
    else:
        source = _required_mapping(entry, "source")
        source_id = _required_text(source, "id")
        relative = PurePosixPath("cards", source_id, f"{dataset_id}.yaml")

    if (
        relative.is_absolute()
        or relative.parts[:1] != ("cards",)
        or ".." in relative.parts
        or "\\" in str(relative)
        or relative.suffix.casefold() not in {".yaml", ".yml"}
    ):
        raise KODFCError("CARD_PATH_INVALID: 카드 초안 경로가 안전하지 않습니다.")

    try:
        root = repository_root.expanduser().resolve(strict=True)
        cards_root = (root / "cards").resolve(strict=True)
    except OSError as error:
        raise KODFCError(
            "CARD_PATH_INVALID: 저장소 루트와 cards 디렉터리가 존재해야 합니다."
        ) from error
    target = root.joinpath(*relative.parts)
    try:
        parent = target.parent.resolve(strict=True)
        cards_root.relative_to(root)
        parent.relative_to(cards_root)
    except (OSError, ValueError) as error:
        raise KODFCError(
            "CARD_PATH_INVALID: 기존 cards 하위 디렉터리에만 초안을 만들 수 있습니다."
        ) from error
    return target


def write_card_draft(path: Path, draft: dict[str, Any], *, force: bool = False) -> None:
    """카드 초안을 검증한 뒤 같은 디렉터리에 원자적으로 저장한다."""

    if path.exists() and not force:
        raise KODFCError(f"CARD_EXISTS: 기존 카드 파일을 덮어쓰지 않습니다: {path.name}")
    if not path.parent.is_dir():
        raise KODFCError("CARD_PATH_INVALID: 카드 대상 디렉터리가 존재하지 않습니다.")

    serialized = yaml.safe_dump(draft, allow_unicode=True, sort_keys=False)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        report = validate_card_file(temporary_path)
        if not report.is_valid:
            raise KODFCError(
                "CARD_DRAFT_INVALID: 생성된 초안이 검증에 실패했습니다. "
                f"문제 {len(report.issues)}개"
            )
        if force:
            os.replace(temporary_path, path)
        else:
            try:
                os.link(temporary_path, path)
            except FileExistsError as error:
                raise KODFCError(
                    f"CARD_EXISTS: 기존 카드 파일을 덮어쓰지 않습니다: {path.name}"
                ) from error
    finally:
        temporary_path.unlink(missing_ok=True)


def _metadata_observations(
    metadata: object,
    *,
    evidence_id: str,
) -> list[dict[str, Any]]:
    if not isinstance(metadata, dict):
        return []
    candidates = (
        ("published_year", "declared_published_year", "year"),
        ("sample_count", "declared_sample_count", "records"),
        ("size_bytes", "declared_size_bytes", "bytes"),
    )
    observations: list[dict[str, Any]] = []
    for source_key, name, unit in candidates:
        value = metadata.get(source_key)
        if value is None:
            continue
        observations.append(
            {
                "name": name,
                "value": value,
                "unit": unit,
                "method": "카탈로그 메타데이터 기재값",
                "evidence_refs": [evidence_id],
            }
        )
    return observations


def _draft_title(name: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    korean = name.get("ko")
    english = name.get("en")
    if isinstance(korean, str):
        result["ko"] = f"{korean} 활용성 평가 카드 초안"
    if isinstance(english, str):
        result["en"] = f"{english} Fitness Card Draft"
    return result


def _localized_name(name: dict[str, Any]) -> str:
    for language in ("ko", "en"):
        value = name.get(language)
        if isinstance(value, str):
            return value
    raise KODFCError("CATALOG_INVALID: 데이터셋 이름을 찾을 수 없습니다.")


def _metadata_assessment_status(value: object) -> str:
    return "not_assessed" if value == "unknown" else "partially_verified"


def _access_summary(value: object) -> str:
    return f"카탈로그 접근 조건은 {value!s}로 기록되어 있으며 원 제공처 재확인이 필요합니다."


def _access_requirements(value: object) -> list[str]:
    requirements = {
        "registration_required": "회원가입이 필요할 수 있습니다.",
        "application_required": "이용 신청이 필요할 수 있습니다.",
        "approval_required": "제공기관의 승인이 필요할 수 있습니다.",
        "restricted": "제한된 환경 또는 별도 자격이 필요할 수 있습니다.",
        "unknown": "접근 조건을 공식 제공처에서 확인해야 합니다.",
    }
    requirement = requirements.get(value) if isinstance(value, str) else None
    return [requirement] if requirement else []


def _license_assessment_status(license_data: dict[str, Any]) -> str:
    values = (
        license_data.get("name"),
        license_data.get("redistribution"),
        license_data.get("commercial_use"),
    )
    return "not_assessed" if None in values or "unknown" in values else "partially_verified"


def _required_mapping(mapping: dict[str, Any], key: str) -> dict[str, Any]:
    value = mapping.get(key)
    if not isinstance(value, dict):
        raise KODFCError(f"CATALOG_INVALID: {key} 객체가 필요합니다.")
    return cast(dict[str, Any], value)


def _required_text(mapping: dict[str, Any], key: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise KODFCError(f"CATALOG_INVALID: {key} 문자열이 필요합니다.")
    return value


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
