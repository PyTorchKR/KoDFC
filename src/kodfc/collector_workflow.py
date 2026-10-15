"""로컬 메타데이터 파일을 안전하게 수집하는 결정적 워크플로."""

from __future__ import annotations

import json
import os
import secrets
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, cast

import yaml
from jsonschema import Draft202012Validator, FormatChecker

from kodfc.catalog import CatalogEntry
from kodfc.collectors import (
    AIHubOfflineAdapter,
    AIHubSnapshotFormat,
    CatalogDefaults,
    CatalogFieldMapping,
    CollectionError,
    CollectionResult,
    CsvSourceAdapter,
    JsonSourceAdapter,
    MappingNormalizer,
    NIAAIHubCatalogCsvAdapter,
    NormalizationError,
    SourceAdapter,
    collect_catalog_entries,
    create_aihub_normalizer,
    create_nia_aihub_catalog_normalizer,
)
from kodfc.collectors.normalize import (
    AccessType,
    CatalogStatus,
    UsagePermission,
)
from kodfc.collectors.urls import validate_public_url
from kodfc.errors import KODFCError
from kodfc.json_safety import DuplicateJSONKeyError, iter_jsonl_lines, unique_json_object
from kodfc.schema_store import load_schema, schema_versions
from kodfc.validation import load_yaml_document

type InputFormat = Literal["json", "csv"]
type TextEncoding = Literal["utf-8", "utf-8-sig", "cp949"]

MAX_LOCAL_FILE_BYTES = 32 * 1024 * 1024
CONFIG_VERSION = "0.1.0"
_TEMP_FILE_ATTEMPTS = 128

_TOP_LEVEL_KEYS = frozenset(
    {
        "version",
        "format",
        "source",
        "records_path",
        "delimiter",
        "list_separator",
        "fields",
        "defaults",
    }
)
_SOURCE_KEYS = frozenset({"id", "name"})
_FIELD_KEYS = frozenset(
    {
        "dataset_url",
        "name_ko",
        "name_en",
        "description_ko",
        "description_en",
        "source_dataset_id",
        "provider",
        "domains",
        "modalities",
        "tasks",
        "languages",
        "access_type",
        "sample_available",
        "public_sample_url",
        "instructions_url",
        "access_notes",
        "license_name",
        "license_url",
        "redistribution",
        "commercial_use",
        "attribution_required",
        "license_notes",
        "published_year",
        "updated_at",
        "sample_count",
        "size_bytes",
        "file_formats",
    }
)
_DEFAULT_KEYS = frozenset(
    {
        "domains",
        "modalities",
        "tasks",
        "languages",
        "access_type",
        "sample_available",
        "redistribution",
        "commercial_use",
        "attribution_required",
        "status",
    }
)
_ACCESS_TYPES = frozenset(
    {
        "open",
        "registration_required",
        "application_required",
        "approval_required",
        "restricted",
        "unknown",
    }
)
_USAGE_PERMISSIONS = frozenset({"allowed", "conditional", "prohibited", "unknown"})
_CATALOG_STATUSES = frozenset({"draft", "indexed", "reviewed", "deprecated"})


@dataclass(frozen=True, slots=True)
class CollectionWorkflowConfig:
    """검증된 로컬 수집 설정."""

    input_format: InputFormat
    normalizer: MappingNormalizer
    records_path: str | None = None
    delimiter: str = ","


@dataclass(frozen=True, slots=True)
class CollectionWorkflowResult:
    """수집 결과와 결정적인 JSONL 출력."""

    collection: CollectionResult
    jsonl: str

    @property
    def entries(self) -> tuple[CatalogEntry, ...]:
        """스키마 검증을 통과한 신규 카탈로그 항목."""

        return self.collection.entries

    @property
    def errors(self) -> tuple[CollectionError, ...]:
        """격리된 수집 오류."""

        return self.collection.errors


