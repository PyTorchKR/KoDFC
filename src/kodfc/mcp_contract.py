"""읽기 전용 MCP 응답·오류 계약 v0.2.

서비스 계층과 CLI 출력은 그대로 두고, MCP 경계에서만 에이전트가 쓰기 좋은 형태로 바꾼다.

- 검색은 기본으로 요약 항목을 돌려주고 상세는 ``get_dataset``으로 조회한다.
- 페이지에는 ``next_offset``·``has_more``를 넣어 다음 호출을 계산하지 않게 한다.
- 도구 오류는 ``{"error": {"code", "message", "retryable", "next_action"}}`` JSON 문자열이다.
  MCP SDK가 앞에 붙이는 ``Error executing tool ...:`` 접두어는 :func:`parse_tool_error`가 건너뛴다.
- 응답은 :mod:`kodfc.mcp_budget`의 추정 토큰 상한 안으로 맞춘다. 검색 페이지는 상한에 닿으면
  ``limit``보다 적게 담고 ``size_limited``를 ``true``로 둔다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal, TypedDict

from kodfc.errors import KODFCError
from kodfc.mcp_budget import (
    OMITTED_KEY,
    RESPONSE_CHAR_BUDGET,
    RESPONSE_TOKEN_BUDGET,
    fit_entry,
    fit_page_items,
    text_cost,
)

MCP_CONTRACT_VERSION = "0.2.0"

type SearchView = Literal["summary", "full"]
SEARCH_VIEWS: tuple[SearchView, ...] = ("summary", "full")

SUMMARY_FIELDS: tuple[str, ...] = (
    "dataset_id",
    "name",
    "source",
    "status",
    "tier",
    "access_type",
    "license_name",
    "domains",
    "modalities",
    "tasks",
    "languages",
    "updated_at",
    "has_card",
)

_RETRYABLE_CODES: frozenset[str] = frozenset(
    {"PROVIDER_RATE_LIMITED", "PROVIDER_UNAVAILABLE", "JOB_LIMIT_REACHED", "JOB_INTERRUPTED"}
)
_NEXT_ACTIONS: dict[str, str] = {
    "INVALID_LIMIT": "limit을 입력 스키마의 minimum~maximum 범위로 지정하세요.",
    "INVALID_OFFSET": "offset을 0 이상, 이전 응답의 next_offset 이하로 지정하세요.",
    "INVALID_POINTER": (
        "응답의 kodfc_omitted.pointer 값을 그대로 넘기세요. /provider_metadata 아래만 "
        "조회할 수 있습니다."
    ),
    "INVALID_QUERY": "query를 200자 이하로 줄이세요.",
    "INVALID_FILTER": "입력 스키마의 enum 또는 get_taxonomy가 돌려준 값을 사용하세요.",
    "INVALID_DATASET_ID": (
        "검색 도구(search_datasets 또는 search_live)가 돌려준 ID를 그대로 사용하세요."
    ),
    "DATASET_NOT_FOUND": "search_datasets로 dataset_id를 다시 확인하세요.",
    "CARD_NOT_AVAILABLE": (
        "연결된 Fitness Card가 없습니다. get_dataset 결과만 근거로 쓰고 "
        "검토되지 않은 항목은 추정하지 마세요."
    ),
    "SCHEMA_NOT_FOUND": "입력 스키마의 enum에 있는 스키마 이름을 사용하세요.",
    "SCHEMA_VERSION_UNSUPPORTED": "get_schema 설명에 있는 지원 버전을 지정하거나 생략하세요.",
    "PROVIDER_AUTH_REQUIRED": (
        "사용자에게 터미널에서 `kodfc auth set <제공처>`를 실행하도록 안내하세요. 키를 대화로 "
        "받지 마세요."
    ),
    "PROVIDER_AUTH_FAILED": "사용자가 제공처에서 인증키와 활용신청·승인 상태를 확인해야 합니다.",
    "PROVIDER_ACCESS_NOT_APPROVED": (
        "사용자가 제공처 누리집에서 이용 신청·승인 또는 접근 동의를 마쳐야 합니다."
    ),
    "PROVIDER_RATE_LIMITED": "잠시 기다린 뒤 같은 요청을 다시 보내세요.",
    "PROVIDER_UNAVAILABLE": "잠시 뒤 다시 시도하고, 계속 실패하면 제공처 상태를 확인하세요.",
    "CAPABILITY_DISABLED": "사용자에게 서버 시작 인자 --enable 변경이 필요하다고 알리세요.",
    "DOWNLOAD_TOO_LARGE": "list_dataset_files로 크기를 보고 file_ids를 골라 받으세요.",
    "FILE_SELECTION_REQUIRED": "list_dataset_files가 돌려준 file_id를 file_ids에 넣으세요.",
    "INVALID_LOCATION": "list_workspace가 돌려준 location을 그대로 사용하세요.",
    "LOCATION_NOT_FOUND": "list_workspace로 쓸 수 있는 위치를 확인하세요.",
    "PREVIEW_NOT_ALLOWED": (
        "profile_data의 통계만 쓰세요. 원문 공개는 사용자가 시작 설정으로 정합니다."
    ),
    "INVALID_PROBLEM_SPEC": "오류 문구가 가리키는 필드를 고쳐 다시 호출하세요.",
    "CONFIRMATION_REQUIRED": "계획 내용을 사용자에게 보여 주고 명시적 동의를 받으세요.",
    "PUBLICATION_BLOCKED": "prepare_publication의 blocking 항목을 사용자와 해결하세요.",
    "PUBLICATION_STALE": "prepare_publication을 다시 실행하세요.",
    "PUBLICATION_ALREADY_DONE": (
        "이미 올린 계획입니다. 다시 올려야 하면 prepare_publication으로 새 계획을 만들어 "
        "사용자에게 보여 주고 동의를 받으세요."
    ),
    "DOWNLOAD_TARGET_EXISTS": "list_workspace로 이미 받은 자료를 확인하고 그 자료를 쓰세요.",
    "NO_DOWNLOADABLE_FILES": (
        "사용자가 제공처에서 직접 받아 데이터 루트(--data-root)에 두면 profile_data로 분석할 수 "
        "있습니다."
    ),
    "REPORT_MISMATCH": (
        "오류 문구가 알려 주는 위치를 profile_data로 프로파일한 report_id를 쓰거나, 받은 자료라면 "
        "그 자료의 '제공처:ID' 참조로 다시 검토하세요."
    ),
    "UNSUPPORTED_ENCODING": (
        "사용자에게 파일을 UTF-8로 저장해 달라고 안내한 뒤 다시 실행하세요. 다른 인코딩으로 "
        "추측하지 마세요."
    ),
    "REPORT_NOT_FOUND": "profile_data를 먼저 실행하고 그 결과의 report_id를 쓰세요.",
    "PLAN_NOT_FOUND": "prepare_publication을 다시 실행하고 그 결과의 plan_id를 쓰세요.",
    "SOURCE_RECORD_MISSING": "list_workspace가 돌려준 'downloads/제공처/ID' 위치를 쓰세요.",
    "INVALID_FILE_ID": "list_dataset_files가 돌려준 file_id를 그대로 쓰세요.",
    "INVALID_OPTION": "오류 문구가 알려 준 형식으로 options 값을 고치세요.",
    "INVALID_DATASET_REF": "search_live가 돌려준 ref('제공처:ID')를 그대로 쓰세요.",
    "UNKNOWN_PROVIDER": "get_setup_status가 돌려준 제공처 ID를 쓰세요.",
    "PROVIDER_URL_NOT_ALLOWED": (
        "제공처가 허용 목록 밖 주소를 돌려줬습니다. 다시 시도하지 말고 사용자에게 알리세요."
    ),
    "PROVIDER_NOT_FOUND": "search_live로 ID를 다시 확인하세요.",
    "PROVIDER_RESPONSE_TOO_LARGE": "검색 조건을 좁히거나 받을 파일을 지정하세요.",
    "PROVIDER_RESPONSE_INVALID": (
        "제공처 응답 형식이 달라졌을 수 있습니다. 다른 제공처로 진행하고 사용자에게 알리세요."
    ),
    "WORKSPACE_UNAVAILABLE": "사용자에게 작업공간의 디스크 공간과 폴더 권한 확인을 요청하세요.",
    "PUBLISH_FAILED": "사용자가 토큰의 쓰기 권한과 저장소 이름을 확인해야 합니다.",
    "INTERNAL_ERROR": "같은 입력으로 반복되면 사용자에게 이슈 등록을 안내하세요.",
    "JOB_NOT_FOUND": "작업을 시작한 도구가 돌려준 job_id를 그대로 쓰세요.",
    "JOB_LIMIT_REACHED": "get_job으로 실행 중인 작업이 끝나기를 기다린 뒤 다시 시도하세요.",
    "JOB_CANCELLED": "취소된 작업입니다. 필요하면 사용자에게 확인한 뒤 다시 시작하세요.",
    "JOB_INTERRUPTED": "작업을 다시 시작하세요.",
    "CARD_STALE": (
        "카드가 현재 카탈로그 항목보다 오래되었습니다. 카드 내용을 근거로 쓰지 말고 "
        "get_dataset 결과만 사용하세요."
    ),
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
    tier: str | None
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
    size_limited: bool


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
        "tier": _text(entry.get("tier")),
        "access_type": _text(access.get("type")),
        "license_name": _text(license_.get("name")),
        "domains": _texts(entry.get("domains")),
        "modalities": _texts(entry.get("modalities")),
        "tasks": _texts(entry.get("tasks")),
        "languages": _texts(entry.get("languages")),
        "updated_at": _text(metadata.get("updated_at")),
        "has_card": isinstance(entry.get("card_path"), str),
    }


def search_page(
    result: Mapping[str, Any],
    *,
    view: SearchView,
    budget: int = RESPONSE_TOKEN_BUDGET,
) -> SearchPage:
    """서비스 검색 결과를 v0.2 페이지로 바꾼다.

    항목은 응답 상한 안에서 앞에서부터 담는다. 상한에 닿으면 남은 항목은 ``next_offset``으로
    넘기고 ``size_limited``를 ``true``로 둔다. ``full`` 보기의 각 항목은 먼저
    :func:`kodfc.mcp_budget.fit_entry`로 한 항목이 상한을 넘지 않게 맞춘다.
    """

    offset = int(result["offset"])
    total = int(result["total"])
    page: SearchPage = {
        "contract_version": MCP_CONTRACT_VERSION,
        "view": view,
        "items": [],
        "total": total,
        "offset": offset,
        "limit": int(result["limit"]),
        "next_offset": None,
        "has_more": False,
        "size_limited": False,
    }
    available = budget - text_cost(json.dumps(page, ensure_ascii=False, separators=(",", ":")))
    candidates = [
        dict(summarize_entry(item)) if view == "summary" else fit_entry(item, budget=available)
        for item in result["items"]
    ]
    items = fit_page_items(candidates, budget=available)
    following = offset + len(items)
    next_offset = following if items and following < total else None
    page["items"] = items
    page["next_offset"] = next_offset
    page["has_more"] = next_offset is not None
    page["size_limited"] = len(items) < len(candidates)
    return page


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
        "retryable": code in _RETRYABLE_CODES,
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


LOCAL_INPUT_SCHEMA_VERSION = "0.1.0"
LOCAL_INPUT_ACTIONS: tuple[str, ...] = ("profile", "cpu_baseline")


def local_input_template(entry: Mapping[str, Any]) -> dict[str, Any]:
    """카탈로그 항목에서 로컬 입력 계약의 식별 필드만 채운 템플릿을 만든다.

    입력 파일·버전·허용 작업·권리 근거는 사용자가 확인해 채운다. 이 템플릿은 이용 권한을
    부여하지 않으며 권리 근거 URL을 카탈로그에서 추정해 넣지 않는다.
    """

    source = _mapping(entry.get("source"))
    contract_source = {
        "id": _text(source.get("id")),
        "source_dataset_id": _text(source.get("source_dataset_id")),
        "dataset_url": _text(source.get("dataset_url")),
    }
    missing = [f"source.{key}" for key, value in contract_source.items() if value is None]
    return {
        "contract_version": MCP_CONTRACT_VERSION,
        "template": {
            "schema_version": LOCAL_INPUT_SCHEMA_VERSION,
            "dataset_id": str(entry.get("dataset_id", "")),
            "source": contract_source,
            "version": None,
            "input": {"path": None, "sha256": None, "size_bytes": None},
            "permitted_actions": [],
            "rights_evidence_urls": [],
        },
        "fill_in": [
            "version",
            "input.path",
            "input.sha256",
            "input.size_bytes",
            "permitted_actions",
            "rights_evidence_urls",
        ],
        "allowed_actions": list(LOCAL_INPUT_ACTIONS),
        "missing_catalog_fields": missing,
        "plannable": not missing,
        "schema": "get_schema('local-input')",
        "rules": [
            "이 템플릿은 이용·처리 권한을 부여하지 않습니다.",
            "rights_evidence_urls에는 사람이 확인한 공식 이용 조건 근거만 넣습니다.",
            "입력 파일은 사용자가 확보해 허용 폴더에 둔 파일이며 MCP로 전달하지 않습니다.",
            "missing_catalog_fields가 있으면 카탈로그와 대조할 수 없어 계획이 거부됩니다.",
        ],
        "next_steps": [
            "kodfc workflow plan --job-root <비공개 작업 폴더> --repository-root <저장소> "
            "또는 --inventory-index <색인> --contract <계약 JSON> --allowed-root <입력 폴더>",
            "사용자가 처리 권한을 확인한 뒤 kodfc workflow run --job-id <ID> "
            "--allow-local-processing",
        ],
    }


RESOURCE_TEMPLATES: tuple[tuple[str, str], ...] = (
    (
        "kodfc://datasets/{dataset_id}",
        "카탈로그 항목. get_dataset과 같은 응답 크기 상한을 적용합니다.",
    ),
    (
        "kodfc://cards/{dataset_id}",
        "연결된 Fitness Card. 카드가 없으면 리소스 없음 오류이며, 이유와 다음 행동은 "
        "get_fitness_card 도구 오류의 code·next_action으로 확인합니다.",
    ),
    (
        "kodfc://datasets/{dataset_id}/local-input-template",
        "로컬 입력 계약 템플릿. 권한을 부여하지 않으며 kodfc workflow CLI에서 사용합니다.",
    ),
)


def usage_guide() -> dict[str, Any]:
    """URI 템플릿을 나열하지 않는 클라이언트도 읽을 수 있는 고정 사용 안내."""

    return {
        "contract_version": MCP_CONTRACT_VERSION,
        "workflow": [
            "search_datasets로 후보를 찾습니다(기본 view=summary). 다음 페이지는 next_offset을 "
            "offset으로 넘기고 has_more=false면 끝입니다.",
            "get_dataset으로 출처·접근 조건·라이선스를, get_fitness_card로 검토 수준·근거·한계를 "
            "확인합니다.",
            "unknown, not_assessed 또는 카드에 없는 내용은 추정하지 않습니다.",
        ],
        "resource_templates": [
            {"uri_template": uri, "description": description}
            for uri, description in RESOURCE_TEMPLATES
        ],
        "response_size": {
            "max_estimated_tokens": RESPONSE_TOKEN_BUDGET,
            "max_characters": RESPONSE_CHAR_BUDGET,
            "search": "상한에 닿으면 limit보다 적게 담고 size_limited=true입니다. next_offset으로 "
            "이어 봅니다.",
            "omitted_value": f'{{"{OMITTED_KEY}": {{"pointer", "type", "length", '
            '"approx_tokens"}}',
            "follow": "get_dataset(dataset_id, pointer=<그 pointer>, offset=<next_offset>)으로 "
            "나눠 봅니다. provider_metadata 밖의 필드는 생략하지 않습니다.",
        },
        "errors": {
            "format": '{"error": {"code", "message", "retryable", "next_action"}}',
            "codes": sorted(_NEXT_ACTIONS),
        },
    }


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _texts(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
