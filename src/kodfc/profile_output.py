"""프로파일링 결과의 검증 가능한 JSON·YAML·Markdown 출력."""

from __future__ import annotations

import html
import json
import math
import os
import secrets
import shlex
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final, Literal, cast

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from kodfc.errors import KODFCError
from kodfc.profilers import ProfileConfig, ProfileReport
from kodfc.profilers.models import DATASET_ID_PATTERN
from kodfc.schema_store import load_schema

SUPPORTED_PROFILE_FORMATS: Final[tuple[str, ...]] = ("csv", "jsonl", "tsv", "txt")
BIDI_CONTROL_CODEPOINTS: Final[frozenset[int]] = frozenset(
    {
        0x061C,
        0x200E,
        0x200F,
        *range(0x202A, 0x202F),
        *range(0x2066, 0x206A),
    }
)
type ProfileOutputFormat = Literal["json", "yaml", "markdown"]


class ProfileOutputError(KODFCError):
    """보고서와 출력 설정이 일치하지 않거나 안전하지 않을 때 발생한다."""


@dataclass(frozen=True, slots=True)
class _OutputDestination:
    parent: Path
    name: str
    device: int
    inode: int


def build_reproduction_command(
    report: ProfileReport,
    *,
    config: ProfileConfig,
    output_format: ProfileOutputFormat = "json",
) -> str:
    """동일한 상대 입력과 제한을 사용하는 POSIX 셸용 재현 명령을 반환한다.

    명령은 ``allowed_root``의 절대경로를 노출하지 않는다. 사용자는 원래
    ``allowed_root`` 디렉터리에서 명령을 실행해야 한다.
    """

    _validate_report_config(report, config)
    if output_format not in {"json", "yaml", "markdown"}:
        raise ProfileOutputError("출력 형식은 json, yaml, markdown 중 하나여야 합니다.")

    arguments = [
        "kodfc",
        "profile",
        "--allowed-root",
        ".",
        "--output-format",
        output_format,
        "--sample-size",
        str(config.sample_size),
        "--seed",
        str(config.seed),
        "--max-files",
        str(config.max_files),
        "--max-total-bytes",
        str(config.max_total_bytes),
        "--max-file-bytes",
        str(config.max_file_bytes),
        "--max-records",
        str(config.max_records),
        "--max-label-values",
        str(config.max_label_values),
        "--max-columns",
        str(config.max_columns),
        "--max-column-name-length",
        str(config.max_column_name_length),
    ]
    # 기본 모드의 보고서에는 원문 대신 재선택 가능한 공개 열 식별자가 들어간다.
    if report.label_column is not None:
        arguments.append(f"--label-column={report.label_column}")
    if config.include_label_values:
        arguments.append("--include-label-values")
    if config.include_column_names:
        arguments.append("--include-column-names")
    if not config.has_header:
        arguments.append("--no-header")
    if report.dataset_id is not None:
        arguments.extend(("--dataset-id", report.dataset_id))
    arguments.extend(("--", report.input_path))
    return shlex.join(arguments)


def build_profile_document(
    report: ProfileReport,
    *,
    config: ProfileConfig,
    reproduction_format: ProfileOutputFormat = "json",
) -> dict[str, Any]:
    """JSON Schema로 검증할 수 있는 프로파일 보고서 문서를 만든다."""

    _validate_report_config(report, config)
    document = report.to_dict()
    document["supported_formats"] = list(SUPPORTED_PROFILE_FORMATS)
    document["reproduction_command"] = build_reproduction_command(
        report,
        config=config,
        output_format=reproduction_format,
    )

    # dataclasses.asdict()가 보존한 tuple도 JSON/YAML에서 동일한 list가 되도록
    # 표준 JSON 자료형으로 한 번 정규화한다.
    try:
        normalized = json.loads(json.dumps(document, ensure_ascii=False, allow_nan=False))
    except (RecursionError, TypeError, ValueError) as error:
        raise ProfileOutputError(
            "PROFILE_REPORT_INVALID: 보고서를 안전한 JSON 값으로 변환할 수 없습니다."
        ) from error
    result = cast(dict[str, Any], normalized)
    validator = Draft202012Validator(
        load_schema("profile-report"),
        format_checker=FormatChecker(),
    )
    if next(validator.iter_errors(result), None) is not None:
        raise ProfileOutputError(
            "PROFILE_REPORT_INVALID: 보고서가 profile-report 스키마와 일치하지 않습니다."
        )
    return result