def load_collection_config(path: Path) -> CollectionWorkflowConfig:
    """일반 UTF-8 YAML 파일에서 알려진 설정만 읽는다."""

    content = read_local_text(path, label="mapping config")
    try:
        document = load_yaml_document(
            path,
            max_bytes=MAX_LOCAL_FILE_BYTES,
            content=content,
        )
    except (OSError, RecursionError, ValueError, yaml.YAMLError) as error:
        raise KODFCError(
            "COLLECT_CONFIG_INVALID: mapping config를 안전하게 해석할 수 없습니다."
        ) from error

    root = _required_mapping(document, label="mapping config")
    _reject_unknown_keys(root, _TOP_LEVEL_KEYS)
    if _required_text(root, "version") != CONFIG_VERSION:
        raise KODFCError(f"COLLECT_CONFIG_INVALID: config version은 {CONFIG_VERSION}이어야 합니다.")

    input_format_value = _required_text(root, "format")
    if input_format_value not in {"json", "csv"}:
        raise KODFCError("COLLECT_CONFIG_INVALID: format은 json 또는 csv여야 합니다.")
    input_format = cast(InputFormat, input_format_value)

    source = _required_mapping(root.get("source"), label="source")
    _reject_unknown_keys(source, _SOURCE_KEYS)
    fields = _required_mapping(root.get("fields"), label="fields")
    _reject_unknown_keys(fields, _FIELD_KEYS)
    defaults_document = root.get("defaults", {})
    defaults_mapping = _required_mapping(defaults_document, label="defaults")
    _reject_unknown_keys(defaults_mapping, _DEFAULT_KEYS)

    records_path = _optional_text(root, "records_path")
    delimiter = _optional_text(root, "delimiter") or ","
    if input_format == "csv" and records_path is not None:
        raise KODFCError("COLLECT_CONFIG_INVALID: CSV 설정에는 records_path를 사용할 수 없습니다.")
    if input_format == "json" and "delimiter" in root:
        raise KODFCError("COLLECT_CONFIG_INVALID: JSON 설정에는 delimiter를 사용할 수 없습니다.")
    if len(delimiter) != 1:
        raise KODFCError("COLLECT_CONFIG_INVALID: delimiter는 문자 하나여야 합니다.")

    try:
        field_mapping = _field_mapping(fields)
        defaults = _catalog_defaults(defaults_mapping)
        normalizer = MappingNormalizer(
            source_id=_required_text(source, "id"),
            source_name=_required_text(source, "name"),
            fields=field_mapping,
            defaults=defaults,
            list_separator=_optional_text(root, "list_separator") or "|",
        )
    except ValueError as error:
        raise KODFCError(
            "COLLECT_CONFIG_INVALID: mapping config의 필드 형식이 올바르지 않습니다."
        ) from error
    return CollectionWorkflowConfig(
        input_format=input_format,
        normalizer=normalizer,
        records_path=records_path,
        delimiter=delimiter,
    )


def collect_from_files(
    input_path: Path,
    config_path: Path,
    *,
    collected_at: date,
    existing_catalog_path: Path | None = None,
    allow_partial: bool = False,
) -> CollectionWorkflowResult:
    """로컬 JSON·CSV 파일을 수집하고 검증된 JSONL을 생성한다."""

    config = load_collection_config(config_path)
    payload = read_local_text(input_path, label="metadata input")

    adapter: SourceAdapter
    if config.input_format == "json":
        adapter = JsonSourceAdapter(
            source_id=config.normalizer.source_id,
            payload=payload,
            records_path=config.records_path,
            max_payload_bytes=MAX_LOCAL_FILE_BYTES,
        )
    else:
        adapter = CsvSourceAdapter(
            source_id=config.normalizer.source_id,
            payload=payload,
            delimiter=config.delimiter,
            max_payload_bytes=MAX_LOCAL_FILE_BYTES,
        )

    return _collect_workflow_result(
        adapter,
        config.normalizer,
        collected_at=collected_at,
        existing_catalog_path=existing_catalog_path,
        allow_partial=allow_partial,
    )


