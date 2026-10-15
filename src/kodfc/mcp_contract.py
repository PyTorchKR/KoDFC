"""읽기 전용 MCP 응답·오류 계약 v0.2.

서비스 계층과 CLI 출력은 그대로 두고, MCP 경계에서만 에이전트가 쓰기 좋은 형태로 바꾼다.

- 검색은 기본으로 요약 항목을 돌려주고 상세는 ``get_dataset``으로 조회한다.
- 페이지에는 ``next_offset``·``has_more``를 넣어 다음 호출을 계산하지 않게 한다.
- 도구 오류는 ``{"error": {"code", "message", "retryable", "next_action"}}`` JSON 문자열이다.
  MCP SDK가 앞에 붙이는 ``Error executing tool ...:`` 접두어는 :func:`parse_tool_error`가 건너뛴다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal, TypedDict

from kodfc.errors import KODFCError

MCP_CONTRACT_VERSION = "0.2.0"

type SearchView = Literal["summary", "full"]
SEARCH_VIEWS: tuple[SearchView, ...] = ("summary", "full")

SUMMARY_FIELDS: tuple[str, ...] = (
    "dataset_id",
    "name",
    "source",
    "status",
    "access_type",
    "license_name",
    "domains",
    "modalities",
    "tasks",
    "languages",
    "updated_at",
    "has_card",
)

_NEXT_ACTIONS: dict[str, str] = {
    "INVALID_LIMIT": "limit을 입력 스키마의 minimum~maximum 범위로 지정하세요.",
    "INVALID_OFFSET": "offset을 0 이상으로 지정하세요.",
    "INVALID_QUERY": "query를 200자 이하로 줄이세요.",
    "INVALID_FILTER": "입력 스키마의 enum 또는 get_taxonomy가 돌려준 값을 사용하세요.",
    "INVALID_DATASET_ID": "search_datasets가 돌려준 dataset_id를 그대로 사용하세요.",
    "DATASET_NOT_FOUND": "search_datasets로 dataset_id를 다시 확인하세요.",
    "CARD_NOT_AVAILABLE": (
        "연결된 Fitness Card가 없습니다. get_dataset 결과만 근거로 쓰고 "
        "검토되지 않은 항목은 추정하지 마세요."
    ),
    "SCHEMA_NOT_FOUND": "입력 스키마의 enum에 있는 스키마 이름을 사용하세요.",
}


class SourceSummary(TypedDict):
    id: str | None
    name: str | None
    provider: str | None


class DatasetSummary(TypedDict):
    """``view="summary"`` 검색 항목. 판단에 필요한 상세는 ``get_dataset``으로 본다."""

    dataset_id: str
    name: dict[str, str]
    source: SourceSummary
    status: str | None
    access_type: str | None
    license_name: str | None
    domains: list[str]
    modalities: list[str]
    tasks: list[str]
    languages: list[str]
    updated_at: str | None
    has_card: bool


class SearchPage(TypedDict):
    contract_version: str
    view: str
    items: list[dict[str, Any]]
    total: int
    offset: int
    limit: int
    next_offset: int | None
    has_more: bool


class StatusIssue(TypedDict):
    location: str
    message: str


class CatalogStatus(TypedDict):
    contract_version: str
    dataset_count: int
    linked_card_count: int
    valid_card_count: int
    issue_count: int
    is_valid: bool
    issues: list[StatusIssue]
    schema_version: str
    read_only: bool


class TaxonomyDocument(TypedDict):
    sources: dict[str, Any]
    taxonomy: dict[str, Any]


class ToolErrorPayload(TypedDict):
    code: str
    message: str
    retryable: bool
    next_action: str | None


def summarize_entry(entry: Mapping[str, Any]) -> DatasetSummary:
    """카탈로그 항목을 검색 목록용 요약으로 줄인다. 값은 바꾸거나 추정하지 않는다."""

    source = _mapping(entry.get("source"))
    access = _mapping(entry.get("access"))
    license_ = _mapping(entry.get("license"))
    metadata = _mapping(entry.get("metadata"))
    name = _mapping(entry.get("name"))
    return {
        "dataset_id": str(entry.get("dataset_id", "")),
        "name": {key: value for key, value in name.items() if isinstance(value, str)},
        "source": {
            "id": _text(source.get("id")),
            "name": _text(source.get("name")),
            "provider": _text(source.get("provider")),
        },
        "status": _text(entry.get("status")),
        "access_type": _text(access.get("type")),
        "license_name": _text(license_.get("name")),
        "domains": _texts(entry.get("domains")),
        "modalities": _texts(entry.get("modalities")),
        "tasks": _texts(entry.get("tasks")),
        "languages": _texts(entry.get("languages")),
        "updated_at": _text(metadata.get("updated_at")),
        "has_card": isinstance(entry.get("card_path"), str),
    }


def search_page(result: Mapping[str, Any], *, view: SearchView) -> SearchPage:
    """서비스 검색 결과를 v0.2 페이지로 바꾼다."""

    items = list(result["items"])
    offset = int(result["offset"])
    total = int(result["total"])
    following = offset + len(items)
    next_offset = following if items and following < total else None
    return {
        "contract_version": MCP_CONTRACT_VERSION,
        "view": view,
        "items": [
            dict(summarize_entry(item)) if view == "summary" else dict(item) for item in items
        ],
        "total": total,
        "offset": offset,
        "limit": int(result["limit"]),
        "next_offset": next_offset,
        "has_more": next_offset is not None,
    }


def catalog_status(status: Mapping[str, Any]) -> CatalogStatus:
    """서비스 상태에 계약 버전을 붙인다."""

    return {
        "contract_version": MCP_CONTRACT_VERSION,
        "dataset_count": int(status["dataset_count"]),
        "linked_card_count": int(status["linked_card_count"]),
        "valid_card_count": int(status["valid_card_count"]),
        "issue_count": int(status["issue_count"]),
        "is_valid": bool(status["is_valid"]),
        "issues": [
            {"location": str(issue["location"]), "message": str(issue["message"])}
            for issue in status["issues"]
        ],
        "schema_version": str(status["schema_version"]),
        "read_only": bool(status["read_only"]),
    }


def error_payload(error: KODFCError) -> ToolErrorPayload:
    """``KODFCError``를 기계가 읽을 수 있는 오류로 바꾼다. 경로를 새로 넣지 않는다."""

    code = error.code or "KODFC_ERROR"
    return {
        "code": code,
        "message": error.detail,
        "retryable": False,
        "next_action": _NEXT_ACTIONS.get(code),
    }


def tool_error_text(error: KODFCError) -> str:
    """MCP 도구 오류 본문(JSON 문자열)."""

    return json.dumps({"error": error_payload(error)}, ensure_ascii=False)


def parse_tool_error(text: str) -> ToolErrorPayload | None:
    """MCP 도구 오류 텍스트에서 v0.2 오류 객체를 꺼낸다. 형식이 다르면 ``None``."""

    start = text.find("{")
    if start < 0:
        return None
    try:
        document = json.loads(text[start:])
    except ValueError:
        return None
    if not isinstance(document, dict):
        return None
    error = document.get("error")
    if (
        not isinstance(error, dict)
        or not isinstance(error.get("code"), str)
        or not isinstance(error.get("message"), str)
        or not isinstance(error.get("retryable"), bool)
    ):
        return None
    next_action = error.get("next_action")
    return {
        "code": error["code"],
        "message": error["message"],
        "retryable": error["retryable"],
        "next_action": next_action if isinstance(next_action, str) else None,
    }


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _texts(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
