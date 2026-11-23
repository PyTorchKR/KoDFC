"""제공처 커넥터 등록부.

새 제공처를 더하려면 :class:`kodfc.providers.base.Provider` 계약을 구현한 모듈을 추가하고
``_FACTORIES``에 등록한다. 절차는 ``docs/providers.md``에 있다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from kodfc.errors import KODFCError
from kodfc.providers.aihub import AihubProvider
from kodfc.providers.base import (
    Provider,
    ProviderDataset,
    ProviderFile,
    SavedFile,
    SearchResult,
)
from kodfc.providers.data_go_kr import DataGoKrProvider
from kodfc.providers.huggingface import HuggingFaceProvider
from kodfc.providers.kosis import KosisProvider
from kodfc.secrets import SecretStore

_FACTORIES: Final[dict[str, Callable[[SecretStore], Provider]]] = {
    "data-go-kr": DataGoKrProvider,
    "aihub": AihubProvider,
    "kosis": KosisProvider,
    "huggingface": HuggingFaceProvider,
}
PROVIDER_IDS: Final[tuple[str, ...]] = tuple(_FACTORIES)

__all__ = [
    "PROVIDER_IDS",
    "Provider",
    "ProviderDataset",
    "ProviderFile",
    "SavedFile",
    "SearchResult",
    "create_providers",
    "split_ref",
]


def create_providers(secrets: SecretStore) -> dict[str, Provider]:
    return {provider_id: factory(secrets) for provider_id, factory in _FACTORIES.items()}


def split_ref(ref: str) -> tuple[str, str]:
    """``제공처:ID`` 참조를 나눈다(예: ``kosis:101:DT_1B040A3``)."""

    provider, separator, dataset_id = ref.partition(":")
    if not separator or provider not in _FACTORIES or not dataset_id:
        known = ", ".join(PROVIDER_IDS)
        raise KODFCError(
            f"INVALID_DATASET_REF: 참조는 '제공처:ID' 형식이며 제공처는 {known} 중 하나입니다."
        )
    return provider, dataset_id
