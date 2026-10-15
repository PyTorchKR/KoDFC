"""제공처별 필드 mapping을 KODFC 카탈로그 항목으로 정규화한다."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, cast
from urllib.parse import parse_qs, urlsplit

from kodfc.catalog import CatalogEntry
from kodfc.collectors.ids import stable_dataset_id, validate_source_id
from kodfc.collectors.models import NormalizationError, RawRecord
from kodfc.collectors.urls import validate_public_url

type AccessType = Literal[
    "open",
    "registration_required",
    "application_required",
    "approval_required",
    "restricted",
    "unknown",
]
type UsagePermission = Literal["allowed", "conditional", "prohibited", "unknown"]
type CatalogStatus = Literal["draft", "indexed", "reviewed", "deprecated"]

_MISSING = object()

# 수집기는 0.1.0 항목을 만든다. 0.2.0 계층·근거 필드는 `kodfc catalog migrate`나
# 색인 생성 시 변환으로만 붙인다(계층을 추정하지 않기 위해).
COLLECTOR_CATALOG_SCHEMA_VERSION = "0.1.0"


@dataclass(frozen=True, slots=True)
class CatalogFieldMapping:
    """원시 레코드의 필드 경로를 KODFC 논리 필드에 연결한다."""

    dataset_url: str
    name_ko: str | None = None
    name_en: str | None = None
    description_ko: str | None = None
    description_en: str | None = None
    source_dataset_id: str | None = None
    provider: str | None = None
    domains: str | None = None
    modalities: str | None = None
    tasks: str | None = None
    languages: str | None = None
    access_type: str | None = None
    sample_available: str | None = None
    public_sample_url: str | None = None
    instructions_url: str | None = None
    access_notes: str | None = None
    license_name: str | None = None
    license_url: str | None = None
    redistribution: str | None = None
    commercial_use: str | None = None
    attribution_required: str | None = None
    license_notes: str | None = None
    published_year: str | None = None
    updated_at: str | None = None
    sample_count: str | None = None
    size_bytes: str | None = None
    file_formats: str | None = None

    def __post_init__(self) -> None:
        if not self.dataset_url.strip():
            raise ValueError("dataset_url mapping은 비어 있을 수 없습니다.")
        if self.name_ko is None and self.name_en is None:
            raise ValueError("name_ko 또는 name_en mapping이 필요합니다.")


@dataclass(frozen=True, slots=True)
class CatalogDefaults:
    """원 제공처가 명시하지 않은 안전한 카탈로그 기본값."""

    domains: tuple[str, ...] = ("other",)
    modalities: tuple[str, ...] = ("other",)
    tasks: tuple[str, ...] = ("other",)
    languages: tuple[str, ...] = ("und",)
    access_type: AccessType = "unknown"
    sample_available: bool | None = None
    redistribution: UsagePermission = "unknown"
    commercial_use: UsagePermission = "unknown"
    attribution_required: bool | None = None
    status: CatalogStatus = "draft"


@dataclass(frozen=True, slots=True)
class MappingNormalizer:
    """동일한 필드 mapping으로 JSON과 CSV 레코드를 정규화한다."""

    source_id: str
    source_name: str
    fields: CatalogFieldMapping
    defaults: CatalogDefaults = CatalogDefaults()
    list_separator: str = "|"
    required_source_dataset_id: bool = False
    allowed_dataset_hosts: tuple[str, ...] = ()
    dataset_url_id_query_key: str | None = None
    source_dataset_id_from_url_query_key: str | None = None
    provenance_source_urls: tuple[str, ...] = ()
    allowed_dataset_paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        validate_source_id(self.source_id)
        if not self.source_name.strip():
            raise ValueError("source_name은 비어 있을 수 없습니다.")
        if not self.list_separator:
            raise ValueError("list_separator는 비어 있을 수 없습니다.")
        if (
            self.required_source_dataset_id
            and self.fields.source_dataset_id is None
            and self.source_dataset_id_from_url_query_key is None
        ):
            raise ValueError("필수 source_dataset_id mapping이 필요합니다.")
        if any(
            not host.strip() or "/" in host or ":" in host for host in self.allowed_dataset_hosts
        ):
            raise ValueError("allowed_dataset_hosts에는 hostname만 사용할 수 있습니다.")
        if any(
            not path.startswith("/") or "?" in path or "#" in path
            for path in self.allowed_dataset_paths
        ):
            raise ValueError(
                "allowed_dataset_paths에는 query가 없는 절대 URL path만 사용할 수 있습니다."
            )
        if self.dataset_url_id_query_key is not None:
            if not self.required_source_dataset_id:
                raise ValueError("URL 식별자 검증에는 필수 source_dataset_id가 필요합니다.")
            if not self.dataset_url_id_query_key.strip():
                raise ValueError("dataset_url_id_query_key는 비어 있을 수 없습니다.")
        if (
            self.source_dataset_id_from_url_query_key is not None
            and not self.source_dataset_id_from_url_query_key.strip()
        ):
            raise ValueError("source_dataset_id_from_url_query_key는 비어 있을 수 없습니다.")
        for source_url in self.provenance_source_urls:
            validate_public_url(source_url, field="provenance_source_urls")

    def normalize(self, record: RawRecord, *, collected_at: date) -> CatalogEntry:
        """원시 레코드 하나를 v0.1 카탈로그 항목으로 변환한다."""

        dataset_url = validate_public_url(
            _required_text(record, self.fields.dataset_url, field="dataset_url"),
            field="dataset_url",
        )
        if self.allowed_dataset_hosts:
            hostname = urlsplit(dataset_url).hostname
            allowed_hosts = {host.casefold().rstrip(".") for host in self.allowed_dataset_hosts}
            if hostname is None or hostname.casefold().rstrip(".") not in allowed_hosts:
                raise NormalizationError(
                    "dataset_url이 허용된 제공처 hostname과 일치하지 않습니다."
                )
        if self.allowed_dataset_paths:
            dataset_path = urlsplit(dataset_url).path
            if dataset_path not in self.allowed_dataset_paths:
                raise NormalizationError("dataset_url이 허용된 제공처 path와 일치하지 않습니다.")
        source_dataset_id = _optional_identifier(record, self.fields.source_dataset_id)
        if self.source_dataset_id_from_url_query_key is not None:
            query_source_dataset_id = _required_query_identifier(
                dataset_url,
                key=self.source_dataset_id_from_url_query_key,
            )
            if source_dataset_id is not None and source_dataset_id != query_source_dataset_id:
                raise NormalizationError(
                    "dataset_url의 제공처 식별자가 source_dataset_id와 일치하지 않습니다."
                )
            source_dataset_id = query_source_dataset_id
        if self.required_source_dataset_id and source_dataset_id is None:
            raise NormalizationError("source_dataset_id 필드에 식별자가 필요합니다.")
        if self.dataset_url_id_query_key is not None and source_dataset_id is not None:
            query_values = parse_qs(
                urlsplit(dataset_url).query,
                keep_blank_values=True,
            ).get(self.dataset_url_id_query_key)
            if query_values != [source_dataset_id]:
                raise NormalizationError(
                    "dataset_url의 제공처 식별자가 source_dataset_id와 일치하지 않습니다."
                )
        name = _localized_text(
            record,
            ko_path=self.fields.name_ko,
            en_path=self.fields.name_en,
            required=True,
            field="name",
        )
        description = _localized_text(
            record,
            ko_path=self.fields.description_ko,
            en_path=self.fields.description_en,
            required=False,
            field="description",
        )

        entry: CatalogEntry = {
            "schema_version": COLLECTOR_CATALOG_SCHEMA_VERSION,
            "dataset_id": stable_dataset_id(
                self.source_id,
                source_dataset_id=source_dataset_id,
                dataset_url=dataset_url,
            ),
            "name": name,
            "source": {
                "id": self.source_id,
                "name": self.source_name.strip(),
                "dataset_url": dataset_url,
                "provider": _optional_text(record, self.fields.provider),
                "source_dataset_id": source_dataset_id,
            },
            "domains": _string_list(
                record,
                self.fields.domains,
                default=self.defaults.domains,
                separator=self.list_separator,
                field="domains",
            ),
            "modalities": _string_list(
                record,
                self.fields.modalities,
                default=self.defaults.modalities,
                separator=self.list_separator,
                field="modalities",
            ),
            "tasks": _string_list(
                record,
                self.fields.tasks,
                default=self.defaults.tasks,
                separator=self.list_separator,
                field="tasks",
            ),
            "languages": _string_list(
                record,
                self.fields.languages,
                default=self.defaults.languages,
                separator=self.list_separator,
                field="languages",
            ),
            "access": {
                "type": _optional_text(record, self.fields.access_type)
                or self.defaults.access_type,
                "sample_available": _optional_nullable_bool(
                    record,
                    self.fields.sample_available,
                    default=self.defaults.sample_available,
                    field="sample_available",
                ),
            },
            "license": {
                "name": _optional_text(record, self.fields.license_name),
                "redistribution": _optional_text(record, self.fields.redistribution)
                or self.defaults.redistribution,
                "commercial_use": _optional_text(record, self.fields.commercial_use)
                or self.defaults.commercial_use,
                "attribution_required": _optional_nullable_bool(
                    record,
                    self.fields.attribution_required,
                    default=self.defaults.attribution_required,
                    field="attribution_required",
                ),
            },
            "status": self.defaults.status,
            "provenance": {
                "collected_at": collected_at.isoformat(),
                "source_urls": list(dict.fromkeys((dataset_url, *self.provenance_source_urls))),
            },
        }
        if description:
            entry["description"] = description

        _add_optional_url(
            cast(dict[str, object], entry["access"]),
            "public_sample_url",
            record,
            self.fields.public_sample_url,
            field="public_sample_url",
        )
        _add_optional_url(
            cast(dict[str, object], entry["access"]),
            "instructions_url",
            record,
            self.fields.instructions_url,
            field="instructions_url",
        )
        _add_optional_text(
            cast(dict[str, object], entry["access"]),
            "notes",
            record,
            self.fields.access_notes,
        )
        _add_optional_url(
            cast(dict[str, object], entry["license"]),
            "url",
            record,
            self.fields.license_url,
            field="license_url",
        )
        _add_optional_text(
            cast(dict[str, object], entry["license"]),
            "notes",
            record,
            self.fields.license_notes,
        )
        access = cast(dict[str, object], entry["access"])
        if "public_sample_url" in access and access["sample_available"] is not True:
            raise NormalizationError(
                "public_sample_url이 있으면 sample_available은 true여야 합니다."
            )

        metadata = self._metadata(record)
        if metadata:
            entry["metadata"] = metadata
        return entry

    def _metadata(self, record: RawRecord) -> dict[str, object]:
        metadata: dict[str, object] = {}
        _add_optional_int(
            metadata,
            "published_year",
            record,
            self.fields.published_year,
        )
        _add_optional_text(metadata, "updated_at", record, self.fields.updated_at)
        _add_optional_int(metadata, "sample_count", record, self.fields.sample_count)
        _add_optional_int(metadata, "size_bytes", record, self.fields.size_bytes)
        if self.fields.file_formats is not None:
            formats = _string_list(
                record,
                self.fields.file_formats,
                default=(),
                separator=self.list_separator,
                field="file_formats",
            )
            if formats:
                metadata["file_formats"] = formats
        return metadata


def _required_query_identifier(dataset_url: str, *, key: str) -> str:
    try:
        values = parse_qs(
            urlsplit(dataset_url).query,
            keep_blank_values=True,
            max_num_fields=1_000,
        ).get(key)
    except ValueError:
        raise NormalizationError(
            "dataset_url의 제공처 식별자 query를 해석할 수 없습니다."
        ) from None
    if values is None or len(values) != 1 or not values[0].strip():
        raise NormalizationError("dataset_url에는 제공처 식별자 query 값이 정확히 하나 필요합니다.")
    return values[0].strip()


def _lookup(record: RawRecord, path: str | None) -> object:
    if path is None:
        return _MISSING
    if path in record:
        return record[path]
    current: object = record
    for part in path.split("."):
        if not part or not isinstance(current, Mapping) or part not in current:
            return _MISSING
        current = current[part]
    return current


def _required_text(record: RawRecord, path: str, *, field: str) -> str:
    value = _lookup(record, path)
    if not isinstance(value, str) or not value.strip():
        raise NormalizationError(f"{field} 필드에 비어 있지 않은 문자열이 필요합니다.")
    return value.strip()


def _optional_text(record: RawRecord, path: str | None) -> str | None:
    value = _lookup(record, path)
    if value is _MISSING or value is None:
        return None
    if not isinstance(value, str):
        raise NormalizationError("문자열 메타데이터 필드의 형식이 올바르지 않습니다.")
    return value.strip() or None


def _optional_identifier(record: RawRecord, path: str | None) -> str | None:
    value = _lookup(record, path)
    if value is _MISSING or value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise NormalizationError("source_dataset_id는 문자열 또는 정수여야 합니다.")
    normalized = str(value).strip()
    return normalized or None


def _localized_text(
    record: RawRecord,
    *,
    ko_path: str | None,
    en_path: str | None,
    required: bool,
    field: str,
) -> dict[str, str]:
    localized: dict[str, str] = {}
    ko = _optional_text(record, ko_path)
    en = _optional_text(record, en_path)
    if ko is not None:
        localized["ko"] = ko
    if en is not None:
        localized["en"] = en
    if required and not localized:
        raise NormalizationError(f"{field} 필드에 한국어 또는 영어 문자열이 필요합니다.")
    return localized


def _string_list(
    record: RawRecord,
    path: str | None,
    *,
    default: Sequence[str],
    separator: str,
    field: str,
) -> list[str]:
    value = _lookup(record, path)
    if value is _MISSING or value is None or value == "":
        values = list(default)
    elif isinstance(value, str):
        values = [item.strip() for item in value.split(separator) if item.strip()]
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if any(not isinstance(item, str) for item in value):
            raise NormalizationError(f"{field} 배열은 문자열만 포함해야 합니다.")
        values = [item.strip() for item in value if item.strip()]
    else:
        raise NormalizationError(f"{field} 필드는 문자열 또는 문자열 배열이어야 합니다.")
    return list(dict.fromkeys(values))


def _optional_nullable_bool(
    record: RawRecord,
    path: str | None,
    *,
    default: bool | None,
    field: str,
) -> bool | None:
    value = _lookup(record, path)
    if value is _MISSING or value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"true", "yes", "y", "1"}:
            return True
        if normalized in {"false", "no", "n", "0"}:
            return False
    raise NormalizationError(f"{field} 필드를 불리언 값으로 해석할 수 없습니다.")


def _optional_int(record: RawRecord, path: str | None, *, field: str) -> int | None:
    value = _lookup(record, path)
    if value is _MISSING or value is None or value == "":
        return None
    if isinstance(value, bool):
        raise NormalizationError(f"{field} 필드는 정수여야 합니다.")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as error:
            raise NormalizationError(f"{field} 필드는 정수여야 합니다.") from error
    raise NormalizationError(f"{field} 필드는 정수여야 합니다.")


def _add_optional_text(
    target: dict[str, object],
    key: str,
    record: RawRecord,
    path: str | None,
) -> None:
    value = _optional_text(record, path)
    if value is not None:
        target[key] = value


def _add_optional_url(
    target: dict[str, object],
    key: str,
    record: RawRecord,
    path: str | None,
    *,
    field: str,
) -> None:
    value = _optional_text(record, path)
    if value is not None:
        target[key] = validate_public_url(value, field=field)


def _add_optional_int(
    target: dict[str, object],
    key: str,
    record: RawRecord,
    path: str | None,
) -> None:
    value = _optional_int(record, path, field=key)
    if value is not None:
        target[key] = value
