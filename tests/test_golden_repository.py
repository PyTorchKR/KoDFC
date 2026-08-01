from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import urlparse

from mcp import Client

from kodfc.mcp_server import create_mcp_server
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import validate_card_file, validate_catalog_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "catalog" / "datasets.jsonl"
GOLDEN_DATASET_IDS = {"aihub-116", "aihub-569", "aihub-71565"}
CARD_DATASET_IDS = {"aihub-569", "aihub-71565"}


def test_official_aihub_golden_slice_is_schema_and_repository_valid() -> None:
    catalog_report = validate_catalog_file(CATALOG_PATH)
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))
    status = service.get_catalog_status()

    assert catalog_report.is_valid
    assert catalog_report.checked_items == 3
    assert status == {
        "dataset_count": 3,
        "linked_card_count": 2,
        "valid_card_count": 2,
        "issue_count": 0,
        "is_valid": True,
        "issues": [],
        "schema_version": "0.1.0",
        "read_only": True,
    }


def test_golden_catalog_uses_only_official_aihub_sources_and_unknown_rights() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))
    result = service.search_datasets(source="aihub", limit=10)

    assert result["total"] == 3
    assert {item["dataset_id"] for item in result["items"]} == GOLDEN_DATASET_IDS

    for item in result["items"]:
        source_url = urlparse(item["source"]["dataset_url"])
        assert source_url.scheme == "https"
        assert source_url.hostname == "www.aihub.or.kr"
        assert item["source"]["source_dataset_id"] in {"116", "569", "71565"}
        assert item["license"]["name"] is None
        assert item["license"]["redistribution"] == "unknown"
        assert item["license"]["commercial_use"] == "unknown"
        assert item["license"]["attribution_required"] is None
        assert item["provenance"]["collected_at"] == "2026-07-30"
        assert item["provenance"]["last_verified_at"] == "2026-07-30"
        assert all(
            urlparse(url).hostname == "www.aihub.or.kr" for url in item["provenance"]["source_urls"]
        )


def test_documentation_cards_remain_honest_automated_drafts() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))

    for dataset_id in CARD_DATASET_IDS:
        entry = service.get_dataset(dataset_id)
        card_path = PROJECT_ROOT / entry["card_path"]
        card_report = validate_card_file(card_path)
        card = service.get_fitness_card(dataset_id)

        assert card_report.is_valid
        assert card["review"]["status"] == "draft"
        assert card["review"]["level"] == "documentation"
        assert "codex-assisted-draft" in card["review"]["reviewers"]
        limitations = " ".join(card["review"]["limitations"])
        assert "maintainer" in limitations
        assert "사람" in limitations
        assert "원본" in limitations
        assert card["data_profile"]["scope"] == "metadata_only"
        assert card["quality_signals"]["status"] == "not_assessed"
        assert card["pytorch"]["status"] == "planned"
        assert card["pytorch"]["tested_environments"] == []
        assert {artifact["kind"] for artifact in card["pytorch"]["artifacts"]} == {
            "dataset",
            "dataloader",
        }
        assert all(
            (PROJECT_ROOT / artifact["path"]).is_file() for artifact in card["pytorch"]["artifacts"]
        )
        assert card["usage_rights"]["status"] == "not_assessed"
        assert card["usage_rights"]["redistribution"] == "unknown"
        assert card["usage_rights"]["commercial_use"] == "unknown"
        assert card["usage_rights"]["attribution_required"] is None
        assert all(
            urlparse(reference["url"]).hostname == "www.aihub.or.kr"
            for reference in card["references"]
        )


def test_aihub_71565_planned_loader_does_not_claim_retrieval_output() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))

    card = service.get_fitness_card("aihub-71565")

    assert card["pytorch"]["supported_tasks"] == ["question_answering"]


def test_mcp_queries_actual_golden_repository() -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=PROJECT_ROOT))
        async with Client(server) as client:
            search = await client.call_tool(
                "search_datasets",
                {"source": "aihub", "limit": 10},
            )
            assert not search.is_error
            assert search.structured_content is not None
            assert search.structured_content["total"] == 3
            assert {
                item["dataset_id"] for item in search.structured_content["items"]
            } == GOLDEN_DATASET_IDS

            for dataset_id in CARD_DATASET_IDS:
                card = await client.call_tool(
                    "get_fitness_card",
                    {"dataset_id": dataset_id},
                )
                assert not card.is_error
                assert card.structured_content is not None
                assert card.structured_content["review"]["status"] == "draft"
                assert card.structured_content["review"]["level"] == "documentation"

            status = await client.call_tool("get_catalog_status")
            assert not status.is_error
            assert status.structured_content is not None
            assert status.structured_content["dataset_count"] == 3
            assert status.structured_content["linked_card_count"] == 2
            assert status.structured_content["valid_card_count"] == 2
            assert status.structured_content["issue_count"] == 0

    asyncio.run(scenario())