def render_profile_json(
    report: ProfileReport,
    *,
    config: ProfileConfig,
    indent: int | None = 2,
) -> str:
    """프로파일 보고서를 결정적인 UTF-8 JSON 문자열로 렌더링한다."""

    document = build_profile_document(report, config=config, reproduction_format="json")
    return (
        json.dumps(
            document,
            ensure_ascii=False,
            allow_nan=False,
            indent=indent,
            sort_keys=True,
        )
        + "\n"
    )


def render_profile_yaml(
    report: ProfileReport,
    *,
    config: ProfileConfig,
) -> str:
    """프로파일 보고서를 JSON과 의미가 같은 안전한 YAML로 렌더링한다."""

    document = build_profile_document(report, config=config, reproduction_format="yaml")
    return yaml.safe_dump(
        document,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=True,
        width=100,
    )


def render_profile_markdown(
    report: ProfileReport,
    *,
    config: ProfileConfig,
) -> str:
    """라벨 값 자체를 노출하지 않는 한국어 Markdown 요약을 렌더링한다."""

    document = build_profile_document(report, config=config, reproduction_format="markdown")
    limits = cast(dict[str, int], document["limits"])
    sampling = report.sampling
    duplicate = report.duplicate_signal
    evidence_rows: list[str] = []
    if report.dataset_id is not None:
        evidence_rows.append(f"| 데이터셋 ID | {_markdown_text(report.dataset_id)} |")
    environment = report.execution_environment
    if environment is not None:
        evidence_rows.extend(
            (
                f"| Python 구현 | {_markdown_text(environment.python_implementation)} |",
                f"| Python 버전 | {_markdown_text(environment.python_version)} |",
                f"| 플랫폼 | {_markdown_text(environment.platform_system)} |",
                f"| 플랫폼 릴리스 | {_markdown_text(environment.platform_release)} |",
                f"| 머신 아키텍처 | {_markdown_text(environment.platform_machine)} |",
            )
        )

    lines = [
        "# KODFC 데이터셋 프로파일링 보고서",
        "",
        "이 문서는 원본 레코드를 포함하지 않는 집계 결과입니다.",
        "",
        "## 실행 정보",
        "",
        "| 항목 | 값 |",
        "|---|---:|",
        f"| 스키마 버전 | {_markdown_text(report.schema_version)} |",
        f"| 도구 버전 | {_markdown_text(report.tool_version)} |",
        *evidence_rows,
        f"| 허용 루트 기준 상대 입력 | {_markdown_text(report.input_path)} |",
        f"| 입력 지문 | {_markdown_text(report.input_fingerprint)} |",
        f"| 프로필 유형 | {_markdown_text(report.profile_type)} |",
        f"| 분석 형식 | {_markdown_text(', '.join(report.formats))} |",
        f"| 지원 형식 | {_markdown_text(', '.join(SUPPORTED_PROFILE_FORMATS))} |",
        "",
        "## 집계 결과",
        "",
        "| 항목 | 값 |",
        "|---|---:|",
        f"| 파일 수 | {report.file_count} |",
        f"| 전체 크기(바이트) | {report.total_size_bytes} |",
        f"| 레코드 수 | {report.record_count} |",
        f"| 빈 레코드 수 | {report.empty_record_count} |",
        f"| 유효하지 않은 레코드 수 | {report.invalid_record_count} |",
        f"| 정확 중복 후보 수 | {duplicate.duplicate_record_count} |",
        f"| 정확 중복 비율 | {duplicate.duplicate_ratio:.6f} |",
        "",
        "## 샘플링",
        "",
        "| 항목 | 값 |",
        "|---|---:|",
        f"| 방식 | {_markdown_text(sampling.strategy)} |",
        f"| 시드 | {sampling.seed} |",
        f"| 요청 크기 | {sampling.requested_size} |",
        f"| 모집단 크기 | {sampling.population_size} |",
        f"| 분석 크기 | {sampling.analyzed_size} |",
        "",
        "## 적용한 제한",
        "",
        "| 제한 | 값 |",
        "|---|---:|",
    ]
    for name in (
        "max_files",
        "max_total_bytes",
        "max_file_bytes",
        "max_records",
        "sample_size",
        "max_label_values",
    ):
        lines.append(f"| {_markdown_text(name)} | {limits[name]} |")

    lines.extend(
        [
            "",
            "## 레코드 길이",
            "",
            "| 관측 수 | 최소 | 최대 | 평균 |",
            "|---:|---:|---:|---:|",
            (
                f"| {report.record_length.count} | "
                f"{_number(report.record_length.minimum)} | "
                f"{_number(report.record_length.maximum)} | "
                f"{_number(report.record_length.mean)} |"
            ),
            "",
            "## 열 통계",
            "",
        ]
    )
    if report.columns:
        lines.extend(
            [
                "| 열 | 분석 | 존재 | 누락 | 빈 값 | 비어 있지 않음 | 고유값 신호 |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for column in report.columns:
            lines.append(
                f"| {_markdown_text(column.name)} | {column.analyzed_records} | "
                f"{column.present_count} | {column.missing_count} | {column.empty_count} | "
                f"{column.non_empty_count} | {column.unique_non_empty_count} |"
            )
    else:
        lines.append("구조화된 열 통계가 없습니다.")

    lines.extend(
        [
            "",
            "## 라벨 분포",
            "",
            f"- 라벨 열: {_markdown_text(report.label_column or '없음')}",
            f"- 기계 판독 출력의 라벨 값 모드: {_markdown_text(report.label_value_mode)}",
            "- Markdown에서는 라벨 값과 해시를 모두 표시하지 않습니다.",
            "",
        ]
    )
    if report.label_distribution:
        lines.extend(["| 라벨 | 건수 |", "|---|---:|"])
        for index, count in enumerate(report.label_distribution.values(), start=1):
            lines.append(f"| 라벨 {index} (마스킹됨) | {count} |")
    else:
        lines.append("집계된 라벨 값이 없습니다.")

    lines.extend(["", "## 파일별 집계", ""])
    if report.files:
        lines.extend(
            [
                "| 상대 경로 | 형식 | 크기 | 레코드 | 빈 레코드 | 오류 레코드 | 열 수 |",
                "|---|---|---:|---:|---:|---:|---:|",
            ]
        )
        for file in report.files:
            lines.append(
                f"| {_markdown_text(file.path)} | {_markdown_text(file.format)} | "
                f"{file.size_bytes} | {file.record_count} | {file.empty_record_count} | "
                f"{file.invalid_record_count} | {len(file.columns)} |"
            )

    lines.extend(["", "## 주의사항", ""])
    if report.warnings:
        lines.extend(f"- {_markdown_text(warning)}" for warning in report.warnings)
    else:
        lines.append("- 기록된 주의사항이 없습니다.")

    lines.extend(
        [
            "",
            "## 재현 명령",
            "",
            "아래 명령은 원래 허용 루트 디렉터리에서 실행합니다.",
            "",
            f"    {document['reproduction_command']}",
            "",
        ]
    )
    return "\n".join(lines)


def render_profile(
    report: ProfileReport,
    *,
    config: ProfileConfig,
    output_format: ProfileOutputFormat,
) -> str:
    """요청한 기계 판독 또는 문서 형식으로 프로파일 보고서를 렌더링한다."""

    if output_format == "json":
        return render_profile_json(report, config=config)
    if output_format == "yaml":
        return render_profile_yaml(report, config=config)
    if output_format == "markdown":
        return render_profile_markdown(report, config=config)
    raise ProfileOutputError("출력 형식은 json, yaml, markdown 중 하나여야 합니다.")


def write_profile_output(
    path: Path,
    content: str,
    *,
    force: bool = False,
    protected_input: Path | None = None,
) -> None:
    """프로파일 보고서를 디렉터리 FD에 고정해 원자적으로 저장한다.

    ``protected_input``이 파일이면 같은 파일을, 디렉터리이면 그 내부의 모든 경로를
    출력 대상으로 사용할 수 없다. 보호 입력이 있으면 ``force=True``여도 기존 출력
    이름을 원자적으로 교체하지 않으므로 경로 rename 경합이 분석 원본을 파괴하지 못한다.
    """

    destination = _prepare_output_destination(path, protected_input=protected_input)
    output_name = destination.name
    directory_descriptor = _open_output_directory(destination)
    temporary_name = f".{output_name}.{secrets.token_hex(12)}.tmp"
    temporary_descriptor = -1
    try:
        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        try:
            temporary_descriptor = os.open(
                temporary_name,
                flags,
                0o600,
                dir_fd=directory_descriptor,
            )
            payload = content.encode("utf-8")
            offset = 0
            while offset < len(payload):
                written = os.write(temporary_descriptor, payload[offset:])
                if written <= 0:
                    raise OSError("short write")
                offset += written
            os.fsync(temporary_descriptor)
        except (OSError, UnicodeError) as error:
            raise ProfileOutputError(
                "PROFILE_OUTPUT_INVALID: 임시 출력 파일을 안전하게 기록할 수 없습니다."
            ) from error
        finally:
            if temporary_descriptor >= 0:
                os.close(temporary_descriptor)
                temporary_descriptor = -1

        _verify_output_destination(
            destination,
            directory_descriptor=directory_descriptor,
            protected_input=protected_input,
        )
        try:
            # 분석 입력을 보호하는 호출에서는 기존 이름을 절대 교체하지 않는다.
            # 디렉터리가 게시 직전에 rename되어도 hard-link의 no-clobber 성질이
            # 원본 파일 덮어쓰기를 막는다.
            if force and protected_input is None:
                os.replace(
                    temporary_name,
                    output_name,
                    src_dir_fd=directory_descriptor,
                    dst_dir_fd=directory_descriptor,
                )
            else:
                os.link(
                    temporary_name,
                    output_name,
                    src_dir_fd=directory_descriptor,
                    dst_dir_fd=directory_descriptor,
                    follow_symlinks=False,
                )
            os.fsync(directory_descriptor)
        except FileExistsError as error:
            raise ProfileOutputError(
                f"PROFILE_OUTPUT_EXISTS: 기존 출력 파일을 덮어쓰지 않습니다: {output_name}"
            ) from error
        except OSError as error:
            raise ProfileOutputError(
                "PROFILE_OUTPUT_INVALID: 출력 파일을 저장할 수 없습니다."
            ) from error
    finally:
        if temporary_descriptor >= 0:
            os.close(temporary_descriptor)
        try:
            os.unlink(temporary_name, dir_fd=directory_descriptor)
        except FileNotFoundError:
            pass
        except OSError:
            # 저장 결과와 원본 보존 여부를 바꾸지 않는 임시 파일 정리 실패이다.
            pass
        os.close(directory_descriptor)


def _validate_report_config(report: ProfileReport, config: ProfileConfig) -> None:
    _validate_relative_input(report.input_path)
    if report.dataset_id is not None and not DATASET_ID_PATTERN.fullmatch(report.dataset_id):
        raise ProfileOutputError("보고서의 dataset_id 형식이 올바르지 않습니다.")
    if report.execution_environment is not None:
        environment_values = (
            report.execution_environment.python_implementation,
            report.execution_environment.python_version,
            report.execution_environment.platform_system,
            report.execution_environment.platform_release,
            report.execution_environment.platform_machine,
        )
        if any(
            not isinstance(value, str)
            or not value
            or len(value) > 256
            or _contains_unsafe_text(value)
            for value in environment_values
        ):
            raise ProfileOutputError("보고서의 실행 환경 정보가 올바르지 않습니다.")
    unsupported = set(report.formats).difference(SUPPORTED_PROFILE_FORMATS)
    if unsupported:
        names = ", ".join(sorted(unsupported))
        raise ProfileOutputError(f"지원하지 않는 프로파일 형식이 포함되어 있습니다: {names}")
    if report.sampling.seed != config.seed:
        raise ProfileOutputError("보고서의 샘플링 시드와 출력 설정이 일치하지 않습니다.")
    if report.sampling.requested_size != config.sample_size:
        raise ProfileOutputError("보고서의 샘플 크기와 출력 설정이 일치하지 않습니다.")
    expected_limits = (
        config.max_files,
        config.max_total_bytes,
        config.max_file_bytes,
        config.max_records,
        config.sample_size,
        config.max_label_values,
        config.max_columns,
        config.max_column_name_length,
    )
    actual_limits = (
        report.limits.max_files,
        report.limits.max_total_bytes,
        report.limits.max_file_bytes,
        report.limits.max_records,
        report.limits.sample_size,
        report.limits.max_label_values,
        report.limits.max_columns,
        report.limits.max_column_name_length,
    )
    if actual_limits != expected_limits:
        raise ProfileOutputError("보고서의 실행 제한과 출력 설정이 일치하지 않습니다.")
    expected_mode = "plain" if config.include_label_values else "sha256"
    if report.label_value_mode != expected_mode:
        raise ProfileOutputError("보고서의 라벨 값 모드와 출력 설정이 일치하지 않습니다.")
    expected_column_mode = "plain" if config.include_column_names else "sha256"
    if report.column_name_mode != expected_column_mode:
        raise ProfileOutputError("보고서의 열 이름 모드와 출력 설정이 일치하지 않습니다.")
    if report.has_header != config.has_header:
        raise ProfileOutputError("보고서의 헤더 설정과 출력 설정이 일치하지 않습니다.")
    if expected_column_mode == "sha256":
        public_column_names = [column.name for column in report.columns]
        public_column_names.extend(name for file in report.files for name in file.columns)
        if report.label_column is not None:
            public_column_names.append(report.label_column)
        if any(not _is_hashed_identifier(name) for name in public_column_names):
            raise ProfileOutputError("보고서에 비공개 처리되지 않은 열 이름이 포함되어 있습니다.")
    else:
        public_column_names = [column.name for column in report.columns]
        public_column_names.extend(name for file in report.files for name in file.columns)
        if report.label_column is not None:
            public_column_names.append(report.label_column)
        if any(
            len(name) > config.max_column_name_length or _contains_unsafe_text(name)
            for name in public_column_names
        ):
            raise ProfileOutputError("보고서에 안전하지 않은 평문 열 이름이 포함되어 있습니다.")
    if report.file_count > config.max_files:
        raise ProfileOutputError("보고서의 파일 수가 출력 설정 한도를 초과합니다.")
    if report.total_size_bytes > config.max_total_bytes:
        raise ProfileOutputError("보고서의 전체 크기가 출력 설정 한도를 초과합니다.")
    if report.record_count > config.max_records:
        raise ProfileOutputError("보고서의 레코드 수가 출력 설정 한도를 초과합니다.")
    if any(file.size_bytes > config.max_file_bytes for file in report.files):
        raise ProfileOutputError("보고서의 개별 파일 크기가 출력 설정 한도를 초과합니다.")
    if len(report.columns) > config.max_columns:
        raise ProfileOutputError("보고서의 열 수가 출력 설정 한도를 초과합니다.")
    if any(len(file.columns) > config.max_columns for file in report.files):
        raise ProfileOutputError("보고서의 파일별 열 수가 출력 설정 한도를 초과합니다.")
    if len(report.label_distribution) > config.max_label_values + 1:
        raise ProfileOutputError("보고서의 라벨 분포가 출력 설정 한도를 초과합니다.")

    _validate_report_invariants(report)


def _validate_report_invariants(report: ProfileReport) -> None:
    """스키마로 표현하기 어려운 교차 필드 불변식을 검증한다."""

    if report.file_count != len(report.files) or report.file_count < 1:
        raise ProfileOutputError("보고서의 파일 수 집계가 파일 목록과 일치하지 않습니다.")
    if report.total_size_bytes != sum(item.size_bytes for item in report.files):
        raise ProfileOutputError("보고서의 전체 크기 집계가 파일별 집계와 일치하지 않습니다.")
    if report.record_count != sum(item.record_count for item in report.files):
        raise ProfileOutputError("보고서의 레코드 수 집계가 파일별 집계와 일치하지 않습니다.")
    if report.empty_record_count != sum(item.empty_record_count for item in report.files):
        raise ProfileOutputError("보고서의 빈 레코드 집계가 파일별 집계와 일치하지 않습니다.")
    if report.invalid_record_count != sum(item.invalid_record_count for item in report.files):
        raise ProfileOutputError("보고서의 오류 레코드 집계가 파일별 집계와 일치하지 않습니다.")
    if any(
        item.empty_record_count > item.record_count or item.invalid_record_count > item.record_count
        for item in report.files
    ):
        raise ProfileOutputError("파일별 레코드 집계가 논리적으로 일치하지 않습니다.")
    if report.empty_record_count > report.record_count:
        raise ProfileOutputError("빈 레코드 수가 전체 레코드 수를 초과합니다.")
    if report.invalid_record_count > report.record_count:
        raise ProfileOutputError("오류 레코드 수가 전체 레코드 수를 초과합니다.")

    file_formats = {item.format for item in report.files}
    if set(report.formats) != file_formats or len(report.formats) != len(file_formats):
        raise ProfileOutputError("보고서의 형식 목록이 파일별 형식과 일치하지 않습니다.")
    has_tabular = any(value in {"csv", "tsv"} for value in report.formats)
    has_text = any(value in {"jsonl", "txt"} for value in report.formats)
    expected_profile_type = (
        "mixed" if has_tabular and has_text else "tabular" if has_tabular else "text"
    )
    if report.profile_type != expected_profile_type:
        raise ProfileOutputError("보고서의 프로필 유형이 파일 형식과 일치하지 않습니다.")

    sampling = report.sampling
    if sampling.population_size > report.record_count:
        raise ProfileOutputError("샘플링 모집단이 전체 레코드 수를 초과합니다.")
    expected_analyzed = min(sampling.requested_size, sampling.population_size)
    if sampling.analyzed_size != expected_analyzed:
        raise ProfileOutputError("샘플링 분석 크기가 요청 크기와 모집단에 맞지 않습니다.")
    if report.record_length.count != sampling.analyzed_size:
        raise ProfileOutputError("레코드 길이 통계가 분석 샘플 수와 일치하지 않습니다.")
    _validate_numeric_summary(report.record_length, label="레코드 길이")

    duplicate = report.duplicate_signal
    if duplicate.unique_record_count + duplicate.duplicate_record_count != report.record_count:
        raise ProfileOutputError("중복 집계가 전체 레코드 수와 일치하지 않습니다.")
    expected_ratio = (
        duplicate.duplicate_record_count / report.record_count if report.record_count else 0.0
    )
    if not math.isclose(duplicate.duplicate_ratio, expected_ratio, rel_tol=1e-12, abs_tol=1e-12):
        raise ProfileOutputError("중복 비율이 중복 레코드 수와 일치하지 않습니다.")

    for column in report.columns:
        if column.analyzed_records > sampling.analyzed_size:
            raise ProfileOutputError("열 분석 수가 전체 분석 샘플 수를 초과합니다.")
        if column.present_count + column.missing_count != column.analyzed_records:
            raise ProfileOutputError("열의 존재·누락 집계가 분석 수와 일치하지 않습니다.")
        if column.empty_count + column.non_empty_count != column.present_count:
            raise ProfileOutputError(
                "열의 빈 값·비어 있지 않은 값 집계가 존재 수와 일치하지 않습니다."
            )
        if column.unique_non_empty_count > column.non_empty_count:
            raise ProfileOutputError("열의 고유값 수가 비어 있지 않은 값 수를 초과합니다.")
        if column.value_length.count != column.non_empty_count:
            raise ProfileOutputError("열 값 길이 통계가 비어 있지 않은 값 수와 일치하지 않습니다.")
        _validate_numeric_summary(column.value_length, label="열 값 길이")

    if sum(report.label_distribution.values()) > sampling.analyzed_size:
        raise ProfileOutputError("라벨 분포 합계가 분석 샘플 수를 초과합니다.")
    if report.label_value_mode == "sha256":
        if any(
            key != "__other__" and not _is_hashed_identifier(key)
            for key in report.label_distribution
        ):
            raise ProfileOutputError("보고서에 비공개 처리되지 않은 라벨 값이 포함되어 있습니다.")
    elif report.label_value_mode == "plain":
        if any(
            key != "__other__" and (not key.startswith("value:") or _contains_unsafe_text(key))
            for key in report.label_distribution
        ):
            raise ProfileOutputError("보고서에 안전하지 않은 평문 라벨 값이 포함되어 있습니다.")


def _validate_numeric_summary(summary: Any, *, label: str) -> None:
    if summary.count == 0:
        if (summary.minimum, summary.maximum, summary.mean) != (None, None, None):
            raise ProfileOutputError(f"{label} 빈 통계의 값이 null이 아닙니다.")
        return
    if summary.minimum is None or summary.maximum is None or summary.mean is None:
        raise ProfileOutputError(f"{label} 통계에 필요한 값이 없습니다.")
    if not summary.minimum <= summary.mean <= summary.maximum:
        raise ProfileOutputError(f"{label} 통계의 최소·평균·최대가 일치하지 않습니다.")


def _is_hashed_identifier(value: str) -> bool:
    return (
        len(value) == 23
        and value.startswith("sha256:")
        and all(character in "0123456789abcdef" for character in value[7:])
    )


def _contains_unsafe_text(value: str) -> bool:
    return any(
        ord(character) < 32 or ord(character) == 127 or ord(character) in BIDI_CONTROL_CODEPOINTS
        for character in value
    )


def _prepare_output_destination(
    path: Path,
    *,
    protected_input: Path | None,
) -> _OutputDestination:
    output_name = path.name
    if output_name in {"", ".", ".."} or "/" in output_name or _contains_unsafe_text(output_name):
        raise ProfileOutputError("PROFILE_OUTPUT_INVALID: 출력 파일 이름이 올바르지 않습니다.")
    try:
        parent = path.parent.expanduser().resolve(strict=True)
        parent_status = parent.stat()
    except (OSError, RuntimeError) as error:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_INVALID: 출력 디렉터리가 존재하지 않습니다."
        ) from error
    if not stat.S_ISDIR(parent_status.st_mode):
        raise ProfileOutputError("PROFILE_OUTPUT_INVALID: 출력 디렉터리가 아닙니다.")

    candidate = parent / output_name
    _validate_output_separation(candidate, protected_input=protected_input)
    return _OutputDestination(
        parent=parent,
        name=output_name,
        device=parent_status.st_dev,
        inode=parent_status.st_ino,
    )


def _validate_output_separation(path: Path, *, protected_input: Path | None) -> None:
    if protected_input is None:
        return
    try:
        protected = protected_input.expanduser().resolve(strict=True)
        output = path.expanduser().resolve(strict=False)
    except (OSError, RuntimeError) as error:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_INVALID: 입력과 출력 경로를 안전하게 확인할 수 없습니다."
        ) from error

    if protected.is_dir():
        try:
            output.relative_to(protected)
        except ValueError:
            pass
        else:
            raise ProfileOutputError(
                "PROFILE_OUTPUT_CONFLICT: 분석 디렉터리 내부에는 보고서를 저장할 수 없습니다."
            )
    elif output == protected:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_CONFLICT: 분석 입력 파일을 보고서로 덮어쓸 수 없습니다."
        )

    try:
        if output.exists() and protected.is_file() and os.path.samefile(output, protected):
            raise ProfileOutputError(
                "PROFILE_OUTPUT_CONFLICT: 분석 입력 파일의 다른 링크를 덮어쓸 수 없습니다."
            )
    except OSError as error:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_INVALID: 입력과 출력 파일의 동일성을 확인할 수 없습니다."
        ) from error


