"""카탈로그 JSONL 읽기와 검색."""

from __future__ import annotations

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
        if normalized_query and normalized_query not in _search_text(entry).casefold():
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


def _search_text(entry: CatalogEntry) -> str:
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
    return " ".join(fields)
