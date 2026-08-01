"""KODFC 메타데이터 수집·정규화 공개 API."""

from kodfc.collectors.adapters import CsvSourceAdapter, JsonSourceAdapter
from kodfc.collectors.aihub import (
    AIHUB_DATASET_HOSTS,
    AIHUB_SOURCE_ID,
    AIHUB_SOURCE_NAME,
    AIHubOfflineAdapter,
    AIHubSnapshotFormat,
    create_aihub_normalizer,
)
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
from kodfc.collectors.nia_aihub_catalog import (
    NIA_AIHUB_CATALOG_HEADERS,
    NIA_AIHUB_CATALOG_LICENSE_URL,
    NIA_AIHUB_CATALOG_SOURCE_URL,
    NIA_AIHUB_DATASET_PATHS,
    NIAAIHubCatalogCsvAdapter,
    create_nia_aihub_catalog_normalizer,
)
from kodfc.collectors.normalize import (
    CatalogDefaults,
    CatalogFieldMapping,
    MappingNormalizer,
)
from kodfc.collectors.pipeline import collect_catalog_entries, duplicate_dataset_ids

__all__ = [
    "AIHUB_DATASET_HOSTS",
    "AIHUB_SOURCE_ID",
    "AIHUB_SOURCE_NAME",
    "NIA_AIHUB_CATALOG_HEADERS",
    "NIA_AIHUB_CATALOG_LICENSE_URL",
    "NIA_AIHUB_CATALOG_SOURCE_URL",
    "NIA_AIHUB_DATASET_PATHS",
    "AIHubOfflineAdapter",
    "AIHubSnapshotFormat",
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
    "NIAAIHubCatalogCsvAdapter",
    "NormalizationError",
    "RawRecord",
    "SourceAdapter",
    "collect_catalog_entries",
    "create_aihub_normalizer",
    "create_nia_aihub_catalog_normalizer",
    "duplicate_dataset_ids",
    "stable_dataset_id",
]
