from __future__ import annotations

from datetime import timedelta

import pytest

from kodfc.timestamps import parse_rfc3339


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
