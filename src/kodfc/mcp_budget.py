"""MCP 응답 크기 상한과 ``provider_metadata`` 나눠 보기.

MCP 클라이언트는 도구 결과 크기를 제한한다. Claude Code는 결과가 기본 25,000토큰
(``MAX_MCP_OUTPUT_TOKENS``) 또는 50,000자를 넘으면 내용을 대화에 넣지 않고 파일로만 남긴다.
수집 색인의 일부 항목은 ``provider_metadata``에 코드북·코드표·인라인 이미지가 들어 있어
수십만~150만 자에 이른다. 그래서 MCP 경계에서 응답을 추정 :data:`RESPONSE_TOKEN_BUDGET`토큰,
:data:`RESPONSE_CHAR_BUDGET`자 이하로 맞춘다.

- 상한 이하인 항목은 바꾸지 않는다.
- 줄일 때는 ``provider_metadata`` 안만 바꾼다. license·access 등 판단 필드는 그대로 둔다.
  먼저 긴 인라인 ``data:`` URI(base64)를 짧은 표시로 바꾸고, 그래도 크면 큰 하위 값을
  ``{"kodfc_omitted": {"pointer", "type", "length", "approx_tokens"}}`` 표시로 바꾼다.
- 생략된 값은 :func:`dataset_part`로 JSON Pointer(RFC 6901)와 ``offset``을 받아 나눠 본다.

토큰 수는 모델 토크나이저 없이 추정한다. 압축 JSON에서 ASCII 3자를 1토큰, 그 밖의 문자
(한글 등)를 1자당 1토큰으로 센다. 실제보다 크게 잡는 쪽을 택한 근사치다. 크기 비교에는 이
추정 토큰과 ``글자 수 / 2.5`` 중 큰 값(:func:`response_cost`)을 써서 두 상한을 함께 지킨다.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, TypedDict

from kodfc.errors import KODFCError

RESPONSE_TOKEN_BUDGET: Final = 16_000
RESPONSE_CHAR_BUDGET: Final = 40_000
_CHARS_PER_COST: Final = RESPONSE_CHAR_BUDGET / RESPONSE_TOKEN_BUDGET
OMITTED_KEY: Final = "kodfc_omitted"
PROVIDER_METADATA_POINTER: Final = "/provider_metadata"

# 표시보다 충분히 큰 값만 생략 후보로 삼는다.
_MIN_CANDIDATE_TOKENS: Final = 160
_MARKER_BASE_TOKENS: Final = 48
# 하위 값이 부모 크기의 이 비율 이상이면 부모 대신 그 하위 값을 생략해 형제 값을 남긴다.
_DESCEND_RATIO: Final = 0.9
# pointer 조회에서 한 번에 보여 주는 개요의 최대 생략 표시 수. 넘으면 나눠 보낸다.
_MAX_OVERVIEW_MARKERS: Final = 20
# pointer 조회 응답의 고정 필드(계약 버전, dataset_id, offset 등) 몫.
_PART_ENVELOPE_TOKENS: Final = 120
_MAX_POINTER_LENGTH: Final = 2048
_MAX_POINTER_DEPTH: Final = 64
_DATA_URI: Final = re.compile(
    r"data:(?P<mime>[\w.+-]+/[\w.+-]+)?(?:;[\w.+-]+=[\w.+-]*)*;base64,[A-Za-z0-9+/=]{256,}"
)
_INDEX: Final = re.compile(r"0|[1-9][0-9]*")

type JsonPath = tuple[str | int, ...]


class DatasetPart(TypedDict):
    """``get_dataset``의 ``pointer`` 조회 응답."""

    contract_version: str
    dataset_id: str
    pointer: str
    type: str
    value: Any
    total: int | None
    offset: int
    next_offset: int | None
    has_more: bool


def estimate_tokens(value: object) -> int:
    """압축 JSON 직렬화 기준 추정 토큰 수."""

    return text_tokens(_dumps(value))


def text_tokens(text: str) -> int:
    """문자열의 추정 토큰 수. ASCII 3자를 1토큰, 그 밖의 문자 1자를 1토큰으로 센다."""

    ascii_count = len(text.encode("ascii", "ignore"))
    return math.ceil(ascii_count / 3) + len(text) - ascii_count


def response_cost(value: object) -> int:
    """응답 크기 비교 값. 압축 JSON의 추정 토큰과 ``글자 수 / 2.5`` 중 큰 값.

    ``budget``이 :data:`RESPONSE_TOKEN_BUDGET`이면 추정 토큰과 :data:`RESPONSE_CHAR_BUDGET`자를
    함께 넘지 않는다.
    """

    return text_cost(_dumps(value))


def text_cost(text: str) -> int:
    """문자열의 :func:`response_cost`."""

    return max(text_tokens(text), math.ceil(len(text) / _CHARS_PER_COST))


def fit_entry(entry: Mapping[str, Any], *, budget: int = RESPONSE_TOKEN_BUDGET) -> dict[str, Any]:
    """카탈로그 항목을 상한 안으로 맞춘다. 상한 이하이면 그대로 복사해 돌려준다.

    ``provider_metadata``만 줄이며, 그것만으로 부족하면 ``provider_metadata`` 전체를 표시로
    바꾼다. 원본 ``entry``는 바꾸지 않는다.
    """

    document = dict(entry)
    metadata = document.get("provider_metadata")
    if not isinstance(metadata, dict) or response_cost(document) <= budget:
        return document
    document["provider_metadata"] = strip_data_uris(metadata)
    shrunk, _ = _shrink(document, ("provider_metadata",), budget, base="")
    assert isinstance(shrunk, dict)
    return shrunk


def strip_data_uris(value: Any) -> Any:
    """문자열 안의 긴 base64 ``data:`` URI를 길이만 남긴 표시로 바꾼 사본."""

    if isinstance(value, str):
        return _DATA_URI.sub(_data_uri_label, value) if "base64," in value else value
    if isinstance(value, dict):
        return {key: strip_data_uris(item) for key, item in value.items()}
    if isinstance(value, list):
        return [strip_data_uris(item) for item in value]
    return value


def dataset_part(
    entry: Mapping[str, Any],
    *,
    contract_version: str,
    pointer: str,
    offset: int = 0,
    budget: int = RESPONSE_TOKEN_BUDGET,
) -> DatasetPart:
    """항목의 ``provider_metadata`` 아래 값을 상한 안에서 나눠 돌려준다.

    배열은 원소, 객체는 키 순서, 문자열은 글자 단위로 ``offset``부터 담는다. 배열과 객체는
    ``offset``이 0이면 먼저 큰 하위 값 몇 개만 표시로 바꿔 전체를 한 번에 보여 주고, 그렇게
    맞지 않으면 원소·키 단위로 나눈다. 긴 ``data:`` URI는 항상 표시로 바꾼다.
    """

    path = parse_pointer(pointer)
    if path[:1] != ("provider_metadata",):
        raise KODFCError("INVALID_POINTER: pointer는 /provider_metadata 아래만 조회할 수 있습니다.")
    if offset < 0:
        raise KODFCError("INVALID_OFFSET: offset은 0 이상이어야 합니다.")
    value = strip_data_uris(_resolve(entry, path))
    available = max(budget - _PART_ENVELOPE_TOKENS - text_cost(pointer), 1)
    total: int | None = len(value) if isinstance(value, str | list | dict) else None
    if total is None:
        if offset:
            raise KODFCError("INVALID_OFFSET: 단일 값에는 offset을 쓸 수 없습니다.")
        part, count = value, 0
    else:
        if offset and offset >= total:
            raise KODFCError(f"INVALID_OFFSET: offset은 {total} 미만이어야 합니다.")
        if isinstance(value, str):
            part = _string_chunk(value, offset, available)
            count = len(part)
        else:
            part, count = _container_part(value, offset, pointer, available)
    following = offset + count
    next_offset = following if total is not None and following < total else None
    return {
        "contract_version": contract_version,
        "dataset_id": str(entry.get("dataset_id", "")),
        "pointer": pointer,
        "type": _json_type(value),
        "value": part,
        "total": total,
        "offset": offset,
        "next_offset": next_offset,
        "has_more": next_offset is not None,
    }


def fit_page_items(items: list[dict[str, Any]], *, budget: int) -> list[dict[str, Any]]:
    """검색 페이지 항목을 앞에서부터 상한까지 담는다. 첫 항목은 항상 담는다.

    들어가지 않는 항목에서 멈추며, 그 항목부터 다음 페이지로 넘긴다.
    """

    kept: list[dict[str, Any]] = []
    used = 2
    for item in items:
        cost = response_cost(item) + 1
        if kept and used + cost > budget:
            break
        kept.append(item)
        used += cost
    return kept


def parse_pointer(pointer: str) -> JsonPath:
    """RFC 6901 JSON Pointer를 경로로 바꾼다. 배열 첨자는 검증 시점에 정수로 바꾼다."""

    if len(pointer) > _MAX_POINTER_LENGTH or not pointer.startswith("/"):
        raise KODFCError("INVALID_POINTER: pointer는 '/'로 시작하는 JSON Pointer여야 합니다.")
    tokens = pointer[1:].split("/")
    if len(tokens) > _MAX_POINTER_DEPTH or re.search(r"~(?![01])", pointer):
        raise KODFCError("INVALID_POINTER: pointer 형식이 올바르지 않습니다.")
    return tuple(token.replace("~1", "/").replace("~0", "~") for token in tokens)


def format_pointer(path: JsonPath) -> str:
    """경로를 RFC 6901 JSON Pointer로 바꾼다."""

    return "".join("/" + str(token).replace("~", "~0").replace("/", "~1") for token in path)


@dataclass(frozen=True, slots=True)
class _Candidate:
    tokens: int
    order: int
    path: JsonPath
    value: Any


def _shrink(document: Any, region: JsonPath, budget: int, *, base: str) -> tuple[Any, int]:
    """``region`` 아래 큰 하위 값을 표시로 바꿔 ``document``를 상한 안으로 줄인다.

    넘친 양을 혼자 메울 수 있는 값 중 가장 작은 것을 고르고, 그런 값이 없으면 가장 큰 값을
    바꾼 뒤 반복한다. 고른 값의 하위 값 하나가 거의 전부를 차지하면 그 하위 값을 바꿔 형제
    값을 남긴다. 후보가 없으면 ``region`` 자체를 표시로 바꾼다(문서 루트는 제외).
    바뀐 문서와 넣은 표시 수를 돌려준다.
    """

    markers = 0
    while (total := response_cost(document)) > budget:
        excess = total - budget
        candidates: list[_Candidate] = []
        target = _get(document, region)
        _measure(target, region, candidates, root=True)
        usable = [item for item in candidates if item.tokens >= _MIN_CANDIDATE_TOKENS]
        if not usable:
            if not region or _is_marker(target):
                break
            chosen = _Candidate(0, 0, region, target)
        else:
            sufficient = [
                item for item in usable if item.tokens - _marker_cost(item.path, base) >= excess
            ]
            chosen = (
                min(sufficient, key=lambda item: (item.tokens, item.order))
                if sufficient
                else max(usable, key=lambda item: (item.tokens, -item.order))
            )
            chosen = _descend(chosen, {item.path: item for item in usable})
        marker = _marker(base + format_pointer(chosen.path), chosen.value)
        document = _replace(document, chosen.path, marker)
        markers += 1
        if not usable:
            break
    return document, markers


def _descend(chosen: _Candidate, by_path: Mapping[JsonPath, _Candidate]) -> _Candidate:
    """하위 값 하나가 거의 전부를 차지하는 동안 그 하위 값으로 내려간다."""

    while isinstance(chosen.value, dict | list):
        keys = chosen.value.keys() if isinstance(chosen.value, dict) else range(len(chosen.value))
        heaviest = max(
            (by_path[path] for key in keys if (path := (*chosen.path, key)) in by_path),
            key=lambda item: item.tokens,
            default=None,
        )
        if heaviest is None or heaviest.tokens < chosen.tokens * _DESCEND_RATIO:
            break
        chosen = heaviest
    return chosen


def _measure(value: Any, path: JsonPath, out: list[_Candidate], *, root: bool = False) -> int:
    """값의 추정 토큰 수를 아래에서부터 더하고, 루트를 뺀 하위 값을 후보로 모은다."""

    if _is_marker(value):
        return response_cost(value)
    if isinstance(value, dict):
        tokens = 1 + sum(
            text_cost(_dumps(key)) + 1 + _measure(item, (*path, key), out)
            for key, item in value.items()
        )
    elif isinstance(value, list):
        tokens = 1 + sum(
            1 + _measure(item, (*path, index), out) for index, item in enumerate(value)
        )
    else:
        tokens = response_cost(value)
        if not isinstance(value, str):
            return tokens
    if not root:
        out.append(_Candidate(tokens, len(out), path, value))
    return tokens


def _container_part(
    value: list[Any] | dict[str, Any], offset: int, pointer: str, budget: int
) -> tuple[Any, int]:
    """배열·객체의 개요나 ``offset``부터의 일부와 담은 원소·키 수."""

    if offset == 0:
        overview, markers = _shrink(value, (), budget, base=pointer)
        if markers <= _MAX_OVERVIEW_MARKERS and response_cost(overview) <= budget:
            return overview, len(value)
    members: list[tuple[str | int, Any]] = (
        list(value.items()) if isinstance(value, dict) else list(enumerate(value))
    )
    kept = _members(members, offset, pointer, budget)
    if isinstance(value, dict):
        return {str(key): item for key, item in kept}, len(kept)
    return [item for _, item in kept], len(kept)


def _members(
    members: list[tuple[str | int, Any]], offset: int, pointer: str, budget: int
) -> list[tuple[str | int, Any]]:
    """배열 원소나 객체 항목을 ``offset``부터 상한까지 담는다. 첫 항목은 줄여서라도 담는다."""

    kept: list[tuple[str | int, Any]] = []
    used = 2
    for key, item in members[offset:]:
        key_cost = text_cost(_dumps(key)) + 1 if isinstance(key, str) else 0
        cost = key_cost + response_cost(item) + 1
        if used + cost <= budget:
            kept.append((key, item))
            used += cost
            continue
        if not kept:
            item_pointer = pointer + format_pointer((key,))
            kept.append((key, _fit_value(item, item_pointer, max(budget - used - key_cost, 1))))
        break
    return kept


def _fit_value(value: Any, pointer: str, budget: int) -> Any:
    """원소 하나를 상한 안으로 줄인다. 줄일 수 없으면 원소 전체를 표시로 바꾼다."""

    if isinstance(value, dict | list):
        shrunk, _ = _shrink(value, (), budget, base=pointer)
        if response_cost(shrunk) <= budget:
            return shrunk
    elif response_cost(value) <= budget:
        return value
    return _marker(pointer, value)


def _string_chunk(text: str, offset: int, budget: int) -> str:
    """``offset``부터 :func:`text_cost` 상한까지 자른 문자열. 최소 1자는 담는다."""

    # 따옴표·이스케이프 몫으로 1할을 남긴다. 토큰은 ASCII 1자를 1/3로 세려고 3배로 센다.
    allowed = max(int(budget * 0.9), 1)
    max_chars = max(int(allowed * _CHARS_PER_COST), 1)
    token_thirds = allowed * 3
    used = 0
    end = offset
    stop = min(len(text), offset + max_chars)
    while end < stop:
        used += 1 if text[end].isascii() else 3
        if used > token_thirds and end > offset:
            break
        end += 1
    return text[offset:end]


def _marker(pointer: str, value: Any) -> dict[str, Any]:
    marker: dict[str, Any] = {"pointer": pointer, "type": _json_type(value)}
    if isinstance(value, str | list | dict):
        marker["length"] = len(value)
    marker["approx_tokens"] = estimate_tokens(value)
    return {OMITTED_KEY: marker}


def _marker_cost(path: JsonPath, base: str) -> int:
    return _MARKER_BASE_TOKENS + text_cost(base + format_pointer(path))


def _is_marker(value: Any) -> bool:
    return isinstance(value, dict) and len(value) == 1 and OMITTED_KEY in value


def _get(document: Any, path: JsonPath) -> Any:
    for token in path:
        document = document[token]
    return document


def _replace(document: Any, path: JsonPath, replacement: Any) -> Any:
    """``path`` 위치를 바꾼 사본. 경로 위의 컨테이너만 복사해 원본을 보존한다."""

    if not path:
        return replacement
    head, rest = path[0], path[1:]
    copied: Any = dict(document) if isinstance(document, dict) else list(document)
    copied[head] = _replace(document[head], rest, replacement)
    return copied


def _resolve(entry: Mapping[str, Any], path: JsonPath) -> Any:
    value: Any = entry
    for token in path:
        if isinstance(value, Mapping) and isinstance(token, str) and token in value:
            value = value[token]
        elif (
            isinstance(value, list)
            and isinstance(token, str)
            and _INDEX.fullmatch(token)
            and int(token) < len(value)
        ):
            value = value[int(token)]
        else:
            raise KODFCError(
                "INVALID_POINTER: pointer가 가리키는 값이 없습니다. "
                "응답의 kodfc_omitted.pointer 값을 그대로 넘기세요."
            )
    return value


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _data_uri_label(match: re.Match[str]) -> str:
    mime = match.group("mime") or "application/octet-stream"
    return f"[{OMITTED_KEY}: inline data URI {mime}, {len(match.group(0)):,} chars]"


def _dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
