from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from kodfc.validation import parse_and_validate_profile_content

FIXTURE = Path(__file__).parent / "fixtures" / "profile-report-v0.1-legacy.json"


def _profile_document() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(FIXTURE.read_text(encoding="utf-8")))


def _exceed_declared_limit(document: dict[str, Any], limit: str) -> None:
    limits = cast(dict[str, int], document["limits"])
    files = cast(list[dict[str, Any]], document["files"])
    if limit == "max_files":
        second_file = deepcopy(files[0])
        second_file["path"] = "second.csv"
        files.append(second_file)
        document["file_count"] = 2
        document["total_size_bytes"] = cast(int, document["total_size_bytes"]) * 2
        document["record_count"] = cast(int, document["record_count"]) * 2
        duplicate = cast(dict[str, Any], document["duplicate_signal"])
        duplicate["unique_record_count"] = 4
        duplicate["duplicate_record_count"] = 2
        duplicate["duplicate_ratio"] = 1 / 3
        limits[limit] = 1
    elif limit == "max_total_bytes":
        limits[limit] = cast(int, document["total_size_bytes"]) - 1
    elif limit == "max_file_bytes":
        limits[limit] = cast(int, files[0]["size_bytes"]) - 1
    elif limit == "max_records":
        limits[limit] = cast(int, document["record_count"]) - 1
    else:  # pragma: no cover - 테스트 자체의 잘못된 매개변수를 즉시 드러낸다.
        raise AssertionError(f"지원하지 않는 테스트 한도: {limit}")


@pytest.mark.parametrize(
    ("limit", "expected_location"),
    [
        ("max_files", "file_count"),
        ("max_total_bytes", "total_size_bytes"),
        ("max_file_bytes", "files.0.size_bytes"),
        ("max_records", "record_count"),
    ],
)
def test_profile_report_rejects_aggregate_beyond_declared_limit_without_secret_disclosure(
    limit: str,
    expected_location: str,
) -> None:
    document = _profile_document()
    secret = "RAW-SECRET-MUST-NOT-LEAK"
    document["warnings"] = [secret]
    _exceed_declared_limit(document, limit)

    _instance, report = parse_and_validate_profile_content(
        json.dumps(document, ensure_ascii=False),
        suffix=".json",
    )

    assert not report.is_valid
    assert any(
        issue.location == expected_location and limit in issue.message for issue in report.issues
    )
    assert all(secret not in issue.location for issue in report.issues)
    assert all(secret not in issue.message for issue in report.issues)
