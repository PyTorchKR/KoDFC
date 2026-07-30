from __future__ import annotations

from pathlib import Path

from kodfc.catalog import load_catalog, search_catalog

FIXTURES = Path(__file__).parent / "fixtures"


def test_load_and_search_catalog() -> None:
    entries = load_catalog(FIXTURES / "catalog-valid.jsonl")

    assert len(entries) == 1
    assert search_catalog(entries, query="한국어") == entries
    assert search_catalog(entries, source="community") == entries
    assert search_catalog(entries, modality="text", task="retrieval", language="ko") == entries
    assert search_catalog(entries, modality="image") == []
