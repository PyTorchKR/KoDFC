"""KODFC 메타데이터 수집·정규화 공개 API."""

from kodfc.collectors.adapters import CsvSourceAdapter, JsonSourceAdapter
from kodfc.collectors.ids import stable_dataset_id
from kodfc.collectors.models import (
    AdapterError,
    CollectionError,
    CollectionErrorCode,
    CollectionResult,
    CollectorError,
    NormalizationError,
    RawRecord,
    SourceAdapter,
)
from kodfc.collectors.normalize import (
    CatalogDefaults,
    CatalogFieldMapping,
    MappingNormalizer,
)
from kodfc.collectors.pipeline import collect_catalog_entries, duplicate_dataset_ids

__all__ = [
    "AdapterError",
    "CatalogDefaults",
    "CatalogFieldMapping",
    "CollectionError",
    "CollectionErrorCode",
    "CollectionResult",
    "CollectorError",
    "CsvSourceAdapter",
    "JsonSourceAdapter",
    "MappingNormalizer",
    "NormalizationError",
    "RawRecord",
    "SourceAdapter",
    "collect_catalog_entries",
    "duplicate_dataset_ids",
    "stable_dataset_id",
]
