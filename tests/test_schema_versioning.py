"""스키마 버전 정책(P1-9), 근거 구분(P1-6), 수집·큐레이션 계층(P1-1)을 검증한다."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from mcp import Client

from kodfc.catalog import catalog_entry_digest, catalog_search_text, search_catalog
from kodfc.cli import main
from kodfc.errors import KODFCError
from kodfc.mcp_contract import parse_tool_error
from kodfc.mcp_server import create_mcp_server
from kodfc.migration import COLLECTOR_PLACEHOLDERS, migrate_card, migrate_catalog_entry
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.schema_store import (
    SCHEMA_FILES,
    latest_schema_version,
    load_schema,
    schema_text,
    schema_versions,
)
from kodfc.validation import (
    parse_and_validate_card_content,
    parse_and_validate_catalog_content,
)

FIXTURES = Path(__file__).parent / "fixtures"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _entry() -> dict[str, Any]:
    return dict(json.loads((FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8")))


def _card() -> dict[str, Any]:
    return dict(yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8")))


def _catalog_issues(entry: dict[str, Any]) -> list[str]:
    _, report = parse_and_validate_catalog_content(json.dumps(entry, ensure_ascii=False) + "\n")
    return [f"{issue.location}: {issue.message}" for issue in report.issues]


def _card_issues(card: dict[str, Any]) -> list[str]:
    _, report = parse_and_validate_card_content(
        yaml.safe_dump(card, allow_unicode=True), suffix=".yaml"
    )
    return [f"{issue.location}: {issue.message}" for issue in report.issues]


# ---------- P1-9: 버전 정책 ----------


def test_schema_registry_keeps_frozen_versions_and_exposes_latest() -> None:
    for name in ("catalog", "fitness-card"):
        assert schema_versions(name) == ("0.1.0", "0.2.0")
        assert latest_schema_version(name) == "0.2.0"
        old = load_schema(name, "0.1.0")
        new = load_schema(name)
        assert old["$id"].split("/")[-2] == "v0.1"
        assert new["$id"].split("/")[-2] == "v0.2"
        assert old["properties"]["schema_version"]["const"] == "0.1.0"
        assert new["properties"]["schema_version"]["const"] == "0.2.0"
    assert SCHEMA_FILES["catalog"] == "dataset-catalog-0.2.schema.json"
    assert latest_schema_version("profile-report") == "0.1.0"
    with pytest.raises(KODFCError, match="SCHEMA_VERSION_UNSUPPORTED"):
        schema_text("catalog", "0.3.0")
    with pytest.raises(KODFCError, match="SCHEMA_NOT_FOUND"):
        schema_versions("missing")


def test_documents_validate_against_their_declared_version() -> None:
    assert _catalog_issues(_entry()) == []
    future = _entry() | {"schema_version": "9.9.9"}
    issues = _catalog_issues(future)
    assert len(issues) == 1 and "지원하지 않는 schema_version" in issues[0]
    migrated, _ = migrate_catalog_entry(_entry(), tier="curated")
    assert _catalog_issues(migrated) == []
    # 0.1.0 문서에 0.2.0 필드를 섞으면 0.1.0 스키마가 거부한다.
    assert _catalog_issues(_entry() | {"tier": "curated"})


def test_cli_shows_each_schema_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema", "show", "catalog", "--schema-version", "0.1.0"]) == 0
    assert json.loads(capsys.readouterr().out)["$id"].endswith("/v0.1/dataset-catalog.schema.json")
    assert main(["schema", "show", "catalog"]) == 0
    assert json.loads(capsys.readouterr().out)["$id"].endswith("/v0.2/dataset-catalog.schema.json")


# ---------- P1-1: 수집 목록과 큐레이션 계층 ----------


def test_inventory_migration_turns_placeholders_into_unclassified() -> None:
    entry = _entry()
    for field, placeholder in COLLECTOR_PLACEHOLDERS.items():
        entry[field] = list(placeholder)
    entry["description"] = {"ko": '경기도 인구 현황\n{"keyword": ["인구", "세대"], "cycle": "월"}'}
    inventory, notes = migrate_catalog_entry(entry, tier="inventory")
    assert inventory["tier"] == "inventory"
    assert all(inventory[field] == [] for field in COLLECTOR_PLACEHOLDERS)
    assert inventory["description"] == {"ko": "경기도 인구 현황"}
    assert inventory["provider_metadata"] == {"keyword": ["인구", "세대"], "cycle": "월"}
    assert "세대" in catalog_search_text(inventory)
    assert len(notes) == len(COLLECTOR_PLACEHOLDERS) + 1
    assert _catalog_issues(inventory) == []
    assert search_catalog([inventory], tier="inventory") == [inventory]
    assert search_catalog([inventory], tier="curated") == []

    curated, _ = migrate_catalog_entry(entry, tier="curated")
    # 큐레이션 계층에서는 수집기 기본값을 사람이 정한 분류로 보고 바꾸지 않는다.
    assert curated["modalities"] == ["other"]
    assert _catalog_issues(curated) == []
    curated["modalities"] = []
    assert any("modalities" in issue for issue in _catalog_issues(curated))


def test_catalog_basis_is_never_promoted_by_migration() -> None:
    entry = _entry()
    entry["access"]["type"] = "unknown"
    migrated, _ = migrate_catalog_entry(entry, tier="curated")
    assert migrated["access"]["basis"] == "unknown"
    assert migrated["license"]["basis"] in {"unknown", "provider_declared"}
    checked = copy.deepcopy(migrated)
    checked["access"]["basis"] = "reviewer_checked"
    checked["provenance"]["last_verified_at"] = None
    assert any("last_verified_at" in issue for issue in _catalog_issues(checked))
    checked["provenance"]["last_verified_at"] = "2026-10-15"
    assert _catalog_issues(checked) == []
    checked["tier"] = "inventory"
    assert _catalog_issues(checked)  # 수집 목록 항목은 사람 확인 근거를 주장할 수 없다.


def test_catalog_migration_rejects_unknown_input() -> None:
    with pytest.raises(KODFCError, match="MIGRATION_TIER_INVALID"):
        migrate_catalog_entry(_entry(), tier="guess")  # type: ignore[arg-type]
    with pytest.raises(KODFCError, match="MIGRATION_UNSUPPORTED"):
        migrate_catalog_entry(_entry() | {"schema_version": "0.0.1"}, tier="curated")
    migrated, _ = migrate_catalog_entry(_entry(), tier="curated")
    assert migrate_catalog_entry(migrated, tier="inventory") == (migrated, [])


# ---------- P1-6: 제공처 진술과 검토 결과 구분 ----------


def test_card_migration_downgrades_provider_only_verification() -> None:
    entry, _ = migrate_catalog_entry(_entry(), tier="curated")
    card, notes = migrate_card(_card(), catalog_entry=entry)
    assert card["subject"] == {
        "dataset_id": entry["dataset_id"],
        "catalog_schema_version": "0.2.0",
        "catalog_entry_sha256": catalog_entry_digest(entry),
    }
    assert card["access"]["status"] == "not_verified"
    assert card["access"]["basis"] == "provider_declared"
    assert any("not_verified" in note for note in notes)
    assert "not_verified로 낮췄습니다" in card["review"]["limitations"][-1]
    assert _card_issues(card) == []

    measured = _card()
    measured["review"]["evidence"].append(
        {
            "id": "profile",
            "type": "local_profile",
            "description": "로컬 집계",
            "uri": "reports/profiles/example-korean-text/profile.json",
            "sha256": "a" * 64,
        }
    )
    measured["access"]["evidence_refs"] = ["profile"]
    migrated, _ = migrate_card(measured, catalog_entry=entry)
    assert migrated["access"]["status"] == "verified"
    assert migrated["access"]["basis"] == "measured"


def test_card_v02_rules_for_basis_recommendations_and_publication() -> None:
    entry, _ = migrate_catalog_entry(_entry(), tier="curated")
    card, _ = migrate_card(_card(), catalog_entry=entry)

    claimed = copy.deepcopy(card)
    claimed["access"]["status"] = "verified"
    assert any("access" in issue for issue in _card_issues(claimed))

    no_recommendation = copy.deepcopy(card)
    no_recommendation["use_cases"]["recommended"] = []
    assert _card_issues(no_recommendation) == []
    legacy = _card()
    legacy["use_cases"]["recommended"] = []
    assert _card_issues(legacy)  # 0.1.0은 동결되어 이전 규칙 그대로다.

    published = copy.deepcopy(card)
    published["review"]["status"] = "published"
    published["review"]["reviewers"] = ["codex-assisted-draft"]
    assert any("review.reviewers" in issue for issue in _card_issues(published))
    published["review"]["reviewers"] = []
    assert _card_issues(published)

    wrong_subject = copy.deepcopy(card)
    wrong_subject["subject"]["dataset_id"] = "other-dataset"
    assert any("subject.dataset_id" in issue for issue in _card_issues(wrong_subject))


def _write_v02_repository(repository_root: Path) -> dict[str, Any]:
    entry, _ = migrate_catalog_entry(_entry(), tier="curated")
    card, _ = migrate_card(_card(), catalog_entry=entry)
    (repository_root / "catalog/datasets.jsonl").write_text(
        json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (repository_root / "cards/community/example-korean-text.yaml").write_text(
        yaml.safe_dump(card, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return entry


def test_stale_card_is_reported_and_withheld(repository_root: Path) -> None:
    entry = _write_v02_repository(repository_root)
    service = DatasetCatalogService(RepositoryConfig(repository_root=repository_root))
    assert service.get_catalog_status()["is_valid"]
    assert service.get_fitness_card(entry["dataset_id"])["subject"]["catalog_entry_sha256"]

    entry["access"]["notes"] = "제공처 안내가 바뀌었습니다."
    (repository_root / "catalog/datasets.jsonl").write_text(
        json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    stale = DatasetCatalogService(RepositoryConfig(repository_root=repository_root))
    status = stale.get_catalog_status()
    assert not status["is_valid"]
    assert status["issues"][0]["location"].endswith(".card.subject")
    with pytest.raises(KODFCError, match="CARD_STALE"):
        stale.get_fitness_card(entry["dataset_id"])

    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root)
        async with Client(create_mcp_server(config)) as client:
            result = await client.call_tool("get_fitness_card", {"dataset_id": entry["dataset_id"]})
            error = parse_tool_error(" ".join(getattr(c, "text", "") for c in result.content))
            assert error is not None and error["code"] == "CARD_STALE"
            assert error["next_action"]

    asyncio.run(scenario())


def test_mcp_tier_filter_summary_and_schema_versions(repository_root: Path) -> None:
    _write_v02_repository(repository_root)

    async def scenario() -> None:
        config = RepositoryConfig(repository_root=repository_root)
        async with Client(create_mcp_server(config)) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            properties = tools["search_datasets"].input_schema["properties"]
            assert set(properties["tier"]["enum"]) == {"inventory", "curated", None}
            version = tools["get_schema"].input_schema["properties"]["version"]
            assert "0.1.0" in version["enum"] and "0.2.0" in version["enum"]
            curated = await client.call_tool("search_datasets", {"tier": "curated"})
            inventory = await client.call_tool("search_datasets", {"tier": "inventory"})
            assert curated.structured_content is not None
            assert inventory.structured_content is not None
            assert curated.structured_content["items"][0]["tier"] == "curated"
            assert inventory.structured_content["total"] == 0
            old = await client.call_tool("get_schema", {"name": "catalog", "version": "0.1.0"})
            assert old.structured_content is not None
            assert old.structured_content["properties"]["schema_version"]["const"] == "0.1.0"
            missing = await client.call_tool("get_schema", {"name": "catalog", "version": "0.9.0"})
            error = parse_tool_error(" ".join(getattr(c, "text", "") for c in missing.content))
            assert error is not None and error["code"] == "SCHEMA_VERSION_UNSUPPORTED"

    asyncio.run(scenario())


def test_cli_migrations_write_new_files_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    catalog = tmp_path / "catalog.jsonl"
    output = tmp_path / "catalog-0.2.jsonl"
    card_output = tmp_path / "card-0.2.yaml"
    original = (FIXTURES / "catalog-valid.jsonl").read_bytes()
    catalog.write_bytes(original)
    assert (
        main(["catalog", "migrate", str(catalog), "--tier", "curated", "--output", str(output)])
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["entry_count"] == 1 and report["tier"] == "curated"
    assert catalog.read_bytes() == original
    assert (
        main(["catalog", "migrate", str(catalog), "--tier", "curated", "--output", str(output)])
        == 2
    )
    capsys.readouterr()

    card = FIXTURES / "card-valid.yaml"
    assert (
        main(["card", "migrate", str(card), "--catalog", str(output), "--output", str(card_output)])
        == 0
    )
    migrated = json.loads(capsys.readouterr().out)
    assert migrated["to_schema_version"] == "0.2.0"
    assert main(["card", "validate", str(card_output)]) == 0
    with pytest.raises(SystemExit):
        main(["catalog", "migrate", str(catalog), "--output", str(tmp_path / "x.jsonl")])


def test_real_repository_data_uses_v02_without_promotion() -> None:
    service = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT))
    assert service.get_catalog_status()["is_valid"]
    for item in service.search_datasets(limit=50)["items"]:
        assert item["schema_version"] == "0.2.0" and item["tier"] == "curated"
        assert item["access"]["basis"] != "reviewer_checked"
        if isinstance(item.get("card_path"), str):
            card = service.get_fitness_card(item["dataset_id"])
            for section in ("access", "usage_rights", "documentation", "quality_signals"):
                if card[section]["status"] in {"verified", "partially_verified"}:
                    assert card[section]["basis"] in {"reviewer_checked", "measured"}
