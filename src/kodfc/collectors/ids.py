"""제공처 식별자에서 안정적인 KODFC dataset_id를 생성한다."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Final

from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import canonical_public_url, public_url_slug_identity

SOURCE_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
DATASET_ID_MAX_LENGTH = 128
_DIGEST_LENGTH = 12


def validate_source_id(source_id: str) -> None:
    """카탈로그 source.id 형식을 검사한다."""

    if not SOURCE_ID_PATTERN.fullmatch(source_id):
        raise ValueError("source_id는 소문자 영문·숫자로 시작하는 2~64자 식별자여야 합니다.")


def stable_dataset_id(
    source_id: str,
    *,
    source_dataset_id: str | None = None,
    dataset_url: str | None = None,
) -> str:
    """제공처의 영속 ID 또는 정규화한 URL로 안정적인 dataset_id를 만든다.

    스키마에 그대로 쓸 수 있는 제공처 ID는 ``<source>-<provider-id>``로 보존한다.
    한글·대문자·특수문자나 URL fallback은 표시용 slug와 원래 식별자의 해시를
    결합해 정규화 충돌 가능성을 낮춘다.
    """

    validate_source_id(source_id)
    provider_id = _non_empty(source_dataset_id)
    normalized_url = (
        canonical_public_url(dataset_url, field="dataset_url") if dataset_url is not None else None
    )
    if provider_id is not None:
        direct_id = f"{source_id}-{provider_id}"
        if len(direct_id) <= DATASET_ID_MAX_LENGTH and re.fullmatch(
            r"^[a-z0-9][a-z0-9._-]*$", provider_id
        ):
            return direct_id
        identity_kind = "provider-id"
        identity = provider_id
        slug_identity = identity
    elif normalized_url is not None:
        identity_kind = "dataset-url"
        identity = normalized_url
        slug_identity = public_url_slug_identity(normalized_url)
    else:
        raise NormalizationError(
            "안정적인 dataset_id 생성을 위해 source_dataset_id 또는 dataset_url이 필요합니다."
        )

    digest_input = f"{source_id}\x1f{identity_kind}\x1f{identity}".encode()
    digest = hashlib.blake2s(digest_input, digest_size=_DIGEST_LENGTH // 2).hexdigest()
    slug = _slug(slug_identity)
    slug_limit = DATASET_ID_MAX_LENGTH - len(source_id) - len(digest) - 2
    slug = slug[:slug_limit].rstrip("._-") or "dataset"
    return f"{source_id}-{slug}-{digest}"


def _non_empty(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode().casefold()
    slug = re.sub(r"[^a-z0-9._-]+", "-", ascii_text)
    slug = re.sub(r"[-_.]{2,}", "-", slug)
    return slug.strip("._-") or "dataset"