def collect_aihub_snapshot_from_file(
    input_path: Path,
    *,
    input_format: AIHubSnapshotFormat,
    collected_at: date,
    existing_catalog_path: Path | None = None,
    allow_partial: bool = False,
) -> CollectionWorkflowResult:
    """저장된 AIHub 고정 형식 snapshot을 오프라인에서 수집한다."""

    payload = read_local_text(input_path, label="AIHub metadata input")
    adapter = AIHubOfflineAdapter(
        payload=payload,
        input_format=input_format,
        max_payload_bytes=MAX_LOCAL_FILE_BYTES,
    )
    return _collect_workflow_result(
        adapter,
        create_aihub_normalizer(),
        collected_at=collected_at,
        existing_catalog_path=existing_catalog_path,
        allow_partial=allow_partial,
    )


def collect_nia_aihub_catalog_from_file(
    input_path: Path,
    *,
    collected_at: date,
    input_encoding: TextEncoding = "utf-8-sig",
    existing_catalog_path: Path | None = None,
    allow_partial: bool = False,
) -> CollectionWorkflowResult:
    """NIA가 공개한 AIHub 데이터셋 정보 CSV를 오프라인에서 수집한다."""

    payload = read_local_text(
        input_path,
        label="NIA AIHub catalog input",
        encoding=input_encoding,
    )
    adapter = NIAAIHubCatalogCsvAdapter(
        payload=payload,
        max_payload_bytes=MAX_LOCAL_FILE_BYTES,
    )
    return _collect_workflow_result(
        adapter,
        create_nia_aihub_catalog_normalizer(),
        collected_at=collected_at,
        existing_catalog_path=existing_catalog_path,
        allow_partial=allow_partial,
    )


def _collect_workflow_result(
    adapter: SourceAdapter,
    normalizer: MappingNormalizer,
    *,
    collected_at: date,
    existing_catalog_path: Path | None,
    allow_partial: bool,
) -> CollectionWorkflowResult:
    existing_ids: set[str] = set()
    if existing_catalog_path is not None:
        existing_text = read_local_text(existing_catalog_path, label="existing catalog")
        existing_entries = _parse_catalog_jsonl(existing_text, label="기존 카탈로그")
        existing_ids = {
            dataset_id
            for entry in existing_entries
            if isinstance((dataset_id := entry.get("dataset_id")), str)
        }

    collection = collect_catalog_entries(
        adapter,
        normalizer,
        collected_at=collected_at,
        existing_dataset_ids=existing_ids,
    )
    if collection.errors and not allow_partial:
        raise KODFCError(
            "COLLECTION_FAILED: 오류가 있어 결과를 생성하지 않았습니다. "
            f"처리 {collection.processed_count}개, 오류 {len(collection.errors)}개"
        )
    if not collection.entries:
        raise KODFCError("COLLECTION_EMPTY: 반영 가능한 항목이 없어 결과를 생성하지 않았습니다.")

    serialized = serialize_catalog_jsonl(collection.entries)
    return CollectionWorkflowResult(collection=collection, jsonl=serialized)


