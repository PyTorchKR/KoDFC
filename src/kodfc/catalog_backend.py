"""카탈로그 조회 백엔드의 공통 계약.

저장소 snapshot(:class:`kodfc.repository.DatasetCatalogService`)과 수집 색인
(:class:`kodfc.inventory_index.IndexedCatalogService`)이 같은 조회 계약과 인자 검증을 쓰도록 한다.
MCP 서버와 로컬 workflow는 이 Protocol에만 의존한다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from kodfc.errors import KODFCError

if TYPE_CHECKING:
    from kodfc.inventory_index import InventoryIndexConfig
    from kodfc.repository import RepositoryConfig

DEFAULT_RESULT_LIMIT = 20
MAX_QUERY_LENGTH = 200
CATALOG_STATUSES: tuple[str, ...] = ("draft", "indexed", "reviewed", "deprecated")
CATALOG_TIERS: tuple[str, ...] = ("inventory", "curated")


class CatalogBackend(Protocol):
    """읽기 전용 카탈로그 조회 계약."""

    @property
    def max_results(self) -> int: ...

    def search_datasets(
        self,
        *,
        query: str | None = None,
        source: str | None = None,
        modality: str | None = None,
        task: str | None = None,
        language: str | None = None,
        access_type: str | None = None,
        domain: str | None = None,
        status: str | None = None,
        has_card: bool | None = None,
        tier: str | None = None,
        offset: int = 0,
        limit: int | None = None,
    ) -> dict[str, Any]: ...

    def get_dataset(self, dataset_id: str) -> dict[str, Any]: ...

    def get_fitness_card(self, dataset_id: str) -> dict[str, Any]: ...

    def get_catalog_status(self) -> dict[str, Any]: ...

    def get_schema(self, name: str, version: str | None = None) -> dict[str, Any]: ...

    def get_taxonomy(self) -> dict[str, Any]: ...


def effective_result_limit(limit: int | None, max_results: int) -> int:
    """생략한 limit을 서버 상한 안의 기본값으로 바꾼다.

    명시한 값은 그대로 돌려줘 호출자가 ``INVALID_LIMIT``으로 검증하게 한다.
    """

    return min(DEFAULT_RESULT_LIMIT, max_results) if limit is None else limit


def validate_search_window(
    *, query: str | None, offset: int, limit: int | None, max_results: int
) -> int:
    """두 백엔드가 공유하는 검색 인자 검증. 검증된 limit을 돌려준다."""

    resolved = effective_result_limit(limit, max_results)
    if query is not None and len(query) > MAX_QUERY_LENGTH:
        raise KODFCError(f"INVALID_QUERY: query는 {MAX_QUERY_LENGTH}자를 초과할 수 없습니다.")
    if offset < 0:
        raise KODFCError("INVALID_OFFSET: offset은 0 이상이어야 합니다.")
    if not 1 <= resolved <= max_results:
        raise KODFCError(f"INVALID_LIMIT: limit은 1 이상 {max_results} 이하여야 합니다.")
    return resolved


def open_catalog_backend(config: RepositoryConfig | InventoryIndexConfig) -> CatalogBackend:
    """설정 종류에 맞는 읽기 전용 백엔드를 연다."""

    from kodfc.inventory_index import IndexedCatalogService, InventoryIndexConfig

    if isinstance(config, InventoryIndexConfig):
        return IndexedCatalogService(config)
    from kodfc.repository import DatasetCatalogService

    return DatasetCatalogService(config)
