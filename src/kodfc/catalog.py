"""카탈로그 JSONL 읽기와 검색."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, cast

from kodfc.errors import KODFCError
from kodfc.json_safety import iter_jsonl_lines

type CatalogEntry = dict[str, Any]


def load_catalog(path: Path) -> list[CatalogEntry]:
    """JSONL 카탈로그를 읽는다.

    빈 줄은 무시하며, 잘못된 JSON이나 객체가 아닌 행은 명확한 오류로 보고한다.
    """

    entries: list[CatalogEntry] = []
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as error:
        raise KODFCError(f"카탈로그를 읽을 수 없습니다: {path}: {error}") from error
    except UnicodeDecodeError as error:
        raise KODFCError(
            f"카탈로그를 읽을 수 없습니다: {path}: UTF-8 텍스트가 아닙니다."
        ) from error

    for line_number, line in iter_jsonl_lines(content):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as error:
            raise KODFCError(
                f"{path}:{line_number}: JSON을 해석할 수 없습니다: {error.msg}"
            ) from error
        if not isinstance(entry, dict):
            raise KODFCError(f"{path}:{line_number}: 각 행은 JSON 객체여야 합니다.")
        entries.append(cast(CatalogEntry, entry))
    return entries


def search_catalog(
    entries: list[CatalogEntry],
    *,
    query: str | None = None,
    source: str | None = None,
    modality: str | None = None,
    task: str | None = None,
    language: str | None = None,
    domain: str | None = None,
    status: str | None = None,
    has_card: bool | None = None,
    tier: str | None = None,
) -> list[CatalogEntry]:
    """기본 카탈로그 필드로 항목을 필터링한다."""

    normalized_query = query.casefold() if query else None
    matches: list[CatalogEntry] = []

    for entry in entries:
        if source and _nested_text(entry, "source", "id") != source:
            continue
        if modality and modality not in _string_list(entry.get("modalities")):
            continue
        if task and task not in _string_list(entry.get("tasks")):
            continue
        if language and language not in _string_list(entry.get("languages")):
            continue
        if domain and domain not in _string_list(entry.get("domains")):
            continue
        if status and entry.get("status") != status:
            continue
        if has_card is not None and isinstance(entry.get("card_path"), str) is not has_card:
            continue
        if tier and entry.get("tier") != tier:
            continue
        if normalized_query and normalized_query not in catalog_search_text(entry).casefold():
            continue
        matches.append(entry)

    return matches


def _nested_text(entry: CatalogEntry, parent: str, child: str) -> str | None:
    value = entry.get(parent)
    if not isinstance(value, dict):
        return None
    nested = value.get(child)
    return nested if isinstance(nested, str) else None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def catalog_search_text(entry: CatalogEntry) -> str:
    """검색어를 비교하는 텍스트. 저장소 검색과 수집 색인이 같은 규칙을 쓴다."""

    fields: list[str] = []
    for key in ("dataset_id",):
        value = entry.get(key)
        if isinstance(value, str):
            fields.append(value)
    for key in ("name", "description"):
        value = entry.get(key)
        if isinstance(value, dict):
            fields.extend(item for item in value.values() if isinstance(item, str))
    fields.extend(_string_list(entry.get("domains")))
    fields.extend(_string_list(entry.get("tasks")))
    # 0.2.0 수집 항목은 제공처 원문 메타데이터를 구조화해 둔다. 0.1에서 설명에 들어 있던
    # 값처럼 계속 검색되도록 문자열 값을 포함한다.
    fields.extend(_metadata_strings(entry.get("provider_metadata")))
    return " ".join(fields)


def _metadata_strings(value: object, *, depth: int = 0) -> list[str]:
    if depth > 8:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [
            text for item in value.values() for text in _metadata_strings(item, depth=depth + 1)
        ]
    if isinstance(value, list):
        return [text for item in value for text in _metadata_strings(item, depth=depth + 1)]
    return []


CATALOG_DIGEST_EXCLUDED_FIELDS = frozenset({"$schema", "card_path"})


def catalog_entry_digest(entry: CatalogEntry) -> str:
    """카드가 기준으로 삼는 카탈로그 항목 내용의 SHA-256.

    카드를 연결할 때 바뀌는 ``card_path``와 편집기용 ``$schema``는 뺀다. 키를 정렬한 UTF-8
    JSON으로 계산하므로 직렬화 순서나 공백과 무관하다.
    """

    payload = {
        key: value for key, value in entry.items() if key not in CATALOG_DIGEST_EXCLUDED_FIELDS
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
