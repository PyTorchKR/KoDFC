"""스키마와 의미 검증이 공유하는 timezone 필수 RFC 3339 parser."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Final

RFC3339_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"[Tt]"
    r"(?P<time>[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?)"
    r"(?P<offset>[Zz]|[+-][0-9]{2}:[0-9]{2})$"
)


def parse_rfc3339(value: object) -> datetime | None:
    """timezone을 포함한 RFC 3339 문자열을 예외 없이 해석한다.

    JSON Schema format checker가 허용하는 소문자 ``t``/``z``도 정규화한다. timezone이
    없거나 실제 달력·시각·offset 값이 잘못된 입력은 ``None``을 반환한다.
    """

    if not isinstance(value, str):
        return None
    match = RFC3339_PATTERN.fullmatch(value)
    if match is None:
        return None
    offset = match.group("offset")
    normalized_offset = "+00:00" if offset in {"Z", "z"} else offset
    normalized = f"{match.group('date')}T{match.group('time')}{normalized_offset}"
    try:
        parsed = datetime.fromisoformat(normalized)
        if parsed.utcoffset() is None:
            return None
        return parsed
    except ValueError:
        return None
