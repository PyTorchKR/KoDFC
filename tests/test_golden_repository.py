from __future__ import annotations

import asyncio
from pathlib import Path
from urllib.parse import urlparse

from mcp import Client

from kodfc.identities import looks_automated_identity
from kodfc.mcp_server import create_mcp_server
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import validate_card_file, validate_catalog_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = PROJECT_ROOT / "catalog" / "datasets.jsonl"
GOLDEN_DATASET_IDS = {"aihub-116", "aihub-569", "aihub-71565"}
CARD_DATASET_IDS = {"aihub-569", "aihub-71565"}


def _automated_only(card: dict[str, object]) -> bool:
    review = card["review"]
    assert isinstance(review, dict)
    reviewers = review["reviewers"]
    assert isinstance(reviewers, list) and reviewers
    return all(looks_automated_identity(str(reviewer)) for reviewer in reviewers)


def test_official_aihub_golden_slice_is_schema_and_repository_valid() -> None:
    """실제 저장소는 항목이 늘어도 유지되어야 하는 불변식만 검사한다."""

    catalog_report = validate_catalog_file(CATALOG_PATH)
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))
    status = service.get_catalog_status()

    assert catalog_report.is_valid
    assert catalog_report.checked_items >= len(GOLDEN_DATASET_IDS)
    assert status["dataset_count"] == catalog_report.checked_items
    assert status["linked_card_count"] >= len(CARD_DATASET_IDS)
    assert status["valid_card_count"] == status["linked_card_count"]
    assert status["issue_count"] == 0
    assert status["issues"] == []
    assert status["is_valid"] is True
    assert status["schema_version"] == "0.1.0"
    assert status["read_only"] is True


def test_golden_catalog_uses_only_official_aihub_sources_and_unknown_rights() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))

    for dataset_id in GOLDEN_DATASET_IDS:
        item = service.get_dataset(dataset_id)
        source_url = urlparse(item["source"]["dataset_url"])
        assert item["source"]["id"] == "aihub"
        assert source_url.scheme == "https"
        assert source_url.hostname == "www.aihub.or.kr"
        assert item["source"]["source_dataset_id"] in {"116", "569", "71565"}
        assert item["provenance"]["collected_at"]
        assert all(
            urlparse(url).hostname == "www.aihub.or.kr" for url in item["provenance"]["source_urls"]
        )
        if item["status"] != "draft":
            continue
        # 사람의 출처 대조 전인 초안은 권리와 검증일을 주장하지 않는다.
        assert item["license"]["name"] is None
        assert item["license"]["redistribution"] == "unknown"
        assert item["license"]["commercial_use"] == "unknown"
        assert item["license"]["attribution_required"] is None
        assert item["provenance"]["last_verified_at"] is None


def test_documentation_cards_remain_honest_automated_drafts() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))

    for dataset_id in CARD_DATASET_IDS:
        entry = service.get_dataset(dataset_id)
        card_path = PROJECT_ROOT / entry["card_path"]
        card_report = validate_card_file(card_path)
        card = service.get_fitness_card(dataset_id)

        assert card_report.is_valid
        assert all(
            (PROJECT_ROOT / artifact["path"]).is_file() for artifact in card["pytorch"]["artifacts"]
        )
        assert all(
            urlparse(reference["url"]).hostname == "www.aihub.or.kr"
            for reference in card["references"]
        )
        if not _automated_only(card):
            continue
        # 자동화 도구만 reviewer인 카드는 사람 검토 없이 승격되거나 검증을 주장하면 안 된다.
        assert card["review"]["status"] == "draft"
        assert card["review"]["level"] in {"metadata", "documentation"}
        limitations = " ".join(card["review"]["limitations"])
        assert "maintainer" in limitations
        assert "사람" in limitations
        assert "원본" in limitations
        assert card["data_profile"]["scope"] == "metadata_only"
        assert card["quality_signals"]["status"] == "not_assessed"
        assert card["pytorch"]["status"] == "planned"
        assert card["pytorch"]["tested_environments"] == []
        assert card["usage_rights"]["status"] == "not_assessed"
        assert card["usage_rights"]["redistribution"] == "unknown"
        assert card["usage_rights"]["commercial_use"] == "unknown"
        assert card["usage_rights"]["attribution_required"] is None


def test_aihub_71565_planned_loader_does_not_claim_retrieval_output() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))

    card = service.get_fitness_card("aihub-71565")

    assert card["pytorch"]["supported_tasks"] == ["question_answering"]


def test_mcp_queries_actual_golden_repository() -> None:
    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=PROJECT_ROOT))
        async with Client(server) as client:
            for dataset_id in sorted(GOLDEN_DATASET_IDS):
                dataset = await client.call_tool("get_dataset", {"dataset_id": dataset_id})
                assert not dataset.is_error
                assert dataset.structured_content is not None
                assert dataset.structured_content["dataset_id"] == dataset_id

            search = await client.call_tool(
                "search_datasets",
                {"source": "aihub", "query": "aihub-569", "limit": 10},
            )
            assert not search.is_error
            assert search.structured_content is not None
            assert "aihub-569" in {
                item["dataset_id"] for item in search.structured_content["items"]
            }

            for dataset_id in CARD_DATASET_IDS:
                card = await client.call_tool(
                    "get_fitness_card",
                    {"dataset_id": dataset_id},
                )
                assert not card.is_error
                assert card.structured_content is not None
                assert card.structured_content["dataset_id"] == dataset_id

            status = await client.call_tool("get_catalog_status")
            assert not status.is_error
            assert status.structured_content is not None
            assert status.structured_content["dataset_count"] >= len(GOLDEN_DATASET_IDS)
            assert status.structured_content["linked_card_count"] >= len(CARD_DATASET_IDS)
            assert (
                status.structured_content["valid_card_count"]
                == status.structured_content["linked_card_count"]
            )
            assert status.structured_content["issue_count"] == 0

    asyncio.run(scenario())