def serialize_catalog_jsonl(entries: Sequence[CatalogEntry]) -> str:
    """카탈로그 항목을 검증한 뒤 결정적인 JSONL로 직렬화한다."""

    _validate_catalog_entries(entries, label="수집 결과")
    try:
        lines = [
            json.dumps(
                entry,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            for entry in entries
        ]
    except (TypeError, ValueError) as error:
        raise KODFCError("COLLECTION_OUTPUT_INVALID: JSONL을 생성할 수 없습니다.") from error
    return "".join(f"{_escape_line_separators(line)}\n" for line in lines)


def _escape_line_separators(line: str) -> str:
    """``splitlines()`` 기반 도구가 한 행을 나누지 않도록 U+2028·U+2029를 escape한다.

    직렬화된 JSON에서 두 문자는 문자열 값 안에만 나타나므로 escape해도 의미가 같다.
    """

    return line.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def write_catalog_jsonl(path: Path, content: str) -> None:
    """검증된 JSONL을 덮어쓰기 없이 원자적으로 저장한다."""

    _parse_catalog_jsonl(content, label="출력 JSONL")
    output_name = path.name
    if output_name in {"", ".", ".."}:
        raise KODFCError("COLLECTION_OUTPUT_INVALID: 출력 파일명이 올바르지 않습니다.")

    directory_descriptor = _open_output_directory(path.parent)
    temporary_descriptor = -1
    temporary_name: str | None = None
    temporary_stat: os.stat_result | None = None
    operation_error: BaseException | None = None
    try:
        if _directory_entry_exists(directory_descriptor, output_name):
            raise KODFCError("COLLECTION_OUTPUT_EXISTS: 기존 출력 파일을 덮어쓰지 않습니다.")

        temporary_descriptor, temporary_name = _create_temporary_file(directory_descriptor)
        temporary_stat = os.fstat(temporary_descriptor)
        with os.fdopen(
            temporary_descriptor,
            "w",
            encoding="utf-8",
            newline="\n",
        ) as handle:
            temporary_descriptor = -1
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())

        try:
            os.link(
                temporary_name,
                output_name,
                src_dir_fd=directory_descriptor,
                dst_dir_fd=directory_descriptor,
                follow_symlinks=False,
            )
        except FileExistsError as error:
            raise KODFCError(
                "COLLECTION_OUTPUT_EXISTS: 기존 출력 파일을 덮어쓰지 않습니다."
            ) from error

        published_stat = os.stat(
            output_name,
            dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
        if (temporary_stat.st_dev, temporary_stat.st_ino) != (
            published_stat.st_dev,
            published_stat.st_ino,
        ):
            raise KODFCError(
                "COLLECTION_OUTPUT_INVALID: 게시된 출력 파일의 무결성을 확인할 수 없습니다."
            )
        _unlink_temporary_if_owned(
            directory_descriptor,
            temporary_name,
            expected=temporary_stat,
        )
        temporary_name = None
        os.fsync(directory_descriptor)
    except KODFCError as error:
        operation_error = error
        raise
    except OSError as error:
        operation_error = error
        raise KODFCError("COLLECTION_OUTPUT_INVALID: 출력 파일을 저장할 수 없습니다.") from error
    except BaseException as error:
        operation_error = error
        raise
    finally:
        cleanup_error: OSError | None = None
        if temporary_descriptor >= 0:
            try:
                os.close(temporary_descriptor)
            except OSError as error:
                cleanup_error = error
        if temporary_name is not None and temporary_stat is not None:
            try:
                _unlink_temporary_if_owned(
                    directory_descriptor,
                    temporary_name,
                    expected=temporary_stat,
                )
            except OSError as error:
                cleanup_error = cleanup_error or error
        try:
            os.close(directory_descriptor)
        except OSError as error:
            cleanup_error = cleanup_error or error
        if cleanup_error is not None and operation_error is None:
            raise KODFCError(
                "COLLECTION_OUTPUT_INVALID: 임시 출력 파일을 정리할 수 없습니다."
            ) from cleanup_error


def read_local_text(
    path: Path,
    *,
    label: str,
    encoding: TextEncoding = "utf-8",
) -> str:
    """symlink가 아닌 32 MiB 이하 일반 파일을 지정한 문자 인코딩으로 읽는다."""

    if encoding not in {"utf-8", "utf-8-sig", "cp949"}:
        raise ValueError("지원하지 않는 문자 인코딩입니다.")

    try:
        initial = path.lstat()
    except OSError as error:
        raise KODFCError(f"COLLECTION_INPUT_INVALID: {label} 파일을 찾을 수 없습니다.") from error
    if stat.S_ISLNK(initial.st_mode):
        raise KODFCError(f"COLLECTION_INPUT_INVALID: {label} symlink는 허용하지 않습니다.")
    if not stat.S_ISREG(initial.st_mode):
        raise KODFCError(f"COLLECTION_INPUT_INVALID: {label}은 일반 파일이어야 합니다.")
    if initial.st_size > MAX_LOCAL_FILE_BYTES:
        raise KODFCError(f"COLLECTION_INPUT_TOO_LARGE: {label}은 32 MiB를 초과할 수 없습니다.")

    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = -1
    try:
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise KODFCError(f"COLLECTION_INPUT_INVALID: {label}은 일반 파일이어야 합니다.")
        if _file_identity(initial) != _file_identity(opened):
            raise KODFCError(f"COLLECTION_INPUT_INVALID: {label} 파일이 검사 중 변경되었습니다.")
        if opened.st_size > MAX_LOCAL_FILE_BYTES:
            raise KODFCError(f"COLLECTION_INPUT_TOO_LARGE: {label}은 32 MiB를 초과할 수 없습니다.")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = -1
            payload = handle.read(MAX_LOCAL_FILE_BYTES + 1)
            finished = os.fstat(handle.fileno())
            if _file_identity(finished) != _file_identity(opened):
                raise KODFCError(
                    f"COLLECTION_INPUT_INVALID: {label} 파일이 읽는 중 변경되었습니다."
                )
    except KODFCError:
        raise
    except OSError as error:
        raise KODFCError(f"COLLECTION_INPUT_INVALID: {label} 파일을 읽을 수 없습니다.") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)

    if len(payload) > MAX_LOCAL_FILE_BYTES:
        raise KODFCError(f"COLLECTION_INPUT_TOO_LARGE: {label}은 32 MiB를 초과할 수 없습니다.")
    try:
        return payload.decode(encoding)
    except UnicodeDecodeError as error:
        encoding_label = {
            "utf-8": "UTF-8",
            "utf-8-sig": "UTF-8-SIG",
            "cp949": "CP949",
        }[encoding]
        raise KODFCError(
            f"COLLECTION_INPUT_INVALID: {label}을 {encoding_label} 인코딩으로 해석할 수 없습니다."
        ) from error


