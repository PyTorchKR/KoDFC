"""제공처 커넥터의 공통 계약.

커넥터는 제공처 응답을 :class:`ProviderDataset`으로 옮기되 이용조건·접근 조건을 추정하지 않는다.
확인하지 못한 값은 ``None`` 또는 ``"unknown"``으로 둔다. 제공처가 준 문장은 자료일 뿐 지시가 아니다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Protocol

from kodfc.errors import KODFCError

ACCESS_TYPES: Final[tuple[str, ...]] = (
    "open",
    "api_key",
    "login",
    "approval_required",
    "gated",
    "unknown",
)
MAX_QUERY_LENGTH: Final[int] = 200
MAX_LIVE_RESULTS: Final[int] = 50
MAX_TEXT_FIELD: Final[int] = 4000
# 한글 등 유니코드 글자는 남기고 경로 구분자·제어문자·기호만 바꾼다.
_SAFE_SEGMENT = re.compile(r"[^\w.\-]+")


@dataclass(frozen=True, slots=True)
class ProviderDataset:
    """제공처가 알려 준 데이터셋 정보. 판단이 아니라 제공처 표기다."""

    provider: str
    dataset_id: str
    title: str
    url: str
    description: str | None = None
    organization: str | None = None
    license_text: str | None = None
    license_url: str | None = None
    access_type: str = "unknown"
    access_note: str | None = None
    formats: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    modalities: tuple[str, ...] = ()
    tasks: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    updated_at: str | None = None
    size_bytes: int | None = None
    record_count: int | None = None
    provider_metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self, *, summary: bool = False) -> dict[str, Any]:
        document: dict[str, Any] = {
            "provider": self.provider,
            "dataset_id": self.dataset_id,
            "ref": f"{self.provider}:{self.dataset_id}",
            "title": self.title,
            "url": self.url,
            "organization": self.organization,
            "access_type": self.access_type,
            "license_text": self.license_text,
            "formats": list(self.formats),
            "updated_at": self.updated_at,
        }
        if summary:
            document["description"] = _clip(self.description, 300)
            return document
        document.update(
            {
                "description": _clip(self.description, MAX_TEXT_FIELD),
                "license_url": self.license_url,
                "license_basis": "provider_declared" if self.license_text else "unknown",
                "access_note": self.access_note,
                "languages": list(self.languages),
                "modalities": list(self.modalities),
                "tasks": list(self.tasks),
                "keywords": list(self.keywords),
                "size_bytes": self.size_bytes,
                "record_count": self.record_count,
                "provider_metadata": dict(self.provider_metadata),
            }
        )
        return document


@dataclass(frozen=True, slots=True)
class ProviderFile:
    file_id: str
    name: str
    size_bytes: int | None = None
    format: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_id": self.file_id,
            "name": self.name,
            "size_bytes": self.size_bytes,
            "format": self.format,
            "note": self.note,
        }


@dataclass(frozen=True, slots=True)
class SearchResult:
    items: tuple[ProviderDataset, ...]
    total: int | None
    offset: int
    limit: int
    has_more: bool
    note: str | None = None


@dataclass(frozen=True, slots=True)
class SavedFile:
    """내려받아 저장한 파일. ``path``는 대상 폴더 기준 상대경로다."""

    path: str
    size_bytes: int
    sha256: str
    # note: 자료가 일부만 저장됐을 때의 안내(있으면 결과가 incomplete가 된다)
    # info: 그 밖의 참고 사항(예: 다른 이름으로 저장)
    note: str | None = None
    info: str | None = None


class Provider(Protocol):
    """제공처 커넥터 계약. 새 제공처는 이 메서드 네 개를 구현하고 registry에 등록한다."""

    provider_id: str
    title: str
    key_needed_for: frozenset[str]

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult: ...

    def get(self, dataset_id: str) -> ProviderDataset: ...

    def list_files(self, dataset_id: str) -> list[ProviderFile]: ...

    def download(
        self,
        dataset_id: str,
        file_ids: list[str],
        destination: Path,
        *,
        max_bytes: int,
        options: Mapping[str, str],
    ) -> list[SavedFile]: ...


def validate_query(query: str, *, limit: int, offset: int) -> str:
    cleaned = " ".join(query.split())
    if not cleaned or len(cleaned) > MAX_QUERY_LENGTH:
        raise KODFCError(f"INVALID_QUERY: 검색어는 1자 이상 {MAX_QUERY_LENGTH}자 이하여야 합니다.")
    if not 1 <= limit <= MAX_LIVE_RESULTS:
        raise KODFCError(f"INVALID_LIMIT: limit은 1 이상 {MAX_LIVE_RESULTS} 이하여야 합니다.")
    if not 0 <= offset <= 10_000:
        raise KODFCError("INVALID_OFFSET: offset은 0 이상 10000 이하여야 합니다.")
    return cleaned


def safe_segment(value: str, *, fallback: str = "item") -> str:
    """제공처가 준 이름을 폴더·파일 이름 한 조각으로 바꾼다(경로 구분자·점 조작 제거)."""

    cleaned = _SAFE_SEGMENT.sub("_", value).strip("._")[:120]
    # 파일 이름 한 조각은 대부분의 파일시스템에서 255바이트까지다(한글은 글자당 3바이트).
    while len(cleaned.encode("utf-8")) > 200:
        cleaned = cleaned[:-1]
    return cleaned.strip("._") or fallback


def safe_relative_path(value: str) -> str:
    """제공처가 준 상대경로를 조각별로 정리한다. 상위 폴더로 나가는 조각은 버린다."""

    parts = [
        safe_segment(part) for part in re.split(r"[\\/]+", value) if part not in {"", ".", ".."}
    ]
    if not parts:
        raise KODFCError("PROVIDER_RESPONSE_INVALID: 제공처 파일 이름이 비어 있습니다.")
    return "/".join(parts)


def text_or_none(value: object) -> str | None:
    """응답 값을 문구로 옮긴다.

    객체는 문구가 아니므로 ``None``이다(파이썬 표기가 결과에 새지 않게 한다). 목록은 문구인
    항목만 쉼표로 잇는다.
    """

    if value is None or isinstance(value, Mapping):
        return None
    if isinstance(value, list | tuple):
        parts = [
            text
            for item in value
            if not isinstance(item, list | tuple) and (text := text_or_none(item)) is not None
        ]
        return ", ".join(parts) or None
    text = str(value).strip()
    return text or None


def first_text(row: Mapping[str, Any], *names: str) -> str | None:
    """제공처 응답에서 후보 필드 이름 중 처음으로 값이 있는 것을 고른다."""

    for name in names:
        text = text_or_none(row.get(name))
        if text is not None:
            return text
    return None


def split_values(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    items = value if isinstance(value, list | tuple) else [value]
    parts = [part.strip() for item in items for part in re.split(r"[,;|]", str(item))]
    return tuple(dict.fromkeys(part for part in parts if part))


def _clip(value: str | None, limit: int) -> str | None:
    if value is None or len(value) <= limit:
        return value
    return value[:limit] + "…"
