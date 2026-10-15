"""읽기 전용 MCP 응답·오류 계약 v0.2를 검증한다."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from kodfc.errors import KODFCError
from kodfc.mcp_contract import (
    MCP_CONTRACT_VERSION,
    SUMMARY_FIELDS,
    local_input_template,
    parse_tool_error,
    search_page,
    summarize_entry,
    tool_error_text,
)
from kodfc.mcp_server import create_mcp_server
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.schema_store import available_schemas


def _text(content: list[Any]) -> str:
    return " ".join(getattr(item, "text", "") for item in content)


def test_tool_schemas_describe_inputs_and_outputs(repository_root: Path) -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=repository_root))
    taxonomy = service.get_taxonomy()

    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root, max_results=7)
        async with Client(create_mcp_server(config)) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert len(tools) == 6
            assert all(
                tool.annotations and tool.annotations.read_only_hint for tool in tools.values()
            )
            for tool in tools.values():
                for name, prop in tool.input_schema.get("properties", {}).items():
                    assert prop.get("description"), (tool.name, name)

            search = tools["search_datasets"].input_schema["properties"]
            assert search["view"]["enum"] == ["summary", "full"]
            assert search["view"]["default"] == "summary"
            assert search["limit"]["maximum"] == 7
            assert set(search["source"]["enum"]) == {
                *(source["id"] for source in taxonomy["sources"]["sources"]),
                None,
            }
            assert set(search["modality"]["enum"]) == {*taxonomy["taxonomy"]["modalities"], None}
            assert "unknown" in search["access_type"]["enum"]
            assert tools["get_schema"].input_schema["properties"]["name"]["enum"] == list(
                available_schemas()
            )
            assert "kodfc schema list" not in (tools["get_schema"].description or "")
            assert tools["get_dataset"].input_schema["properties"]["dataset_id"]["pattern"]

            page_schema = tools["search_datasets"].output_schema
            assert page_schema is not None
            assert {"contract_version", "next_offset", "has_more", "items"} <= set(
                page_schema["required"]
            )
            status_schema = tools["get_catalog_status"].output_schema
            assert status_schema is not None
            assert "contract_version" in status_schema["properties"]

    asyncio.run(scenario())


def test_summary_view_pagination_and_full_view(repository_root: Path) -> None:
    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root)
        async with Client(create_mcp_server(config)) as client:
            first = await client.call_tool("search_datasets", {"limit": 1})
            assert not first.is_error and first.structured_content is not None
            page = first.structured_content
            assert page["contract_version"] == MCP_CONTRACT_VERSION
            assert page["view"] == "summary"
            assert tuple(page["items"][0]) == SUMMARY_FIELDS

            collected: list[str] = []
            offset: int | None = 0
            while offset is not None:
                result = await client.call_tool("search_datasets", {"limit": 1, "offset": offset})
                assert result.structured_content is not None
                current = result.structured_content
                collected += [item["dataset_id"] for item in current["items"]]
                assert current["has_more"] is (current["next_offset"] is not None)
                offset = current["next_offset"]
            assert len(collected) == page["total"] == len(set(collected))

            dataset_id = collected[0]
            full = await client.call_tool(
                "search_datasets", {"query": dataset_id, "view": "full", "limit": 1}
            )
            detail = await client.call_tool("get_dataset", {"dataset_id": dataset_id})
            assert full.structured_content is not None and detail.structured_content is not None
            assert full.structured_content["items"][0] == detail.structured_content
            summary = summarize_entry(detail.structured_content)
            assert summary["has_card"] is isinstance(
                detail.structured_content.get("card_path"), str
            )

            status = await client.call_tool("get_catalog_status")
            assert status.structured_content is not None
            assert status.structured_content["contract_version"] == MCP_CONTRACT_VERSION

    asyncio.run(scenario())


def test_tool_errors_are_machine_readable_and_path_free(repository_root: Path) -> None:
    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root, max_results=5)
        async with Client(create_mcp_server(config)) as client:
            cases = {
                "DATASET_NOT_FOUND": ("get_dataset", {"dataset_id": "absent-dataset"}),
                "INVALID_DATASET_ID": ("get_dataset", {"dataset_id": "../../secret"}),
                "INVALID_LIMIT": ("search_datasets", {"limit": 6}),
                "INVALID_OFFSET": ("search_datasets", {"offset": -1}),
                "INVALID_FILTER": ("search_datasets", {"modality": "smell"}),
                "SCHEMA_NOT_FOUND": ("get_schema", {"name": "secret"}),
            }
            for code, (tool, arguments) in cases.items():
                result = await client.call_tool(tool, arguments)
                assert result.is_error, code
                text = _text(result.content)
                assert str(repository_root) not in text
                error = parse_tool_error(text)
                assert error is not None, text
                assert error["code"] == code
                assert error["retryable"] is False
                assert error["next_action"]
                assert not error["message"].startswith(code)
            invalid = await client.call_tool("search_datasets", {"task": "telepathy"})
            filter_error = parse_tool_error(_text(invalid.content))
            assert filter_error is not None
            assert "retrieval" in filter_error["message"]

    asyncio.run(scenario())


def test_empty_filters_mean_no_filter(repository_root: Path) -> None:
    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root)
        async with Client(create_mcp_server(config)) as client:
            plain = await client.call_tool("search_datasets", {})
            empty = await client.call_tool(
                "search_datasets", {"source": "", "modality": None, "access_type": ""}
            )
            assert plain.structured_content == empty.structured_content

    asyncio.run(scenario())


def test_error_code_split_and_parser_edges() -> None:
    error = KODFCError("INVALID_LIMIT: limit은 1 이상 5 이하여야 합니다.")
    assert error.code == "INVALID_LIMIT"
    assert error.detail == "limit은 1 이상 5 이하여야 합니다."
    legacy = KODFCError("카탈로그를 읽을 수 없습니다: 경로")
    assert legacy.code is None and legacy.detail == str(legacy)
    assert parse_tool_error(tool_error_text(legacy)) == {
        "code": "KODFC_ERROR",
        "message": str(legacy),
        "retryable": False,
        "next_action": None,
    }
    prefixed = "Error executing tool x: " + tool_error_text(error)
    parsed = parse_tool_error(prefixed)
    assert parsed is not None and parsed["code"] == "INVALID_LIMIT"
    for text in ["", "plain text", "{not json", '{"error": "x"}', '[{"error": {}}]']:
        assert parse_tool_error(text) is None


@pytest.mark.parametrize(
    ("offset", "returned", "total", "expected"),
    [(0, 2, 5, 2), (3, 2, 5, None), (10, 0, 5, None), (0, 0, 0, None)],
)
def test_search_page_next_offset(
    offset: int, returned: int, total: int, expected: int | None
) -> None:
    items = [{"dataset_id": f"item-{index}"} for index in range(returned)]
    page = search_page({"items": items, "total": total, "offset": offset, "limit": 2}, view="full")
    assert page["next_offset"] == expected
    assert page["has_more"] is (expected is not None)
    assert page["items"] == items


def test_summary_never_invents_values() -> None:
    summary = summarize_entry({"dataset_id": "minimal-entry", "name": {"ko": "최소", "x": 1}})
    assert summary == {
        "dataset_id": "minimal-entry",
        "name": {"ko": "최소"},
        "source": {"id": None, "name": None, "provider": None},
        "status": None,
        "tier": None,
        "access_type": None,
        "license_name": None,
        "domains": [],
        "modalities": [],
        "tasks": [],
        "languages": [],
        "updated_at": None,
        "has_card": False,
    }


def test_domain_status_and_card_filters_over_mcp(repository_root: Path) -> None:
    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root)
        async with Client(create_mcp_server(config)) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            properties = tools["search_datasets"].input_schema["properties"]
            assert "korean_language" in properties["domain"]["enum"]
            assert set(properties["status"]["enum"]) == {
                "draft",
                "indexed",
                "reviewed",
                "deprecated",
                None,
            }
            everything = await client.call_tool("search_datasets", {})
            with_card = await client.call_tool("search_datasets", {"has_card": True})
            without_card = await client.call_tool("search_datasets", {"has_card": False})
            assert everything.structured_content is not None
            assert with_card.structured_content is not None
            assert without_card.structured_content is not None
            assert all(item["has_card"] for item in with_card.structured_content["items"])
            assert not any(item["has_card"] for item in without_card.structured_content["items"])
            assert (
                with_card.structured_content["total"] + without_card.structured_content["total"]
                == everything.structured_content["total"]
            )
            invalid = await client.call_tool("search_datasets", {"status": "published"})
            error = parse_tool_error(_text(invalid.content))
            assert error is not None and error["code"] == "INVALID_FILTER"

    asyncio.run(scenario())


def test_local_input_template_never_infers_rights_or_missing_ids() -> None:
    document = local_input_template(
        {
            "dataset_id": "partial-entry",
            "source": {
                "id": "aihub",
                "source_dataset_id": None,
                "dataset_url": "https://x.example",
            },
            "provenance": {"source_urls": ["https://x.example/rights"]},
        }
    )
    assert document["plannable"] is False
    assert document["missing_catalog_fields"] == ["source.source_dataset_id"]
    assert document["template"]["rights_evidence_urls"] == []
    assert document["template"]["permitted_actions"] == []
    assert set(document["allowed_actions"]) == {"profile", "cpu_baseline"}