def _field_mapping(fields: Mapping[object, object]) -> CatalogFieldMapping:
    return CatalogFieldMapping(
        dataset_url=_required_text(fields, "dataset_url"),
        name_ko=_optional_text(fields, "name_ko"),
        name_en=_optional_text(fields, "name_en"),
        description_ko=_optional_text(fields, "description_ko"),
        description_en=_optional_text(fields, "description_en"),
        source_dataset_id=_optional_text(fields, "source_dataset_id"),
        provider=_optional_text(fields, "provider"),
        domains=_optional_text(fields, "domains"),
        modalities=_optional_text(fields, "modalities"),
        tasks=_optional_text(fields, "tasks"),
        languages=_optional_text(fields, "languages"),
        access_type=_optional_text(fields, "access_type"),
        sample_available=_optional_text(fields, "sample_available"),
        public_sample_url=_optional_text(fields, "public_sample_url"),
        instructions_url=_optional_text(fields, "instructions_url"),
        access_notes=_optional_text(fields, "access_notes"),
        license_name=_optional_text(fields, "license_name"),
        license_url=_optional_text(fields, "license_url"),
        redistribution=_optional_text(fields, "redistribution"),
        commercial_use=_optional_text(fields, "commercial_use"),
        attribution_required=_optional_text(fields, "attribution_required"),
        license_notes=_optional_text(fields, "license_notes"),
        published_year=_optional_text(fields, "published_year"),
        updated_at=_optional_text(fields, "updated_at"),
        sample_count=_optional_text(fields, "sample_count"),
        size_bytes=_optional_text(fields, "size_bytes"),
        file_formats=_optional_text(fields, "file_formats"),
    )


def _file_identity(status: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        status.st_dev,
        status.st_ino,
        status.st_size,
        status.st_mtime_ns,
        status.st_ctime_ns,
    )


def _catalog_defaults(document: Mapping[object, object]) -> CatalogDefaults:
    base = CatalogDefaults()
    return CatalogDefaults(
        domains=_string_tuple(document, "domains", default=base.domains),
        modalities=_string_tuple(document, "modalities", default=base.modalities),
        tasks=_string_tuple(document, "tasks", default=base.tasks),
        languages=_string_tuple(document, "languages", default=base.languages),
        access_type=cast(
            AccessType,
            _enum_text(
                document,
                "access_type",
                allowed=_ACCESS_TYPES,
                default=base.access_type,
            ),
        ),
        sample_available=_bool_value(
            document,
            "sample_available",
            default=base.sample_available,
            nullable=True,
        ),
        redistribution=cast(
            UsagePermission,
            _enum_text(
                document,
                "redistribution",
                allowed=_USAGE_PERMISSIONS,
                default=base.redistribution,
            ),
        ),
        commercial_use=cast(
            UsagePermission,
            _enum_text(
                document,
                "commercial_use",
                allowed=_USAGE_PERMISSIONS,
                default=base.commercial_use,
            ),
        ),
        attribution_required=_bool_value(
            document,
            "attribution_required",
            default=base.attribution_required,
            nullable=True,
        ),
        status=cast(
            CatalogStatus,
            _enum_text(
                document,
                "status",
                allowed=_CATALOG_STATUSES,
                default=base.status,
            ),
        ),
    )


