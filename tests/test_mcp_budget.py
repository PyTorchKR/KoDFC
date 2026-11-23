"""MCP 응답 크기 상한과 provider_metadata 나눠 보기를 검증한다."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from kodfc.errors import KODFCError
from kodfc.mcp_budget import (
    OMITTED_KEY,
    RESPONSE_CHAR_BUDGET,
    RESPONSE_TOKEN_BUDGET,
    dataset_part,
    estimate_tokens,
    fit_entry,
    format_pointer,
    parse_pointer,
    response_cost,
    text_cost,
    text_tokens,
)
from kodfc.mcp_contract import MCP_CONTRACT_VERSION, parse_tool_error, search_page
from kodfc.mcp_server import create_mcp_server
from kodfc.migration import migrate_catalog_entry
from kodfc.repository import RepositoryConfig

FIXTURES = Path(__file__).parent / "fixtures"
LARGE_ID = "example-large-metadata"
DATA_URI = "data:image/png;base64," + "iVBORw0KGgo" * 4000


def _catalog_entry(dataset_id: str, provider_metadata: dict[str, Any]) -> dict[str, Any]:
    """fixture 항목을 0.2.0 inventory로 바꾸고 ``provider_metadata``를 붙인다."""

    line = (FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8").splitlines()[0]
    entry, _ = migrate_catalog_entry(json.loads(line), tier="inventory")
    entry["dataset_id"] = dataset_id
    entry.pop("card_path", None)
    entry["source"]["source_dataset_id"] = dataset_id.upper()
    entry["source"]["dataset_url"] = f"https://example.com/datasets/{dataset_id}"
    entry["provider_metadata"] = provider_metadata
    return entry


def _large_entry() -> dict[str, Any]:
    """합성 코드북·인라인 이미지로 상한을 넘기는 0.2.0 inventory 항목."""

    return _catalog_entry(
        LARGE_ID,
        {
            "title": "합성 코드북",
            "figure": f"구성도 ![그림]({DATA_URI}) 설명",
            "codebook": {
                "title": "합성 코드표",
                "sheets": [
                    {
                        "name": f"시트{sheet}",
                        "rows": [
                            [f"코드{sheet}-{row}", "합성 항목 설명 " * 4] for row in range(400)
                        ],
                    }
                    for sheet in range(4)
                ],
            },
            "long_text": "가나다라마바사 아자차카타파하 " * 2500,
            "a/b~c": {"key": "값"},
            "flags": {"version": 2, "public": True, "deprecated": None},
        },
    )


def _medium_entry(dataset_id: str) -> dict[str, Any]:
    """줄이면 상한의 절반을 조금 넘는 항목. 두 개가 한 페이지에 들어가지 않는다."""

    return _catalog_entry(
        dataset_id,
        {"summary": "요약 " * 4500, "table": [["행", "가" * 40] for _ in range(1000)]},
    )


def _markers(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        if set(value) == {OMITTED_KEY}:
            return [value[OMITTED_KEY]]
        return [marker for item in value.values() for marker in _markers(item)]
    if isinstance(value, list):
        return [marker for item in value for marker in _markers(item)]
    return []


def _resolve(document: Any, pointer: str) -> Any:
    for token in parse_pointer(pointer):
        document = document[int(token)] if isinstance(document, list) else document[token]
    return document


def test_token_estimate_counts_ascii_and_other_characters() -> None:
    assert text_tokens("") == 0
    assert text_tokens("abc") == 1
    assert text_tokens("abcd") == 2
    assert text_tokens("가나") == 2
    assert text_tokens("abc가") == 2
    assert estimate_tokens({"a": "가"}) == text_tokens('{"a":"가"}')
    # 글자 수 상한도 함께 지키도록 ASCII 문자열은 글자 수 / 2.5로 센다.
    assert text_cost("a" * 30) == 12
    assert text_cost("가" * 30) == 30
    assert response_cost({"a": "가"}) == text_cost('{"a":"가"}')


def test_ascii_heavy_entry_is_limited_by_characters() -> None:
    entry = {"dataset_id": "x", "provider_metadata": {"spec": "field_name=value;" * 2800}}
    rendered = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    assert estimate_tokens(entry) <= RESPONSE_TOKEN_BUDGET < response_cost(entry)
    assert len(rendered) > RESPONSE_CHAR_BUDGET
    fitted = fit_entry(entry)
    assert (
        len(json.dumps(fitted, ensure_ascii=False, separators=(",", ":"))) <= RESPONSE_CHAR_BUDGET
    )
    part = dataset_part(entry, contract_version="0.2.0", pointer="/provider_metadata/spec")
    assert len(json.dumps(part, ensure_ascii=False, separators=(",", ":"))) <= RESPONSE_CHAR_BUDGET
    assert part["next_offset"] is not None


def test_small_entry_is_returned_unchanged() -> None:
    entry = {"dataset_id": "x", "license": {"name": "y"}, "provider_metadata": {"k": "v"}}
    fitted = fit_entry(entry)
    assert fitted == entry
    assert fitted is not entry


def test_fit_entry_only_shrinks_provider_metadata() -> None:
    entry = _large_entry()
    original = copy.deepcopy(entry)
    assert response_cost(entry) > RESPONSE_TOKEN_BUDGET

    fitted = fit_entry(entry)

    assert entry == original
    assert response_cost(fitted) <= RESPONSE_TOKEN_BUDGET
    assert {key: value for key, value in fitted.items() if key != "provider_metadata"} == {
        key: value for key, value in entry.items() if key != "provider_metadata"
    }
    metadata = fitted["provider_metadata"]
    assert metadata["title"] == "합성 코드북"
    assert metadata["figure"].startswith("구성도 ![그림]([kodfc_omitted: inline data URI image/png")
    assert "iVBORw0KGgo" not in json.dumps(fitted)
    markers = _markers(metadata)
    assert markers
    for marker in markers:
        assert marker["pointer"].startswith("/provider_metadata/")
        omitted = _resolve(entry, marker["pointer"])
        assert marker["length"] == len(omitted)
        assert marker["type"] in {"array", "object", "string"}


def test_fit_entry_without_provider_metadata_is_not_changed() -> None:
    entry = {"dataset_id": "x", "description": {"ko": "가" * (RESPONSE_TOKEN_BUDGET + 10)}}
    assert fit_entry(entry) == entry


def test_fit_entry_replaces_whole_metadata_when_no_part_is_large() -> None:
    entry = {"dataset_id": "x", "provider_metadata": {f"k{i}": "가" * 100 for i in range(150)}}
    fitted = fit_entry(entry, budget=2_000)
    assert fitted["provider_metadata"] == {
        OMITTED_KEY: {
            "pointer": "/provider_metadata",
            "type": "object",
            "length": 150,
            "approx_tokens": estimate_tokens(entry["provider_metadata"]),
        }
    }


def test_overview_keeps_small_siblings_of_large_values() -> None:
    entry = _large_entry()
    part = dataset_part(
        entry, contract_version="0.2.0", pointer="/provider_metadata/codebook/sheets"
    )
    assert part["type"] == "array" and part["total"] == 4
    assert part["next_offset"] is None and part["has_more"] is False
    assert [sheet["name"] for sheet in part["value"]] == ["시트0", "시트1", "시트2", "시트3"]
    pointers = [marker["pointer"] for marker in _markers(part["value"])]
    assert pointers
    assert set(pointers) <= {
        f"/provider_metadata/codebook/sheets/{sheet}/rows" for sheet in range(4)
    }
    assert response_cost(part) <= RESPONSE_TOKEN_BUDGET


@pytest.mark.parametrize(
    "pointer",
    [
        "/provider_metadata/codebook/sheets/0/rows",
        "/provider_metadata/long_text",
    ],
)
def test_pages_follow_next_offset_and_cover_the_whole_value(pointer: str) -> None:
    entry = _large_entry()
    expected = _resolve(entry, pointer)
    collected: Any = type(expected)()
    offset: int | None = 0
    pages = 0
    while offset is not None:
        part = dataset_part(
            entry, contract_version="0.2.0", pointer=pointer, offset=offset, budget=4_000
        )
        assert response_cost(part) <= 4_000
        assert part["offset"] == offset and part["total"] == len(expected)
        collected += part["value"]
        offset = part["next_offset"]
        assert part["has_more"] is (offset is not None)
        pages += 1
    assert collected == expected
    assert pages > 1


def test_object_pages_by_key_when_overview_does_not_fit() -> None:
    entry = {"dataset_id": "x", "provider_metadata": {f"key{i}": "값" * 20 for i in range(600)}}
    collected: dict[str, Any] = {}
    offset: int | None = 0
    while offset is not None:
        part = dataset_part(
            entry,
            contract_version="0.2.0",
            pointer="/provider_metadata",
            offset=offset,
            budget=3_000,
        )
        assert response_cost(part) <= 3_000
        collected |= part["value"]
        offset = part["next_offset"]
    assert collected == entry["provider_metadata"]


def test_paging_shrinks_an_oversized_first_member() -> None:
    rows = [{"name": f"행{index}", "cells": ["가" * 50] * 40} for index in range(30)]
    entry = {"dataset_id": "x", "provider_metadata": {"rows": rows}}
    # 개요에는 생략 표시가 20개를 넘게 필요하므로 원소 단위로 나눈다.
    part = dataset_part(
        entry, contract_version="0.2.0", pointer="/provider_metadata/rows", budget=1_000
    )
    assert part["value"] == [
        {
            "name": "행0",
            "cells": {
                OMITTED_KEY: {
                    "pointer": "/provider_metadata/rows/0/cells",
                    "type": "array",
                    "length": 40,
                    "approx_tokens": estimate_tokens(["가" * 50] * 40),
                }
            },
        }
    ]
    assert part["next_offset"] == 1 and part["total"] == 30
    second = dataset_part(
        entry, contract_version="0.2.0", pointer="/provider_metadata/rows", offset=1, budget=1_000
    )
    assert second["value"][0]["name"] == "행1" and second["next_offset"] == 2


def test_paging_marks_an_oversized_string_member() -> None:
    entry = {"dataset_id": "x", "provider_metadata": {"pages": ["가" * 3000] * 30}}
    part = dataset_part(
        entry, contract_version="0.2.0", pointer="/provider_metadata/pages", budget=1_000
    )
    assert part["value"] == [
        {
            OMITTED_KEY: {
                "pointer": "/provider_metadata/pages/0",
                "type": "string",
                "length": 3000,
                "approx_tokens": estimate_tokens("가" * 3000),
            }
        }
    ]
    assert part["next_offset"] == 1


def test_part_reports_json_types() -> None:
    entry = _large_entry()
    types = {
        name: dataset_part(
            entry, contract_version="0.2.0", pointer=f"/provider_metadata/flags/{name}"
        )["type"]
        for name in ("version", "public", "deprecated")
    }
    assert types == {"version": "number", "public": "boolean", "deprecated": "null"}


def test_scalar_part_and_pointer_escaping() -> None:
    entry = _large_entry()
    assert parse_pointer("/provider_metadata/a~1b~0c/key") == ("provider_metadata", "a/b~c", "key")
    assert format_pointer(("provider_metadata", "a/b~c", "key")) == (
        "/provider_metadata/a~1b~0c/key"
    )
    part = dataset_part(entry, contract_version="0.2.0", pointer="/provider_metadata/a~1b~0c/key")
    assert part["type"] == "string"
    assert part["value"] == "값" and part["total"] == 1
    assert part["dataset_id"] == LARGE_ID
    title = dataset_part(entry, contract_version="0.2.0", pointer="/provider_metadata/title")
    assert title["value"] == "합성 코드북"
    figure = dataset_part(entry, contract_version="0.2.0", pointer="/provider_metadata/figure")
    assert "iVBORw0KGgo" not in figure["value"]


@pytest.mark.parametrize(
    ("pointer", "offset", "code"),
    [
        ("provider_metadata", 0, "INVALID_POINTER"),
        ("", 0, "INVALID_POINTER"),
        ("/license", 0, "INVALID_POINTER"),
        ("/", 0, "INVALID_POINTER"),
        ("/provider_metadata/missing", 0, "INVALID_POINTER"),
        ("/provider_metadata/codebook/sheets/01", 0, "INVALID_POINTER"),
        ("/provider_metadata/codebook/sheets/9", 0, "INVALID_POINTER"),
        ("/provider_metadata/codebook/sheets/-", 0, "INVALID_POINTER"),
        ("/provider_metadata/bad~2escape", 0, "INVALID_POINTER"),
        ("/provider_metadata" + "/x" * 70, 0, "INVALID_POINTER"),
        ("/provider_metadata/codebook/sheets", 4, "INVALID_OFFSET"),
        ("/provider_metadata/codebook/sheets", -1, "INVALID_OFFSET"),
        ("/provider_metadata/a~1b~0c/key", 1, "INVALID_OFFSET"),
    ],
)
def test_invalid_pointer_and_offset(pointer: str, offset: int, code: str) -> None:
    with pytest.raises(KODFCError) as captured:
        dataset_part(_large_entry(), contract_version="0.2.0", pointer=pointer, offset=offset)
    assert captured.value.code == code


def test_scalar_offset_is_rejected() -> None:
    entry = {"dataset_id": "x", "provider_metadata": {"count": 3}}
    assert (
        dataset_part(entry, contract_version="0.2.0", pointer="/provider_metadata/count")["value"]
        == 3
    )
    with pytest.raises(KODFCError, match="INVALID_OFFSET"):
        dataset_part(entry, contract_version="0.2.0", pointer="/provider_metadata/count", offset=1)


def test_search_page_stops_at_budget_and_fits_full_items() -> None:
    small = {"dataset_id": "small", "name": {"ko": "작은 항목"}}
    first, second = _medium_entry("medium-a"), _medium_entry("medium-b")
    result = {"items": [small, first, second], "total": 10, "offset": 4, "limit": 3}

    full = search_page(result, view="full")
    assert [item["dataset_id"] for item in full["items"]] == ["small", "medium-a"]
    assert full["size_limited"] is True
    assert full["next_offset"] == 6 and full["has_more"] is True
    assert response_cost(full) <= RESPONSE_TOKEN_BUDGET
    fitted = full["items"][1]
    assert fitted["license"] == first["license"]
    assert fitted["provider_metadata"]["summary"] == first["provider_metadata"]["summary"]
    assert _markers(fitted["provider_metadata"])[0]["pointer"] == "/provider_metadata/table"

    summary = search_page(result, view="summary", budget=400)
    assert [item["dataset_id"] for item in summary["items"]] == ["small", "medium-a"]
    assert summary["size_limited"] is True and summary["next_offset"] == 6
    assert response_cost(summary) <= 400


def _add_entries(repository_root: Path, *entries: dict[str, Any]) -> None:
    catalog = repository_root / "catalog" / "datasets.jsonl"
    with catalog.open("a", encoding="utf-8") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _error_code(result: Any) -> str | None:
    payload = parse_tool_error(" ".join(getattr(item, "text", "") for item in result.content))
    return payload["code"] if payload else None


def test_mcp_get_dataset_fits_large_entries_and_follows_pointers(repository_root: Path) -> None:
    entry = _large_entry()
    _add_entries(repository_root, entry)

    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            properties = tools["get_dataset"].input_schema["properties"]
            assert properties["pointer"]["pattern"] == "^/provider_metadata(/.*)?$"
            assert properties["offset"]["minimum"] == 0
            assert OMITTED_KEY in (tools["get_dataset"].description or "")

            detail = await client.call_tool("get_dataset", {"dataset_id": LARGE_ID})
            assert not detail.is_error and detail.structured_content is not None
            fitted = detail.structured_content
            assert response_cost(fitted) <= RESPONSE_TOKEN_BUDGET
            assert fitted["license"] == entry["license"]
            assert fitted["access"] == entry["access"]
            markers = _markers(fitted["provider_metadata"])
            assert markers

            part = await client.call_tool(
                "get_dataset", {"dataset_id": LARGE_ID, "pointer": markers[0]["pointer"]}
            )
            assert not part.is_error and part.structured_content is not None
            assert part.structured_content["contract_version"] == MCP_CONTRACT_VERSION
            assert part.structured_content["pointer"] == markers[0]["pointer"]
            assert response_cost(part.structured_content) <= RESPONSE_TOKEN_BUDGET

            small = await client.call_tool("get_dataset", {"dataset_id": "example-korean-text"})
            assert small.structured_content is not None
            assert "provider_metadata" not in small.structured_content

            for arguments, code in [
                ({"pointer": "/license"}, "INVALID_POINTER"),
                ({"pointer": "/provider_metadata/missing"}, "INVALID_POINTER"),
                ({"offset": 1}, "INVALID_OFFSET"),
            ]:
                result = await client.call_tool(
                    "get_dataset", {"dataset_id": LARGE_ID, **arguments}
                )
                assert result.is_error and _error_code(result) == code

            resource = await client.read_resource(f"kodfc://datasets/{LARGE_ID}")
            assert json.loads(resource.contents[0].text) == fitted

    asyncio.run(scenario())


def test_mcp_full_search_pages_stay_within_budget(repository_root: Path) -> None:
    _add_entries(repository_root, _medium_entry("medium-a"), _medium_entry("medium-b"))

    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            seen: list[str] = []
            offset: int | None = 0
            while offset is not None:
                result = await client.call_tool(
                    "search_datasets", {"view": "full", "limit": 10, "offset": offset}
                )
                page = result.structured_content
                assert page is not None
                assert response_cost(page) <= RESPONSE_TOKEN_BUDGET
                assert page["size_limited"] is (page["next_offset"] is not None)
                seen += [item["dataset_id"] for item in page["items"]]
                offset = page["next_offset"]
            assert seen == ["example-korean-text", "medium-a", "medium-b"]

            summary = await client.call_tool("search_datasets", {})
            assert summary.structured_content is not None
            assert summary.structured_content["size_limited"] is False
            assert summary.structured_content["total"] == 3

    asyncio.run(scenario())


def test_mcp_schema_resources_name_latest_version(repository_root: Path) -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            resources = {
                str(resource.uri): resource
                for resource in (await client.list_resources()).resources
            }
            assert "v0.2.0" in (resources["kodfc://schemas/catalog"].description or "")
            assert "v0.2.0" in (resources["kodfc://schemas/fitness-card"].description or "")
            assert "v0.1.0" in (resources["kodfc://schemas/profile-report"].description or "")

    asyncio.run(scenario())
