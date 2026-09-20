from __future__ import annotations

import json
from pathlib import Path

import pytest

from kodfc.catalog import load_catalog, search_catalog
from kodfc.cli import main
from kodfc.collector_workflow import serialize_catalog_jsonl
from kodfc.errors import KODFCError
from kodfc.validation import parse_and_validate_catalog_content, validate_catalog_file

FIXTURES = Path(__file__).parent / "fixtures"


def test_load_and_search_catalog() -> None:
    entries = load_catalog(FIXTURES / "catalog-valid.jsonl")

    assert len(entries) == 1
    assert search_catalog(entries, query="한국어") == entries
    assert search_catalog(entries, source="community") == entries
    assert search_catalog(entries, modality="text", task="retrieval", language="ko") == entries
    assert search_catalog(entries, modality="image") == []


def _entry_with_description(description: str) -> dict[str, object]:
    line = (FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8").splitlines()[0]
    entry = json.loads(line)
    entry["description"] = {"ko": description}
    return entry


def test_unicode_line_separator_inside_string_stays_on_one_jsonl_line(tmp_path: Path) -> None:
    entry = _entry_with_description("앞\u2028뒤\u2029끝")
    raw = tmp_path / "raw.jsonl"
    raw.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")

    report = validate_catalog_file(raw)
    assert report.is_valid
    assert report.checked_items == 1
    assert load_catalog(raw)[0]["description"] == {"ko": "앞\u2028뒤\u2029끝"}


def test_serialized_catalog_escapes_line_separators_and_round_trips() -> None:
    entry = _entry_with_description("앞\u2028뒤\u2029끝")

    serialized = serialize_catalog_jsonl([entry])

    assert "\u2028" not in serialized and "\u2029" not in serialized
    assert len(serialized.splitlines()) == 1
    entries, report = parse_and_validate_catalog_content(serialized)
    assert report.is_valid
    assert entries[0]["description"] == {"ko": "앞\u2028뒤\u2029끝"}


def test_non_utf8_catalog_is_reported_without_traceback(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = (FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8")
    cp949 = tmp_path / "cp949.jsonl"
    cp949.write_bytes(source.encode("cp949"))

    report = validate_catalog_file(cp949)
    assert not report.is_valid
    assert "UTF-8" in report.issues[0].message
    with pytest.raises(KODFCError, match="UTF-8"):
        load_catalog(cp949)

    assert main(["catalog", "validate", str(cp949)]) == 1
    assert main(["catalog", "search", str(cp949)]) == 2
    output = capsys.readouterr()
    assert "Traceback" not in output.out + output.err