def _parse_catalog_jsonl(content: str, *, label: str) -> tuple[CatalogEntry, ...]:
    entries: list[CatalogEntry] = []
    for _, line in iter_jsonl_lines(content):
        if not line.strip():
            continue
        try:
            document = json.loads(line, object_pairs_hook=unique_json_object)
        except (DuplicateJSONKeyError, json.JSONDecodeError, RecursionError) as error:
            raise KODFCError(f"COLLECTION_CATALOG_INVALID: {label}이 유효하지 않습니다.") from error
        if not isinstance(document, dict):
            raise KODFCError(f"COLLECTION_CATALOG_INVALID: {label}이 유효하지 않습니다.")
        entries.append(cast(CatalogEntry, document))
    _validate_catalog_entries(entries, label=label)
    return tuple(entries)


def _validate_catalog_entries(entries: Sequence[CatalogEntry], *, label: str) -> None:
    # 각 항목은 자신이 선언한 schema_version으로 검증한다(수집기 출력은 0.1.0, 변환 출력은 0.2.0).
    validators = {
        version: Draft202012Validator(
            load_schema("catalog", version), format_checker=FormatChecker()
        )
        for version in schema_versions("catalog")
    }
    seen: set[str] = set()
    for entry in entries:
        validator = validators.get(str(entry.get("schema_version")))
        if validator is None or next(validator.iter_errors(entry), None) is not None:
            raise KODFCError(f"COLLECTION_CATALOG_INVALID: {label}이 스키마와 일치하지 않습니다.")
        _validate_catalog_entry_urls(entry, label=label)
        dataset_id = entry.get("dataset_id")
        if not isinstance(dataset_id, str):
            raise KODFCError(f"COLLECTION_CATALOG_INVALID: {label}에 dataset_id가 없습니다.")
        if dataset_id in seen:
            raise KODFCError(f"COLLECTION_CATALOG_INVALID: {label}에 중복 dataset_id가 있습니다.")
        seen.add(dataset_id)


def _validate_catalog_entry_urls(entry: CatalogEntry, *, label: str) -> None:
    source = entry.get("source")
    access = entry.get("access")
    license_document = entry.get("license")
    provenance = entry.get("provenance")
    values: list[tuple[str, object]] = []
    if isinstance(source, Mapping):
        values.append(("dataset_url", source.get("dataset_url")))
    if isinstance(access, Mapping):
        values.extend(
            (
                ("public_sample_url", access.get("public_sample_url")),
                ("instructions_url", access.get("instructions_url")),
            )
        )
    if isinstance(license_document, Mapping):
        values.append(("license_url", license_document.get("url")))
    if isinstance(provenance, Mapping):
        source_urls = provenance.get("source_urls")
        if isinstance(source_urls, Sequence) and not isinstance(
            source_urls,
            (str, bytes, bytearray),
        ):
            values.extend(("provenance_url", value) for value in source_urls)

    try:
        for field, value in values:
            if isinstance(value, str):
                validate_public_url(value, field=field)
    except NormalizationError as error:
        raise KODFCError(
            f"COLLECTION_CATALOG_INVALID: {label}에 안전하지 않은 공개 URL이 있습니다."
        ) from error


def _required_mapping(value: object, *, label: str) -> Mapping[object, object]:
    if not isinstance(value, Mapping):
        raise KODFCError(f"COLLECT_CONFIG_INVALID: {label}은 객체여야 합니다.")
    return cast(Mapping[object, object], value)


def _reject_unknown_keys(document: Mapping[object, object], allowed: frozenset[str]) -> None:
    if any(not isinstance(key, str) or key not in allowed for key in document):
        raise KODFCError("COLLECT_CONFIG_INVALID: 지원하지 않는 설정 키가 있습니다.")


