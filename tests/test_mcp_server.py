from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from mcp import Client, MCPError
from mcp.client.stdio import StdioServerParameters, stdio_client

import kodfc.repository as repository_module
from kodfc.errors import KODFCError
from kodfc.mcp_server import create_mcp_server
from kodfc.repository import RepositoryConfig
from kodfc.validation import ValidationReport


def test_mcp_tools_round_trip(repository_root: Path) -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            listed = await client.list_tools()
            tool_names = {tool.name for tool in listed.tools}
            assert tool_names == {
                "search_datasets",
                "get_dataset",
                "get_fitness_card",
                "get_catalog_status",
                "get_schema",
                "get_taxonomy",
            }
            assert all(
                tool.annotations and tool.annotations.read_only_hint for tool in listed.tools
            )

            searched = await client.call_tool(
                "search_datasets",
                {"query": "한국어", "task": "retrieval", "limit": 10},
            )
            assert not searched.is_error
            assert searched.structured_content is not None
            assert searched.structured_content["total"] == 1
            assert searched.structured_content["items"][0]["dataset_id"] == "example-korean-text"

            card = await client.call_tool(
                "get_fitness_card",
                {"dataset_id": "example-korean-text"},
            )
            assert not card.is_error
            assert card.structured_content is not None
            assert card.structured_content["dataset_id"] == "example-korean-text"

    asyncio.run(scenario())


def test_mcp_errors_are_bounded(repository_root: Path) -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            missing = await client.call_tool(
                "get_dataset",
                {"dataset_id": "does-not-exist"},
            )
            traversal = await client.call_tool(
                "get_dataset",
                {"dataset_id": "../../secret"},
            )
            invalid_limit = await client.call_tool(
                "search_datasets",
                {"limit": 999},
            )

            for result in (missing, traversal, invalid_limit):
                assert result.is_error
                rendered = " ".join(getattr(item, "text", "") for item in result.content)
                assert str(repository_root) not in rendered
            assert "DATASET_NOT_FOUND" in _content_text(missing.content)
            assert "INVALID_DATASET_ID" in _content_text(traversal.content)
            assert "INVALID_LIMIT" in _content_text(invalid_limit.content)

    asyncio.run(scenario())


