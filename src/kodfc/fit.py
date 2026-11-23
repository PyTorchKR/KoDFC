"""풀려는 문제와 데이터 근거의 대조.

``problem_spec``의 요구조건마다 ``met``·``not_met``·``unknown`` 중 하나와 근거, 다음 행동을 낸다.
종합 점수나 순위는 만들지 않는다. 근거가 없으면 추정하지 않고 ``unknown``으로 둔다. 이용조건은
제공처가 밝힌 라이선스 표기가 널리 알려진 공개 라이선스일 때만 그 조건을 읽고, 근거 종류를
``provider_declared``로 남긴다(사람이 원문을 확인한 것이 아니다).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from kodfc.errors import KODFCError

REQUIREMENT_KINDS: Final[tuple[str, ...]] = (
    "commercial_use",
    "redistribution",
    "no_approval",
    "language",
    "modality",
    "task",
    "format",
    "required_fields",
    "min_records",
    "updated_after",
    "max_size_bytes",
    "custom",
)
PRIORITIES: Final[tuple[str, ...]] = ("must", "should")
DATA_ROLES: Final[tuple[str, ...]] = (
    "training",
    "finetuning",
    "rag",
    "evaluation",
    "analysis",
    "other",
)
MAX_REQUIREMENTS: Final[int] = 30
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
_NO_APPROVAL: Final[dict[str, str]] = {
    "open": "met",
    "approval_required": "not_met",
    "gated": "not_met",
    "login": "not_met",
    "restricted": "not_met",
}
# 정확히 이 표기일 때만 조건을 읽는다(공백·-·_·대소문자는 무시). 부분 일치는 쓰지 않는다:
# "CC BY 4.0 (비상업 한정)" 같은 문구를 허용으로 읽지 않기 위해서다. 값은 (상업 이용, 재배포).
_OPEN = ("allowed", "allowed")
_SHARE_CONDITIONS = ("allowed", "conditional")
_NONCOMMERCIAL = ("prohibited", "conditional")
_LICENSE_TABLE: Final[dict[str, tuple[str, str]]] = {
    **dict.fromkeys(
        (
            "cc0",
            "cc01.0",
            "ccby4.0",
            "ccby3.0",
            "ccby2.0",
            "apache2.0",
            "mit",
            "bsd2clause",
            "bsd3clause",
            "odcby",
            "pddl",
            "cdlapermissive1.0",
            "cdlapermissive2.0",
            "unlicense",
            "공공누리제1유형",
            "kogltype1",
            "이용허락범위제한없음",
            # 공공데이터포털 상세가 쓰는 공공누리 제1유형 표기
            "공공저작물:출처표시(제1유형)",
        ),
        _OPEN,
    ),
    **dict.fromkeys(
        ("ccbysa4.0", "ccbysa3.0", "ccbynd4.0", "odbl", "공공누리제3유형", "kogltype3"),
        _SHARE_CONDITIONS,
    ),
    **dict.fromkeys(
        (
            "ccbync4.0",
            "ccbync3.0",
            "ccbyncsa4.0",
            "ccbyncsa3.0",
            "ccbyncnd4.0",
            "공공누리제2유형",
            "공공누리제4유형",
            "kogltype2",
            "kogltype4",
        ),
        _NONCOMMERCIAL,
    ),
}
_LICENSE_SEPARATORS = re.compile(r"[\s_\-]+")
_OBSERVED_DATE = re.compile(r"^(\d{4})(?:[-./]?(\d{2}))?(?:[-./]?(\d{2}))?")


@dataclass(frozen=True, slots=True)
class Requirement:
    requirement_id: str
    kind: str
    priority: str
    value: Any
    note: str | None = None


@dataclass(frozen=True, slots=True)
class ProblemSpec:
    goal: str
    data_role: str | None
    requirements: tuple[Requirement, ...]


@dataclass(slots=True)
class _Facts:
    """대조에 쓰는 근거. ``source``는 근거가 어디서 왔는지(provider·catalog)다."""

    source: str
    ref: str | None
    license_text: str | None = None
    license_basis: str = "unknown"
    commercial_use: str = "unknown"
    redistribution: str = "unknown"
    access_type: str = "unknown"
    languages: tuple[str, ...] = ()
    modalities: tuple[str, ...] = ()
    tasks: tuple[str, ...] = ()
    formats: tuple[str, ...] = ()
    updated_at: str | None = None
    record_count: int | None = None
    size_bytes: int | None = None
    notes: list[str] = field(default_factory=list)


def parse_problem_spec(document: Mapping[str, Any]) -> ProblemSpec:
    """문제 정의를 검증한다. 요구조건은 사용자가 밝힌 것만 넣는다."""

    goal = document.get("goal")
    if not isinstance(goal, str) or not goal.strip() or len(goal) > 2000:
        raise _invalid("goal은 1자 이상 2000자 이하 문자열이어야 합니다.")
    role = document.get("data_role")
    if role is not None and role not in DATA_ROLES:
        raise _invalid("data_role은 " + ", ".join(DATA_ROLES) + " 중 하나여야 합니다.")
    raw = document.get("requirements")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_REQUIREMENTS:
        raise _invalid(f"requirements는 1개 이상 {MAX_REQUIREMENTS}개 이하 목록이어야 합니다.")
    requirements = []
    seen: set[str] = set()
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise _invalid(f"requirements[{index}]는 객체여야 합니다.")
        kind = item.get("kind")
        if kind not in REQUIREMENT_KINDS:
            raise _invalid(
                f"requirements[{index}].kind는 " + ", ".join(REQUIREMENT_KINDS) + " 중 하나입니다."
            )
        requirement_id = item.get("id", f"r{index}")
        if not isinstance(requirement_id, str) or not _ID.match(requirement_id):
            raise _invalid(f"requirements[{index}].id 형식이 올바르지 않습니다.")
        if requirement_id in seen:
            raise _invalid(f"requirements의 id '{requirement_id}'가 중복됩니다.")
        seen.add(requirement_id)
        priority = item.get("priority", "must")
        if priority not in PRIORITIES:
            raise _invalid(f"requirements[{index}].priority는 must 또는 should입니다.")
        note = item.get("note")
        requirements.append(
            Requirement(
                requirement_id,
                kind,
                priority,
                _validated_value(kind, item.get("value"), index),
                note if isinstance(note, str) else None,
            )
        )
    return ProblemSpec(goal.strip(), role, tuple(requirements))


def assess_fit(
    problem_spec: Mapping[str, Any],
    dataset: Mapping[str, Any],
    *,
    profile: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """요구조건별 판정을 만든다. ``profile``은 ``profile_data``가 저장한 보고서 문서다."""

    spec = parse_problem_spec(problem_spec)
    facts = _facts(dataset)
    results = [_check(requirement, facts, profile) for requirement in spec.requirements]
    summary: dict[str, Any] = {
        priority: {status: 0 for status in ("met", "not_met", "unknown")} for priority in PRIORITIES
    }
    for result in results:
        summary[result["priority"]][result["status"]] += 1
    blocking = [
        r["requirement_id"] for r in results if r["priority"] == "must" and r["status"] == "not_met"
    ]
    unverified = [
        r["requirement_id"] for r in results if r["priority"] == "must" and r["status"] == "unknown"
    ]
    summary["blocking"] = blocking
    summary["unverified_must"] = unverified
    conclusion = "excluded" if blocking else "needs_verification" if unverified else "candidate"
    return {
        "dataset_ref": facts.ref,
        "goal": spec.goal,
        "data_role": spec.data_role,
        "conclusion": conclusion,
        "summary": summary,
        "results": results,
        "evidence_used": {
            "dataset_source": facts.source,
            "profile_fingerprint": (profile or {}).get("input_fingerprint"),
        },
        "limits": (
            "명시한 요구조건과 기록된 근거만 대조했습니다. 종합 점수가 아니며, 도메인 대표성·정답 "
            "정확성·모델 성능은 판단하지 않습니다. provider_declared 근거는 제공처 표기이지 "
            "사람이 원문을 확인한 결과가 아닙니다."
        ),
    }


def classify_license(text: str | None) -> tuple[str, str]:
    """라이선스 표기에서 (상업 이용, 재배포) 조건을 읽는다.

    널리 알려진 라이선스 식별자와 정확히 같을 때만 읽고, 그 밖의 문구는 ``unknown``이다.
    """

    if not text:
        return "unknown", "unknown"
    normalized = _LICENSE_SEPARATORS.sub("", text.casefold())
    return _LICENSE_TABLE.get(normalized, ("unknown", "unknown"))


def _facts(dataset: Mapping[str, Any]) -> _Facts:
    if "provider" in dataset:
        license_text = _text(dataset.get("license_text"))
        commercial, redistribution = classify_license(license_text)
        return _Facts(
            source="provider",
            ref=_text(dataset.get("ref")),
            license_text=license_text,
            license_basis="provider_declared" if license_text else "unknown",
            commercial_use=commercial,
            redistribution=redistribution,
            access_type=_text(dataset.get("access_type")) or "unknown",
            languages=_strings(dataset.get("languages")),
            modalities=_strings(dataset.get("modalities")),
            tasks=_strings(dataset.get("tasks")),
            formats=_strings(dataset.get("formats")),
            updated_at=_text(dataset.get("updated_at")),
            record_count=_integer(dataset.get("record_count")),
            size_bytes=_integer(dataset.get("size_bytes")),
        )
    license_info = _mapping(dataset.get("license"))
    access = _mapping(dataset.get("access"))
    metadata = _mapping(dataset.get("metadata"))
    return _Facts(
        source="catalog",
        ref=_text(dataset.get("dataset_id")),
        license_text=_text(license_info.get("name")),
        license_basis=_text(license_info.get("basis")) or "unknown",
        commercial_use=_text(license_info.get("commercial_use")) or "unknown",
        redistribution=_text(license_info.get("redistribution")) or "unknown",
        access_type=_text(access.get("type")) or "unknown",
        languages=_strings(dataset.get("languages")),
        modalities=_strings(dataset.get("modalities")),
        tasks=_strings(dataset.get("tasks")),
        formats=_strings(metadata.get("file_formats")),
        updated_at=_text(metadata.get("updated_at")),
        record_count=_integer(metadata.get("sample_count")),
        size_bytes=_integer(metadata.get("size_bytes")),
    )


def _check(
    requirement: Requirement, facts: _Facts, profile: Mapping[str, Any] | None
) -> dict[str, Any]:
    kind, value = requirement.kind, requirement.value
    status, observed, evidence, next_action = "unknown", None, [], None
    if kind in {"commercial_use", "redistribution"}:
        observed = getattr(facts, kind)
        evidence = [_evidence(facts.source, "license", facts.license_text, facts.license_basis)]
        if observed == "allowed":
            status = "met"
            next_action = "이용 전에 라이선스 원문과 출처 표시 조건을 확인하세요."
        elif observed == "prohibited":
            status = "not_met"
        elif observed == "conditional":
            next_action = "조건부 허용입니다. 제공처 이용조건 원문에서 조건을 확인하세요."
        else:
            next_action = "제공처 상세 페이지의 이용조건 원문을 확인하거나 제공처에 문의하세요."
    elif kind == "no_approval":
        observed = facts.access_type
        status = _NO_APPROVAL.get(facts.access_type, "unknown")
        evidence = [_evidence(facts.source, "access_type", facts.access_type)]
        if status != "met":
            next_action = (
                "제공처에서 이용 신청·승인 절차와 소요 기간을 확인하세요. 인증키만 필요한 자료도 "
                "활용신청이 필요할 수 있습니다."
            )
    elif kind in {"language", "modality", "task"}:
        field_name = {"language": "languages", "modality": "modalities", "task": "tasks"}[kind]
        declared = getattr(facts, field_name)
        observed = list(declared)
        evidence = [_evidence(facts.source, field_name, observed)]
        status = _contains_all(declared, value)
        if status == "unknown":
            next_action = "제공처 설명이나 내려받은 자료에서 직접 확인하세요."
    elif kind == "format":
        profiled = _strings((profile or {}).get("formats"))
        declared = profiled or facts.formats
        observed = list(declared)
        evidence = [_evidence("profile" if profiled else facts.source, "formats", observed)]
        status = _contains_any(declared, value)
        if status == "unknown":
            next_action = "list_dataset_files로 파일 형식을 확인하세요."
    elif kind == "required_fields":
        status, observed, evidence, next_action = _check_fields(value, profile)
    elif kind in {"min_records", "max_size_bytes"}:
        key, fact = (
            ("record_count", facts.record_count)
            if kind == "min_records"
            else ("total_size_bytes", facts.size_bytes)
        )
        profiled_value = _integer((profile or {}).get(key))
        observed = profiled_value if profiled_value is not None else fact
        source = "profile" if profiled_value is not None else facts.source
        evidence = [_evidence(source, key, observed)]
        if observed is None:
            next_action = "자료를 받아 profile_data로 실제 건수·크기를 확인하세요."
        elif kind == "min_records":
            status = "met" if observed >= value else "not_met"
        else:
            status = "met" if observed <= value else "not_met"
    elif kind == "updated_after":
        observed = facts.updated_at
        evidence = [_evidence(facts.source, "updated_at", observed)]
        comparable = _comparable_date(observed, len(value))
        if comparable is not None:
            status = "met" if comparable >= value else "not_met"
        else:
            next_action = "제공처 상세 페이지에서 수정일·수록 기간을 확인하세요."
    else:
        next_action = "코드로 확인할 수 없는 조건입니다. 사람이 자료와 문서를 보고 판단하세요."
    return {
        "requirement_id": requirement.requirement_id,
        "kind": kind,
        "priority": requirement.priority,
        "expected": value,
        "status": status,
        "observed": observed,
        "evidence": evidence,
        "next_action": next_action,
        "note": requirement.note,
    }


def _check_fields(
    expected: list[str], profile: Mapping[str, Any] | None
) -> tuple[str, Any, list[dict[str, Any]], str | None]:
    if profile is None:
        return (
            "unknown",
            None,
            [],
            "자료를 받은 뒤 profile_data를 실행하고 그 report_id를 넘기세요.",
        )
    if profile.get("column_name_mode") != "plain":
        return (
            "unknown",
            None,
            [_evidence("profile", "column_name_mode", profile.get("column_name_mode"))],
            "열 이름이 가려진 프로파일입니다. 미리보기가 허용된 위치에서 다시 프로파일하세요.",
        )
    names = [
        str(column.get("name")) for column in profile.get("columns", []) if isinstance(column, dict)
    ]
    missing = [name for name in expected if name not in names]
    evidence = [_evidence("profile", "columns", names[:100])]
    if missing:
        return (
            "not_met",
            {"missing": missing},
            evidence,
            "없는 필드를 다른 자료로 보완할 수 있는지 확인하세요.",
        )
    return "met", {"missing": []}, evidence, None


def _comparable_date(observed: str | None, length: int) -> str | None:
    """제공처 날짜를 YYYY[-MM[-DD]]로 맞춘다. 필요한 자리까지 없으면 ``None``."""

    match = _OBSERVED_DATE.match(observed or "")
    if match is None:
        return None
    normalized = "-".join(part for part in match.groups() if part)
    return normalized[:length] if len(normalized) >= length else None


def _contains_all(declared: tuple[str, ...], expected: list[str]) -> str:
    if not declared:
        return "unknown"
    lowered = {item.casefold() for item in declared}
    return "met" if all(item.casefold() in lowered for item in expected) else "not_met"


def _contains_any(declared: tuple[str, ...], expected: list[str]) -> str:
    if not declared:
        return "unknown"
    lowered = {item.casefold() for item in declared}
    return "met" if any(item.casefold() in lowered for item in expected) else "not_met"


def _validated_value(kind: str, value: Any, index: int) -> Any:
    where = f"requirements[{index}].value"
    if kind in {"commercial_use", "redistribution", "no_approval"}:
        if value not in (None, True):
            raise _invalid(f"{where}: {kind}는 value를 생략하거나 true로 둡니다.")
        return True
    if kind in {"language", "modality", "task", "format", "required_fields"}:
        items = [value] if isinstance(value, str) else value
        valid = (
            isinstance(items, list)
            and 1 <= len(items) <= 100
            and all(isinstance(item, str) and 0 < len(item) <= 200 for item in items)
        )
        if not valid:
            raise _invalid(f"{where}는 문자열 또는 문자열 목록이어야 합니다.")
        return list(items)
    if kind in {"min_records", "max_size_bytes"}:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise _invalid(f"{where}는 0 이상 정수여야 합니다.")
        return value
    if kind == "updated_after":
        if not isinstance(value, str) or not _DATE.match(value):
            raise _invalid(f"{where}는 YYYY, YYYY-MM 또는 YYYY-MM-DD 형식이어야 합니다.")
        return value
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise _invalid(f"{where}: custom은 확인할 내용을 문장으로 적습니다.")
    return value.strip()


def _evidence(source: str, field_name: str, value: Any, basis: str | None = None) -> dict[str, Any]:
    document = {"source": source, "field": field_name, "value": value}
    if basis is not None:
        document["basis"] = basis
    return document


def _invalid(message: str) -> KODFCError:
    return KODFCError(f"INVALID_PROBLEM_SPEC: {message}")


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _strings(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list | tuple):
        return ()
    return tuple(str(item) for item in value if isinstance(item, str) and item)


def _integer(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}