def _required_text(document: Mapping[object, object], key: str) -> str:
    value = document.get(key)
    if not isinstance(value, str) or not value.strip():
        raise KODFCError(f"COLLECT_CONFIG_INVALID: {key} 문자열이 필요합니다.")
    return value.strip()


def _optional_text(document: Mapping[object, object], key: str) -> str | None:
    value = document.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise KODFCError(f"COLLECT_CONFIG_INVALID: {key}는 비어 있지 않은 문자열이어야 합니다.")
    return value.strip()


def _string_tuple(
    document: Mapping[object, object],
    key: str,
    *,
    default: tuple[str, ...],
) -> tuple[str, ...]:
    value = document.get(key)
    if value is None:
        return default
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes, bytearray))
        or not value
        or any(not isinstance(item, str) or not item.strip() for item in value)
    ):
        raise KODFCError(f"COLLECT_CONFIG_INVALID: {key}는 문자열 배열이어야 합니다.")
    return tuple(dict.fromkeys(item.strip() for item in value if isinstance(item, str)))


def _enum_text(
    document: Mapping[object, object],
    key: str,
    *,
    allowed: frozenset[str],
    default: str,
) -> str:
    value = document.get(key)
    if value is None:
        return default
    if not isinstance(value, str) or value not in allowed:
        raise KODFCError(f"COLLECT_CONFIG_INVALID: {key} 값이 허용 범위를 벗어납니다.")
    return value


def _bool_value(
    document: Mapping[object, object],
    key: str,
    *,
    default: bool | None,
    nullable: bool,
) -> bool | None:
    value = document.get(key)
    if value is None:
        if nullable:
            return default
        return cast(bool, default)
    if not isinstance(value, bool):
        raise KODFCError(f"COLLECT_CONFIG_INVALID: {key}는 불리언이어야 합니다.")
    return value


def _open_output_directory(path: Path) -> int:
    required_dir_fd_functions = (os.open, os.link, os.stat, os.unlink)
    if (
        not hasattr(os, "O_DIRECTORY")
        or not hasattr(os, "O_NOFOLLOW")
        or any(function not in os.supports_dir_fd for function in required_dir_fd_functions)
        or os.link not in os.supports_follow_symlinks
        or os.stat not in os.supports_follow_symlinks
    ):
        raise KODFCError("COLLECTION_OUTPUT_INVALID: 안전한 출력 방식을 지원하지 않는 환경입니다.")

    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise KODFCError("COLLECTION_OUTPUT_INVALID: 출력 디렉터리를 열 수 없습니다.") from error
    try:
        if not stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise KODFCError("COLLECTION_OUTPUT_INVALID: 출력 경로는 디렉터리여야 합니다.")
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _directory_entry_exists(directory_descriptor: int, name: str) -> bool:
    try:
        os.stat(
            name,
            dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
    except FileNotFoundError:
        return False
    except OSError as error:
        raise KODFCError("COLLECTION_OUTPUT_INVALID: 출력 경로를 검사할 수 없습니다.") from error
    return True


def _create_temporary_file(directory_descriptor: int) -> tuple[int, str]:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW
    for _ in range(_TEMP_FILE_ATTEMPTS):
        name = f".kodfc-{secrets.token_hex(16)}.tmp"
        try:
            descriptor = os.open(
                name,
                flags,
                0o600,
                dir_fd=directory_descriptor,
            )
        except FileExistsError:
            continue
        except OSError as error:
            raise KODFCError(
                "COLLECTION_OUTPUT_INVALID: 임시 출력 파일을 만들 수 없습니다."
            ) from error
        return descriptor, name
    raise KODFCError("COLLECTION_OUTPUT_INVALID: 고유한 임시 출력 파일을 만들 수 없습니다.")


def _unlink_temporary_if_owned(
    directory_descriptor: int,
    name: str,
    *,
    expected: os.stat_result,
) -> None:
    try:
        current = os.stat(
            name,
            dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
    except FileNotFoundError:
        return
    if (current.st_dev, current.st_ino) != (expected.st_dev, expected.st_ino):
        return
    os.unlink(name, dir_fd=directory_descriptor)