def test_mcp_invalid_card_error_does_not_expose_repository_path(
    repository_root: Path,
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    secret = "SUPER_SECRET_VALUE"
    card_path.write_text(f"api_key: [{secret}", encoding="utf-8")

    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            result = await client.call_tool(
                "get_fitness_card",
                {"dataset_id": "example-korean-text"},
            )

            assert result.is_error
            rendered = _content_text(result.content)
            assert "CARD_INVALID" in rendered
            assert str(repository_root) not in rendered
            assert secret not in rendered

            status = await client.call_tool("get_catalog_status")
            assert not status.is_error
            serialized_status = json.dumps(status.structured_content, ensure_ascii=False)
            assert str(repository_root) not in serialized_status
            assert secret not in serialized_status

    asyncio.run(scenario())


def test_mcp_rejects_card_with_unsafe_planned_artifact_path(
    repository_root: Path,
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["pytorch"]["status"] = "planned"
    card["pytorch"]["artifacts"] = [
        {
            "kind": "dataset",
            "path": "examples/pytorch/another-dataset/dataset.py",
        }
    ]
    card_path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            result = await client.call_tool(
                "get_fitness_card",
                {"dataset_id": "example-korean-text"},
            )

            assert result.is_error
            rendered = _content_text(result.content)
            assert "CARD_INVALID" in rendered
            assert "another-dataset" not in rendered
            assert str(repository_root) not in rendered

    asyncio.run(scenario())


def test_mcp_card_snapshot_is_not_reopened_after_symlink_swap(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
    target = repository_root / "cards" / "community" / "example-korean-text.yaml"
    external = repository_root.parent / f"{repository_root.name}-outside-card.yaml"
    secret = "CARD-SECRET-MUST-NOT-RETURN"
    external.write_text(
        f"dataset_id: example-korean-text\nraw_secret: {secret}\n",
        encoding="utf-8",
    )
    original_parser = repository_module.parse_and_validate_card_content
    swapped = False

    def replace_after_snapshot(
        content: str,
        *,
        suffix: str,
        error_location: str = "$",
    ) -> tuple[object | None, ValidationReport]:
        nonlocal swapped
        document, report = original_parser(
            content,
            suffix=suffix,
            error_location=error_location,
        )
        if not swapped:
            swapped = True
            target.unlink()
            target.symlink_to(external)
        return document, report

    monkeypatch.setattr(
        repository_module,
        "parse_and_validate_card_content",
        replace_after_snapshot,
    )

    async def scenario() -> None:
        async with Client(server) as client:
            result = await client.call_tool(
                "get_fitness_card",
                {"dataset_id": "example-korean-text"},
            )
            assert not result.is_error
            assert result.structured_content is not None
            serialized_card = json.dumps(result.structured_content, ensure_ascii=False)
            assert result.structured_content["dataset_id"] == "example-korean-text"
            assert secret not in serialized_card

            status = await client.call_tool("get_catalog_status")
            assert not status.is_error
            assert status.structured_content is not None
            serialized_status = json.dumps(status.structured_content, ensure_ascii=False)
            assert not status.structured_content["is_valid"]
            assert secret not in serialized_status
            assert str(external) not in serialized_status

    asyncio.run(scenario())


def test_mcp_resources_and_prompt(repository_root: Path) -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            resources = await client.list_resources()
            resource_uris = {str(resource.uri) for resource in resources.resources}
            assert {
                "kodfc://status",
                "kodfc://schemas/catalog",
                "kodfc://schemas/fitness-card",
                "kodfc://schemas/profile-report",
                "kodfc://taxonomy",
            }.issubset(resource_uris)

            profile_schema = await client.call_tool(
                "get_schema",
                {"name": "profile-report"},
            )
            assert not profile_schema.is_error
            assert profile_schema.structured_content is not None
            assert profile_schema.structured_content["title"].startswith("KODFC Local")

            pytorch_schema = await client.call_tool(
                "get_schema",
                {"name": "pytorch-run-report"},
            )
            assert not pytorch_schema.is_error
            assert pytorch_schema.structured_content is not None
            assert pytorch_schema.structured_content["title"].startswith("KODFC PyTorch")

            taxonomy = await client.call_tool("get_taxonomy")
            assert not taxonomy.is_error
            assert taxonomy.structured_content is not None
            assert set(taxonomy.structured_content["sources"]) == {
                "schema_version",
                "sources",
            }
            assert set(taxonomy.structured_content["taxonomy"]) == {
                "schema_version",
                "modalities",
                "tasks",
                "domains",
            }
            assert all(
                set(item) == {"id", "name", "homepage", "kind"}
                for item in taxonomy.structured_content["sources"]["sources"]
            )

            templates = await client.list_resource_templates()
            template_uris = {
                str(template.uri_template) for template in templates.resource_templates
            }
            assert "kodfc://datasets/{dataset_id}" in template_uris
            assert "kodfc://cards/{dataset_id}" in template_uris

            dataset = await client.read_resource("kodfc://datasets/example-korean-text")
            document = json.loads(dataset.contents[0].text)
            assert document["dataset_id"] == "example-korean-text"

            prompts = await client.list_prompts()
            assert {prompt.name for prompt in prompts.prompts} == {"plan_dataset_selection"}
            prompt = await client.get_prompt(
                "plan_dataset_selection",
                {"project_goal": "한국어 검색 실험", "constraints": "공개 데이터"},
            )
            assert "unknown" in prompt.messages[0].content.text
            assert "한국어 검색 실험" in prompt.messages[0].content.text

    asyncio.run(scenario())


@pytest.mark.parametrize("metadata_file", ["sources.yaml", "taxonomy.yaml"])
def test_mcp_rejects_unknown_public_metadata_without_exposure(
    repository_root: Path,
    metadata_file: str,
) -> None:
    metadata_path = repository_root / "catalog" / metadata_file
    document = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    secret = "METADATA-SECRET-MUST-NOT-RETURN"
    document["internal_api_key"] = secret
    metadata_path.write_text(
        yaml.safe_dump(document, allow_unicode=True),
        encoding="utf-8",
    )

    with pytest.raises(KODFCError, match="REPOSITORY_INVALID") as captured:
        create_mcp_server(RepositoryConfig(repository_root=repository_root))

    rendered = str(captured.value)
    assert secret not in rendered
    assert str(metadata_path) not in rendered


def test_mcp_missing_dynamic_resource_uses_invalid_params(repository_root: Path) -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            for uri in (
                "kodfc://datasets/does-not-exist",
                "kodfc://cards/does-not-exist",
            ):
                try:
                    await client.read_resource(uri)
                except MCPError as error:
                    assert error.code == -32602
                    assert "DATASET_NOT_FOUND" in error.message
                else:
                    raise AssertionError("누락된 동적 리소스가 성공으로 반환되었습니다.")

    asyncio.run(scenario())


def test_mcp_stdio_subprocess_smoke(repository_root: Path) -> None:
    async def scenario() -> None:
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "kodfc.mcp_server",
                "--repository-root",
                str(repository_root),
            ],
            cwd=Path(__file__).resolve().parents[1],
        )
        async with Client(stdio_client(parameters)) as client:
            listed = await client.list_tools()
            assert "get_catalog_status" in {tool.name for tool in listed.tools}

            status = await client.call_tool("get_catalog_status")
            assert not status.is_error
            assert status.structured_content is not None
            assert status.structured_content["dataset_count"] == 1

    asyncio.run(scenario())


def _content_text(content: list[Any]) -> str:
    return " ".join(getattr(item, "text", "") for item in content)


def test_search_default_limit_and_schema_follow_max_results(repository_root: Path) -> None:
    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root, max_results=5)
        async with Client(create_mcp_server(config)) as client:
            listed = await client.list_tools()
            search = next(tool for tool in listed.tools if tool.name == "search_datasets")
            properties = search.input_schema["properties"]
            assert properties["limit"]["minimum"] == 1
            assert properties["limit"]["maximum"] == 5
            assert properties["offset"]["minimum"] == 0

            default = await client.call_tool("search_datasets", {})
            assert not default.is_error
            assert default.structured_content is not None
            assert default.structured_content["limit"] == 5

            too_many = await client.call_tool("search_datasets", {"limit": 6})
            assert too_many.is_error
            assert "INVALID_LIMIT" in _content_text(too_many.content)

    asyncio.run(scenario())


