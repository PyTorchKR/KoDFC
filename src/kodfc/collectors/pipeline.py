"""어댑터 레코드를 정규화하고 스키마·중복 검사를 수행한다."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from jsonschema import Draft202012Validator, FormatChecker

from kodfc.catalog import CatalogEntry
from kodfc.collectors.models import (
    AdapterError,
    CollectionError,
    CollectionErrorCode,
    CollectionResult,
    NormalizationError,
    SourceAdapter,
)
from kodfc.collectors.normalize import COLLECTOR_CATALOG_SCHEMA_VERSION, MappingNormalizer
from kodfc.schema_store import load_schema


def collect_catalog_entries(
    adapter: SourceAdapter,
    normalizer: MappingNormalizer,
    *,
    collected_at: date,
    existing_dataset_ids: Iterable[str] = (),
) -> CollectionResult:
    """원시 레코드를 v0.1 카탈로그 항목으로 수집한다.

    잘못된 레코드는 전체 작업을 중단하지 않고 오류로 격리한다. 이미 존재하는
    dataset_id와 같은 ID도 반영하지 않아 JSONL 병합 전에 중복을 차단한다.
    """

    if adapter.source_id != normalizer.source_id:
        return CollectionResult(
            entries=(),
            errors=(
                CollectionError(
                    code=CollectionErrorCode.SOURCE_MISMATCH,
                    message="어댑터와 정규화기의 source_id가 일치하지 않습니다.",
                    source_id=adapter.source_id,
                ),
            ),
            processed_count=0,
        )

    accepted: list[CatalogEntry] = []
    errors: list[CollectionError] = []
    seen_ids = set(existing_dataset_ids)
    processed_count = 0
    validator = Draft202012Validator(
        load_schema("catalog", COLLECTOR_CATALOG_SCHEMA_VERSION), format_checker=FormatChecker()
    )

    try:
        iterator = iter(adapter.records())
    except (AdapterError, OSError, UnicodeError, ValueError) as error:
        return _adapter_failure(adapter.source_id, error)
    except Exception:
        return _unexpected_adapter_failure(adapter.source_id)

    while True:
        try:
            record = next(iterator)
        except StopIteration:
            break
        except (AdapterError, OSError, UnicodeError, ValueError) as error:
            errors.append(_adapter_error(adapter.source_id, error))
            break
        except Exception:
            errors.append(_unexpected_adapter_error(adapter.source_id))
            break

        processed_count += 1
        try:
            entry = normalizer.normalize(record, collected_at=collected_at)
        except NormalizationError as error:
            errors.append(
                CollectionError(
                    code=CollectionErrorCode.NORMALIZATION_ERROR,
                    message=str(error),
                    source_id=adapter.source_id,
                    record_index=processed_count,
                )
            )
            continue
        except Exception:
            errors.append(
                CollectionError(
                    code=CollectionErrorCode.NORMALIZATION_ERROR,
                    message="메타데이터 정규화 중 예상하지 못한 오류가 발생했습니다.",
                    source_id=adapter.source_id,
                    record_index=processed_count,
                )
            )
            continue

        schema_errors = sorted(
            validator.iter_errors(entry),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
        if schema_errors:
            locations = {
                ".".join(str(part) for part in error.absolute_path) or "$"
                for error in schema_errors
            }
            errors.append(
                CollectionError(
                    code=CollectionErrorCode.SCHEMA_ERROR,
                    message=(
                        "카탈로그 스키마 검증에 실패했습니다: " + ", ".join(sorted(locations)[:5])
                    ),
                    source_id=adapter.source_id,
                    record_index=processed_count,
                    dataset_id=_entry_dataset_id(entry),
                )
            )
            continue

        dataset_id = _entry_dataset_id(entry)
        if dataset_id is None:
            errors.append(
                CollectionError(
                    code=CollectionErrorCode.SCHEMA_ERROR,
                    message="카탈로그 스키마 검증 후 dataset_id를 확인할 수 없습니다.",
                    source_id=adapter.source_id,
                    record_index=processed_count,
                )
            )
            continue
        if dataset_id in seen_ids:
            errors.append(
                CollectionError(
                    code=CollectionErrorCode.DUPLICATE_DATASET_ID,
                    message="같은 dataset_id가 이미 수집되었거나 카탈로그에 존재합니다.",
                    source_id=adapter.source_id,
                    record_index=processed_count,
                    dataset_id=dataset_id,
                )
            )
            continue

        seen_ids.add(dataset_id)
        accepted.append(entry)

    return CollectionResult(
        entries=tuple(accepted),
        errors=tuple(errors),
        processed_count=processed_count,
    )


def duplicate_dataset_ids(entries: Iterable[CatalogEntry]) -> tuple[str, ...]:
    """카탈로그 항목 집합에서 중복된 dataset_id를 정렬해 반환한다."""

    seen: set[str] = set()
    duplicates: set[str] = set()
    for entry in entries:
        dataset_id = _entry_dataset_id(entry)
        if dataset_id is None:
            continue
        if dataset_id in seen:
            duplicates.add(dataset_id)
        seen.add(dataset_id)
    return tuple(sorted(duplicates))


def _entry_dataset_id(entry: CatalogEntry) -> str | None:
    value = entry.get("dataset_id")
    return value if isinstance(value, str) else None


def _adapter_failure(source_id: str, error: Exception) -> CollectionResult:
    return CollectionResult(
        entries=(),
        errors=(_adapter_error(source_id, error),),
        processed_count=0,
    )


def _adapter_error(source_id: str, error: Exception) -> CollectionError:
    message = (
        str(error) if isinstance(error, AdapterError) else "메타데이터 입력을 읽을 수 없습니다."
    )
    return CollectionError(
        code=CollectionErrorCode.ADAPTER_ERROR,
        message=message,
        source_id=source_id,
    )


def _unexpected_adapter_failure(source_id: str) -> CollectionResult:
    return CollectionResult(
        entries=(),
        errors=(_unexpected_adapter_error(source_id),),
        processed_count=0,
    )


def _unexpected_adapter_error(source_id: str) -> CollectionError:
    return CollectionError(
        code=CollectionErrorCode.ADAPTER_ERROR,
        message="메타데이터 입력 처리 중 예상하지 못한 오류가 발생했습니다.",
        source_id=source_id,
    )
