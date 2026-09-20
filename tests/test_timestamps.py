from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from kodfc.timestamps import instant_follows_date, instant_precedes_date, parse_rfc3339


@pytest.mark.parametrize(
    ("value", "offset"),
    [
        ("2026-08-01T09:00:00Z", timedelta(0)),
        ("2026-08-01t09:00:00z", timedelta(0)),
        ("2026-08-01T09:00:00.123456+09:00", timedelta(hours=9)),
        ("2026-08-01t09:00:00-05:30", -timedelta(hours=5, minutes=30)),
    ],
)
def test_parse_rfc3339_accepts_schema_compatible_timezone_values(
    value: str,
    offset: timedelta,
) -> None:
    parsed = parse_rfc3339(value)

    assert parsed is not None
    assert parsed.utcoffset() == offset


@pytest.mark.parametrize(
    "value",
    [
        None,
        1,
        "2026-08-01T09:00:00",
        "2026-08-01 09:00:00+09:00",
        "2026-13-01T09:00:00Z",
        "2026-08-01T25:00:00Z",
        "2026-08-01T09:00:00+25:00",
    ],
)
def test_parse_rfc3339_rejects_invalid_or_timezone_free_values_without_raising(
    value: object,
) -> None:
    assert parse_rfc3339(value) is None


def _instant(value: str) -> datetime:
    parsed = parse_rfc3339(value)
    assert parsed is not None
    return parsed


def test_same_instant_written_in_utc_and_kst_is_not_before_the_kst_date() -> None:
    # 2026-07-31T15:30Z와 2026-08-01T00:30+09:00은 같은 순간이다.
    day = date(2026, 8, 1)

    assert not instant_precedes_date(_instant("2026-07-31T15:30:00Z"), day)
    assert not instant_precedes_date(_instant("2026-08-01T00:30:00+09:00"), day)


def test_instant_is_compared_by_its_kst_calendar_date() -> None:
    day = date(2026, 8, 1)

    # KST로 7월 31일 19시는 8월 1일 snapshot보다 앞선다.
    assert instant_precedes_date(_instant("2026-07-31T10:00:00Z"), day)
    assert not instant_precedes_date(_instant("2026-08-02T00:00:00Z"), day)
    # KST로 8월 2일 00시 30분은 8월 1일 검토일보다 뒤다.
    assert instant_follows_date(_instant("2026-08-01T15:30:00Z"), day)
    assert not instant_follows_date(_instant("2026-08-01T23:59:59+09:00"), day)
    assert not instant_follows_date(_instant("2026-08-01T14:59:59Z"), day)
