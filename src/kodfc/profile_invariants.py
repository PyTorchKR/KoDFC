"""Profile report 생성·수입 경계가 공유하는 교차 필드 불변식."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

_BIDI_CONTROL_CODEPOINTS = frozenset(
    {
        0x061C,
        0x200E,
        0x200F,
        *range(0x202A, 0x202F),
        *range(0x2066, 0x206A),
    }
)


@dataclass(frozen=True, slots=True)
class ProfileInvariantIssue:
    """스키마만으로 표현하기 어려운 profile report 불일치."""

    location: str
    message: str


def validate_profile_report_invariants(
    report: Mapping[str, Any],
) -> tuple[ProfileInvariantIssue, ...]:
    """집계·샘플링·중복 및 요약 통계의 교차 불변식을 검증한다.

    호출자는 먼저 profile-report JSON Schema를 검증해야 한다. 생성기는 dataclass를
    사전으로 바꿔 전달하고, 외부 보고서 파서는 스키마 통과 문서를 그대로 전달한다.
    """

    issues: list[ProfileInvariantIssue] = []
    files = _mapping_items(report["files"])
    columns = _mapping_items(report["columns"])
    limits = _mapping(report["limits"])

    if report["file_count"] != len(files) or report["file_count"] < 1:
        issues.append(
            _issue("file_count", "보고서의 파일 수 집계가 파일 목록과 일치하지 않습니다.")
        )
    if report["total_size_bytes"] != sum(item["size_bytes"] for item in files):
        issues.append(
            _issue(
                "total_size_bytes",
                "보고서의 전체 크기 집계가 파일별 집계와 일치하지 않습니다.",
            )
        )
    if report["record_count"] != sum(item["record_count"] for item in files):
        issues.append(
            _issue("record_count", "보고서의 레코드 수 집계가 파일별 집계와 일치하지 않습니다.")
        )
    if report["empty_record_count"] != sum(item["empty_record_count"] for item in files):
        issues.append(
            _issue(
                "empty_record_count",
                "보고서의 빈 레코드 집계가 파일별 집계와 일치하지 않습니다.",
            )
        )
    if report["invalid_record_count"] != sum(item["invalid_record_count"] for item in files):
        issues.append(
            _issue(
                "invalid_record_count",
                "보고서의 오류 레코드 집계가 파일별 집계와 일치하지 않습니다.",
            )
        )
    for index, item in enumerate(files):
        if (
            item["empty_record_count"] > item["record_count"]
            or item["invalid_record_count"] > item["record_count"]
        ):
            issues.append(
                _issue(
                    f"files.{index}",
                    "파일별 레코드 집계가 논리적으로 일치하지 않습니다.",
                )
            )
    if report["empty_record_count"] > report["record_count"]:
        issues.append(_issue("empty_record_count", "빈 레코드 수가 전체 레코드 수를 초과합니다."))
    if report["invalid_record_count"] > report["record_count"]:
        issues.append(
            _issue("invalid_record_count", "오류 레코드 수가 전체 레코드 수를 초과합니다.")
        )

    if report["file_count"] > limits["max_files"]:
        issues.append(
            _issue("file_count", "보고서의 파일 수가 선언된 max_files 한도를 초과합니다.")
        )
    if report["total_size_bytes"] > limits["max_total_bytes"]:
        issues.append(
            _issue(
                "total_size_bytes",
                "보고서의 전체 크기가 선언된 max_total_bytes 한도를 초과합니다.",
            )
        )
    for index, item in enumerate(files):
        if item["size_bytes"] > limits["max_file_bytes"]:
            issues.append(
                _issue(
                    f"files.{index}.size_bytes",
                    "보고서의 개별 파일 크기가 선언된 max_file_bytes 한도를 초과합니다.",
                )
            )
    if report["record_count"] > limits["max_records"]:
        issues.append(
            _issue(
                "record_count",
                "보고서의 레코드 수가 선언된 max_records 한도를 초과합니다.",
            )
        )

    file_formats = {item["format"] for item in files}
    formats = report["formats"]
    if set(formats) != file_formats or len(formats) != len(file_formats):
        issues.append(_issue("formats", "보고서의 형식 목록이 파일별 형식과 일치하지 않습니다."))
    has_tabular = any(value in {"csv", "tsv"} for value in formats)
    has_text = any(value in {"jsonl", "txt"} for value in formats)
    expected_profile_type = (
        "mixed" if has_tabular and has_text else "tabular" if has_tabular else "text"
    )
    if report["profile_type"] != expected_profile_type:
        issues.append(
            _issue("profile_type", "보고서의 프로필 유형이 파일 형식과 일치하지 않습니다.")
        )

    sampling = _mapping(report["sampling"])
    if sampling["population_size"] > report["record_count"]:
        issues.append(
            _issue(
                "sampling.population_size",
                "샘플링 모집단이 전체 레코드 수를 초과합니다.",
            )
        )
    expected_analyzed = min(sampling["requested_size"], sampling["population_size"])
    if sampling["analyzed_size"] != expected_analyzed:
        issues.append(
            _issue(
                "sampling.analyzed_size",
                "샘플링 분석 크기가 요청 크기와 모집단에 맞지 않습니다.",
            )
        )

    record_length = _mapping(report["record_length"])
    if record_length["count"] != sampling["analyzed_size"]:
        issues.append(
            _issue(
                "record_length.count",
                "레코드 길이 통계가 분석 샘플 수와 일치하지 않습니다.",
            )
        )
    issues.extend(
        _validate_numeric_summary(record_length, location="record_length", label="레코드 길이")
    )

    duplicate = _mapping(report["duplicate_signal"])
    if (
        duplicate["unique_record_count"] + duplicate["duplicate_record_count"]
        != report["record_count"]
    ):
        issues.append(
            _issue(
                "duplicate_signal",
                "중복 집계가 전체 레코드 수와 일치하지 않습니다.",
            )
        )
    expected_ratio = (
        duplicate["duplicate_record_count"] / report["record_count"]
        if report["record_count"]
        else 0.0
    )
    if not math.isclose(
        duplicate["duplicate_ratio"],
        expected_ratio,
        rel_tol=1e-12,
        abs_tol=1e-12,
    ):
        issues.append(
            _issue(
                "duplicate_signal.duplicate_ratio",
                "중복 비율이 중복 레코드 수와 일치하지 않습니다.",
            )
        )

    for index, column in enumerate(columns):
        prefix = f"columns.{index}"
        if column["analyzed_records"] > sampling["analyzed_size"]:
            issues.append(
                _issue(
                    f"{prefix}.analyzed_records",
                    "열 분석 수가 전체 분석 샘플 수를 초과합니다.",
                )
            )
        if column["present_count"] + column["missing_count"] != column["analyzed_records"]:
            issues.append(_issue(prefix, "열의 존재·누락 집계가 분석 수와 일치하지 않습니다."))
        if column["empty_count"] + column["non_empty_count"] != column["present_count"]:
            issues.append(
                _issue(prefix, "열의 빈 값·비어 있지 않은 값 집계가 존재 수와 일치하지 않습니다.")
            )
        if column["unique_non_empty_count"] > column["non_empty_count"]:
            issues.append(
                _issue(
                    f"{prefix}.unique_non_empty_count",
                    "열의 고유값 수가 비어 있지 않은 값 수를 초과합니다.",
                )
            )
        value_length = _mapping(column["value_length"])
        if value_length["count"] != column["non_empty_count"]:
            issues.append(
                _issue(
                    f"{prefix}.value_length.count",
                    "열 값 길이 통계가 비어 있지 않은 값 수와 일치하지 않습니다.",
                )
            )
        issues.extend(
            _validate_numeric_summary(
                value_length,
                location=f"{prefix}.value_length",
                label="열 값 길이",
            )
        )

    label_distribution = _mapping(report["label_distribution"])
    if sum(label_distribution.values()) > sampling["analyzed_size"]:
        issues.append(
            _issue(
                "label_distribution",
                "라벨 분포 합계가 분석 샘플 수를 초과합니다.",
            )
        )
    if report["label_value_mode"] == "sha256" and any(
        key != "__other__" and not _is_hashed_identifier(key) for key in label_distribution
    ):
        issues.append(
            _issue(
                "label_distribution",
                "보고서에 비공개 처리되지 않은 라벨 값이 포함되어 있습니다.",
            )
        )
    if report["label_value_mode"] == "plain" and any(
        key != "__other__" and (not key.startswith("value:") or _contains_unsafe_text(key))
        for key in label_distribution
    ):
        issues.append(
            _issue(
                "label_distribution",
                "보고서에 안전하지 않은 평문 라벨 값이 포함되어 있습니다.",
            )
        )

    return tuple(issues)


def _validate_numeric_summary(
    summary: Mapping[str, Any],
    *,
    location: str,
    label: str,
) -> tuple[ProfileInvariantIssue, ...]:
    if summary["count"] == 0:
        if (summary["minimum"], summary["maximum"], summary["mean"]) != (None, None, None):
            return (_issue(location, f"{label} 빈 통계의 값이 null이 아닙니다."),)
        return ()
    if summary["minimum"] is None or summary["maximum"] is None or summary["mean"] is None:
        return (_issue(location, f"{label} 통계에 필요한 값이 없습니다."),)
    if not summary["minimum"] <= summary["mean"] <= summary["maximum"]:
        return (_issue(location, f"{label} 통계의 최소·평균·최대가 일치하지 않습니다."),)
    return ()


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _mapping_items(value: object) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return ()
    return tuple(item for item in value if isinstance(item, Mapping))


def _issue(location: str, message: str) -> ProfileInvariantIssue:
    return ProfileInvariantIssue(location=location, message=message)


def _is_hashed_identifier(value: str) -> bool:
    return (
        len(value) == 23
        and value.startswith("sha256:")
        and all(character in "0123456789abcdef" for character in value[7:])
    )


def _contains_unsafe_text(value: str) -> bool:
    return any(
        ord(character) < 32 or ord(character) == 127 or ord(character) in _BIDI_CONTROL_CODEPOINTS
        for character in value
    )