def _open_output_directory(destination: _OutputDestination) -> int:
    flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        descriptor = os.open(destination.parent, flags)
        actual = os.fstat(descriptor)
    except OSError as error:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_INVALID: 출력 디렉터리를 안전하게 열 수 없습니다."
        ) from error
    if (actual.st_dev, actual.st_ino) != (destination.device, destination.inode):
        os.close(descriptor)
        raise ProfileOutputError("PROFILE_OUTPUT_INVALID: 확인 중 출력 디렉터리가 변경되었습니다.")
    return descriptor


def _verify_output_destination(
    destination: _OutputDestination,
    *,
    directory_descriptor: int,
    protected_input: Path | None,
) -> None:
    """게시 직전에 경로와 열린 디렉터리가 같은 대상을 가리키는지 재확인한다."""

    try:
        current_parent = destination.parent.resolve(strict=True).stat()
        opened_parent = os.fstat(directory_descriptor)
    except (OSError, RuntimeError) as error:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_INVALID: 게시 전에 출력 디렉터리를 확인할 수 없습니다."
        ) from error
    expected = (destination.device, destination.inode)
    if (current_parent.st_dev, current_parent.st_ino) != expected or (
        opened_parent.st_dev,
        opened_parent.st_ino,
    ) != expected:
        raise ProfileOutputError("PROFILE_OUTPUT_INVALID: 확인 중 출력 디렉터리가 변경되었습니다.")

    _validate_output_separation(
        destination.parent / destination.name,
        protected_input=protected_input,
    )
    if protected_input is None:
        return
    try:
        protected = protected_input.expanduser().resolve(strict=True)
        protected_status = protected.stat()
        target_status = os.stat(
            destination.name,
            dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
    except FileNotFoundError:
        return
    except (OSError, RuntimeError) as error:
        raise ProfileOutputError(
            "PROFILE_OUTPUT_INVALID: 입력과 기존 출력 파일을 비교할 수 없습니다."
        ) from error
    if (protected_status.st_dev, protected_status.st_ino) == (
        target_status.st_dev,
        target_status.st_ino,
    ):
        raise ProfileOutputError(
            "PROFILE_OUTPUT_CONFLICT: 분석 입력 파일의 다른 링크를 덮어쓸 수 없습니다."
        )


def _validate_relative_input(value: str) -> None:
    if not value or len(value) > 4096:
        raise ProfileOutputError("입력 경로는 1~4096자의 상대경로여야 합니다.")
    if "\\" in value or any(ord(character) < 32 for character in value):
        raise ProfileOutputError("입력 경로에 허용되지 않는 문자가 있습니다.")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ProfileOutputError("입력 경로는 허용 루트 내부의 상대경로여야 합니다.")
    if len(value) >= 2 and value[0].isalpha() and value[1] == ":":
        raise ProfileOutputError("입력 경로는 드라이브 절대경로일 수 없습니다.")


def _markdown_text(value: str) -> str:
    escaped = html.escape(value, quote=False)
    return escaped.replace("\\", "&#92;").replace("|", "&#124;").replace("\n", " ")


def _number(value: int | float | None) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)
