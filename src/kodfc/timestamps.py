"""스키마와 의미 검증이 공유하는 timezone 필수 RFC 3339 parser."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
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


# 달력 날짜만 기록된 값(snapshot 날짜, 검토일 등)은 프로젝트 기준 시간대인 KST의 날짜로 해석한다.
# timestamp는 어떤 offset으로 적혔든 KST로 옮긴 뒤 그 날짜와 비교한다.
PROJECT_TIMEZONE: Final = timezone(timedelta(hours=9), name="KST")


def instant_precedes_date(instant: datetime, day: date) -> bool:
    """``instant``의 KST 날짜가 ``day``보다 앞서는지 반환한다.

    timestamp 문자열의 앞 10자를 날짜로 잘라 비교하면 같은 순간을 UTC와 KST로 적은 기록의
    선후가 뒤바뀐다. 이 함수는 실제 시각을 기준 시간대로 옮겨 비교한다.
    """

    return instant.astimezone(PROJECT_TIMEZONE).date() < day


def instant_follows_date(instant: datetime, day: date) -> bool:
    """``instant``의 KST 날짜가 ``day``보다 뒤인지 반환한다."""

    return instant.astimezone(PROJECT_TIMEZONE).date() > day
