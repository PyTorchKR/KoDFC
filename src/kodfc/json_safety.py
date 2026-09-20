"""외부 JSON 증거에서 비유한 수치를 거부하는 공통 parser 보조 함수."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import NoReturn, cast

type ObjectPairsHook = Callable[[list[tuple[str, object]]], object]


class NonFiniteJSONNumberError(ValueError):
    """JSON 입력에 NaN 또는 무한대 수치가 있을 때 발생한다."""


class DuplicateJSONKeyError(ValueError):
    """한 JSON 객체 안에 같은 키가 두 번 나올 때 발생한다.

    기본 문구에는 키 원문을 넣지 않는다. 사용자가 직접 검증하는 파일처럼 키를 보여도 되는
    호출자만 ``key`` 속성을 읽어 안내한다.
    """

    def __init__(self, key: str) -> None:
        super().__init__("중복 JSON 키가 있습니다.")
        self.key = key


class DocumentDepthError(ValueError):
    """문서 중첩이 허용 깊이를 넘을 때 발생한다."""


def unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """``object_pairs_hook``으로 쓰는 중복 키 거부 hook. 오류에 키 원문을 넣지 않는다."""

    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJSONKeyError(key)
        result[key] = value
    return result


def ensure_document_depth(value: object, *, max_depth: int) -> None:
    """dict·list 중첩이 ``max_depth``를 넘으면 거부한다. YAML anchor 순환에도 끝난다."""

    stack: list[tuple[object, int]] = [(value, 0)]
    seen_containers: set[int] = set()
    while stack:
        current, depth = stack.pop()
        if depth > max_depth:
            raise DocumentDepthError(f"문서 중첩 깊이는 {max_depth}단계를 초과할 수 없습니다.")
        if isinstance(current, dict):
            identity = id(current)
            if identity in seen_containers:
                continue
            seen_containers.add(identity)
            stack.extend((child, depth + 1) for child in current.values())
        elif isinstance(current, list):
            identity = id(current)
            if identity in seen_containers:
                continue
            seen_containers.add(identity)
            stack.extend((child, depth + 1) for child in current)


def iter_jsonl_lines(content: str) -> Iterator[tuple[int, str]]:
    """JSONL 문자열을 LF 또는 CRLF 기준으로만 나눠 ``(1부터의 행 번호, 행)``을 돌려준다.

    ``str.splitlines()``는 U+2028·U+2029·U+0085 같은 문자에서도 행을 나눈다. JSON은 이
    문자들을 문자열 안에 escape 없이 허용하므로 유효한 한 행이 여러 행으로 잘릴 수 있다.
    """

    for line_number, line in enumerate(content.split("\n"), start=1):
        yield line_number, line.removesuffix("\r")


def loads_finite_json(
    content: str | bytes,
    *,
    object_pairs_hook: ObjectPairsHook | None = None,
) -> object:
    """표준 JSON만 해석하고 모든 부동소수점 값이 유한함을 보장한다."""

    instance = json.loads(
        content,
        object_pairs_hook=object_pairs_hook,
        parse_constant=_reject_non_finite_constant,
        parse_float=_parse_finite_float,
    )
    ensure_finite_numbers(instance)
    return cast(object, instance)


def ensure_finite_numbers(value: object) -> None:
    """JSON/YAML 문서 안의 비유한 float를 순환 안전하게 거부한다."""

    stack: list[object] = [value]
    seen_containers: set[int] = set()
    while stack:
        current = stack.pop()
        if isinstance(current, float) and not math.isfinite(current):
            raise NonFiniteJSONNumberError("NaN 또는 Infinity 수치는 허용되지 않습니다.")
        if isinstance(current, Mapping):
            identity = id(current)
            if identity in seen_containers:
                continue
            seen_containers.add(identity)
            stack.extend(current.keys())
            stack.extend(current.values())
        elif isinstance(current, Sequence) and not isinstance(current, (str, bytes, bytearray)):
            identity = id(current)
            if identity in seen_containers:
                continue
            seen_containers.add(identity)
            stack.extend(current)


def _reject_non_finite_constant(value: str) -> NoReturn:
    raise NonFiniteJSONNumberError(f"비표준 JSON 수치 {value!r}는 허용되지 않습니다.")


def _parse_finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise NonFiniteJSONNumberError("JSON 부동소수점 값은 유한해야 합니다.")
    return parsed
