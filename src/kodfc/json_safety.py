"""외부 JSON 증거에서 비유한 수치를 거부하는 공통 parser 보조 함수."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping, Sequence
from typing import NoReturn, cast

type ObjectPairsHook = Callable[[list[tuple[str, object]]], object]


class NonFiniteJSONNumberError(ValueError):
    """JSON 입력에 NaN 또는 무한대 수치가 있을 때 발생한다."""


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
