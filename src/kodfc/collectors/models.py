"""메타데이터 수집 프레임워크의 공개 타입."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from kodfc.catalog import CatalogEntry

type RawRecord = Mapping[str, object]


@runtime_checkable
class SourceAdapter(Protocol):
    """외부에서 확보한 원시 메타데이터를 코어에 전달하는 입력 경계.

    어댑터 구현은 네트워크나 사이트별 수집 로직을 코어와 분리해야 한다.
    기본 제공 어댑터는 이미 확보한 JSON 또는 CSV 문자열만 읽는다.
    """

    @property
    def source_id(self) -> str:
        """catalog/sources.yaml과 대응하는 제공처 ID."""

    def records(self) -> Iterable[RawRecord]:
        """정규화할 원시 레코드를 반환한다."""


class CollectionErrorCode(StrEnum):
    """수집 과정에서 보고할 수 있는 안정적인 오류 코드."""

    ADAPTER_ERROR = "adapter_error"
    SOURCE_MISMATCH = "source_mismatch"
    NORMALIZATION_ERROR = "normalization_error"
    SCHEMA_ERROR = "schema_error"
    DUPLICATE_DATASET_ID = "duplicate_dataset_id"


@dataclass(frozen=True, slots=True)
class CollectionError:
    """원본 데이터 내용을 노출하지 않는 레코드 단위 오류."""

    code: CollectionErrorCode
    message: str
    source_id: str
    record_index: int | None = None
    dataset_id: str | None = None


@dataclass(frozen=True, slots=True)
class CollectionResult:
    """수집된 카탈로그 항목과 격리된 오류를 함께 반환한다."""

    entries: tuple[CatalogEntry, ...]
    errors: tuple[CollectionError, ...]
    processed_count: int

    @property
    def accepted_count(self) -> int:
        """스키마와 중복 검사를 통과한 항목 수."""

        return len(self.entries)

    @property
    def rejected_count(self) -> int:
        """읽은 레코드 중 반영되지 않은 항목 수."""

        return self.processed_count - self.accepted_count

    @property
    def is_success(self) -> bool:
        """오류가 하나도 없으면 ``True``이다."""

        return not self.errors


class CollectorError(ValueError):
    """수집 프레임워크에서 예상 가능한 입력 오류의 기반 예외."""


class AdapterError(CollectorError):
    """원시 JSON·CSV 레코드를 읽을 수 없을 때 발생한다."""


class NormalizationError(CollectorError):
    """원시 레코드를 카탈로그 항목으로 정규화할 수 없을 때 발생한다."""