def test_mcp_guide_lists_resource_templates_and_prompt_args_are_optional(
    repository_root: Path,
) -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            resources = {
                str(resource.uri): resource
                for resource in (await client.list_resources()).resources
            }
            templates = await client.list_resource_templates()
            template_uris = {
                str(template.uri_template) for template in templates.resource_templates
            }
            guide_resource = resources["kodfc://guide"]
            # 템플릿을 나열하지 않는 클라이언트도 고정 리소스 목록에서 템플릿을 알 수 있다.
            assert all(uri in (guide_resource.description or "") for uri in template_uris)

            guide = json.loads((await client.read_resource("kodfc://guide")).contents[0].text)
            assert {item["uri_template"] for item in guide["resource_templates"]} == template_uris
            assert guide["response_size"]["max_characters"] == 40_000
            assert "INVALID_POINTER" in guide["errors"]["codes"]

            initialized = server.instructions or ""
            assert all(uri in initialized for uri in template_uris)
            assert "kodfc://guide" in initialized

            prompts = await client.list_prompts()
            arguments = prompts.prompts[0].arguments or []
            assert {argument.name: argument.required for argument in arguments} == {
                "project_goal": False,
                "constraints": False,
            }
            bare = await client.get_prompt("plan_dataset_selection", {})
            text = bare.messages[0].content.text
            assert "(없음)" in text and "공백 단위" in text
            # Claude Code처럼 공백으로 잘린 인자가 와도 원문 전체를 보라고 안내한다.
            split = await client.get_prompt(
                "plan_dataset_selection", {"project_goal": "한국어", "constraints": "표"}
            )
            assert "한국어" in split.messages[0].content.text

    asyncio.run(scenario())
