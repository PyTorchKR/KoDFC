from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

import kodfc.inventory_index as index_module
from kodfc.catalog import search_catalog
from kodfc.errors import KODFCError
from kodfc.inventory_index import IndexedCatalogService, InventoryIndexConfig, build_index
from kodfc.mcp_contract import MCP_CONTRACT_VERSION, summarize_entry
from kodfc.mcp_server import create_mcp_server
from kodfc.repository import DatasetCatalogService, RepositoryConfig


def make_report(
    repository: Path, *, duplicate_id: bool = False
) -> tuple[Path, list[dict[str, Any]]]:
    entries = []
    batches = []
    original = json.loads((repository / "catalog/datasets.jsonl").read_text())
    for number in range(2):
        batch_root = repository / f"batch-{number}"
        root = batch_root / "part-001"
        shutil.copytree(repository / "catalog", root / "catalog")
        (root / "cards").mkdir()
        entry = copy.deepcopy(original)
        if number:
            if not duplicate_id:
                entry["dataset_id"] = "second-korean-text"
            entry.pop("card_path", None)
            entry["name"]["ko"] = "도로 100%_ STRASSE"
            entry["tasks"] = ["classification"]
            entry["languages"] = ["en"]
        else:
            shutil.copytree(repository / "cards", root / "cards", dirs_exist_ok=True)
        raw = (json.dumps(entry, ensure_ascii=False) + "\n").encode()
        (root / "catalog/datasets.jsonl").write_bytes(raw)
        manifest = {
            "format_version": "0.1.0",
            "source": "community",
            "collected_at": "2026-10-10",
            "input_sha256": hashlib.sha256(raw).hexdigest(),
            "expected_rows": 1,
            "processed_count": 1,
            "accepted_count": 1,
            "rejected_count": 0,
            "status": "complete_for_input_snapshot",
            "shards": [
                {
                    "repository_root": root.name,
                    "count": 1,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            ],
        }
        (batch_root / "manifest.json").write_text(json.dumps(manifest))
        batches.append(
            {
                **manifest,
                "manifest_path": f"batch-{number}/manifest.json",
                "shards": [
                    {**manifest["shards"][0], "repository_root": f"batch-{number}/part-001"}
                ],
            }
        )
        entries.append(entry)
    report = repository / "report.json"
    report.write_text(json.dumps({"format_version": "0.1.0", "sources": batches}))
    return report, entries


def test_index_preserves_cross_snapshot_search_order_fields_and_cards(
    repository_root: Path,
) -> None:
    report, entries = make_report(repository_root)
    output = repository_root / "index"
    manifest = build_index(repository_root, [report], output)
    service = IndexedCatalogService(InventoryIndexConfig(output))
    assert manifest["records"] == 2 and manifest["snapshots"] == 2
    assert manifest["provider_catalog_coverage"] == "not_assessed"
    for query in [None, "", "한국어", "Straße", "%", "_", "' OR 1=1 --", "도로"]:
        for task in [None, "classification", "retrieval"]:
            expected = search_catalog(entries, query=query, task=task)
            result = service.search_datasets(query=query, task=task, limit=1, offset=1)
            assert result == {
                "items": expected[1:2],
                "total": len(expected),
                "offset": 1,
                "limit": 1,
            }
    assert service.search_datasets(source="absent")["total"] == 0
    assert service.search_datasets(language="en")["items"] == [entries[1]]
    assert service.search_datasets(modality="text", source="community")["items"] == entries
    assert service.search_datasets(access_type="unknown")["total"] == sum(
        e["access"]["type"] == "unknown" for e in entries
    )
    for entry in entries:
        assert service.get_dataset(entry["dataset_id"]) == entry
    original = DatasetCatalogService(RepositoryConfig(repository_root / "batch-0/part-001"))
    assert service.get_fitness_card(entries[0]["dataset_id"]) == original.get_fitness_card(
        entries[0]["dataset_id"]
    )
    assert service.get_taxonomy() == original.get_taxonomy()
    assert service.get_schema("catalog") == original.get_schema("catalog")
    assert service.get_catalog_status()["valid_card_count"] == 1
    with pytest.raises(KODFCError, match="CARD_NOT_AVAILABLE"):
        service.get_fitness_card(entries[1]["dataset_id"])
    # The index freezes validated documents; serving never reopens the original card path.
    (repository_root / "batch-0/part-001" / entries[0]["card_path"]).write_text("invalid")
    assert (
        service.get_fitness_card(entries[0]["dataset_id"])["dataset_id"] == entries[0]["dataset_id"]
    )


def test_index_failure_does_not_publish_or_overwrite(repository_root: Path) -> None:
    report, _ = make_report(repository_root, duplicate_id=True)
    output = repository_root / "index"
    with pytest.raises(KODFCError, match="INDEX_CONFLICT"):
        build_index(repository_root, [report], output)
    assert not (output / "manifest.json").exists()
    with pytest.raises(KODFCError, match="INDEX_INVALID"):
        IndexedCatalogService(InventoryIndexConfig(output))
    marker = output / "keep.txt"
    marker.write_text("keep")
    with pytest.raises(FileExistsError):
        build_index(repository_root, [report], output)
    assert marker.read_text() == "keep"


def test_index_rejects_unverified_source_and_stale_report(repository_root: Path) -> None:
    report, _ = make_report(repository_root)
    (repository_root / "batch-1/part-001/catalog/datasets.jsonl").write_text("{}\n")
    output = repository_root / "index"
    with pytest.raises(RuntimeError, match="지문"):
        build_index(repository_root, [report], output)
    assert not output.exists()


def test_index_binds_loaded_catalog_to_verified_digest(
    repository_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report, _ = make_report(repository_root)
    original = index_module.report_snapshots

    def swap_after_validation(*args: Any, **kwargs: Any) -> Any:
        selected = original(*args, **kwargs)
        catalog = repository_root / "batch-0/part-001/catalog/datasets.jsonl"
        entry = json.loads(catalog.read_text())
        entry["name"]["ko"] = "검증 뒤 바뀐 제목"
        catalog.write_text(json.dumps(entry) + "\n")
        return selected

    monkeypatch.setattr(index_module, "report_snapshots", swap_after_validation)
    output = repository_root / "index"
    with pytest.raises(KODFCError, match="INDEX_INVALID"):
        build_index(repository_root, [report], output)
    assert not (output / "manifest.json").exists()


def test_index_records_old_names_but_rejects_source_address_conflicts(
    repository_root: Path,
) -> None:
    report, _ = make_report(repository_root)
    source_file = repository_root / "batch-0/part-001/catalog/sources.yaml"
    document = yaml.safe_load(source_file.read_text())
    source = next(item for item in document["sources"] if item["id"] == "community")
    source["name"] = "이전 출처 표기"
    source_file.write_text(yaml.safe_dump(document, allow_unicode=True))
    output = repository_root / "index"
    manifest = build_index(repository_root, [report], output)
    assert manifest["source_name_variants"] == [
        {
            "repository_root": "batch-0/part-001",
            "source_id": "community",
            "snapshot_name": "이전 출처 표기",
            "canonical_name": "커뮤니티 추천 공개 데이터셋",
        }
    ]
    service = IndexedCatalogService(InventoryIndexConfig(output))
    assert (
        next(
            item
            for item in service.get_taxonomy()["sources"]["sources"]
            if item["id"] == "community"
        )["name"]
        == "커뮤니티 추천 공개 데이터셋"
    )
    source["homepage"] = "https://different.example.org/"
    source_file.write_text(yaml.safe_dump(document))
    with pytest.raises(KODFCError, match="INDEX_CONFLICT"):
        build_index(repository_root, [report], repository_root / "different-index")


@pytest.mark.parametrize("mutation", ["append", "symlink", "hardlink"])
def test_index_rejects_changed_or_linked_database(repository_root: Path, mutation: str) -> None:
    report, _ = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    service = IndexedCatalogService(InventoryIndexConfig(output))
    database = output / "catalog.sqlite"
    if mutation == "append":
        with database.open("ab") as handle:
            handle.write(b"tampered")
    elif mutation == "symlink":
        other = output / "moved.sqlite"
        database.rename(other)
        database.symlink_to(other)
    else:
        (output / "other.sqlite").hardlink_to(database)
    for read in [
        lambda: IndexedCatalogService(InventoryIndexConfig(output)),
        service.get_catalog_status,
        lambda: service.search_datasets(query="도로"),
    ]:
        with pytest.raises(KODFCError, match="INDEX_INVALID") as error:
            read()
        assert str(repository_root) not in str(error.value)


def test_index_input_limits_and_read_only_database(repository_root: Path) -> None:
    report, _ = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    service = IndexedCatalogService(InventoryIndexConfig(output, max_results=2))
    for kwargs in [{"limit": 3}, {"offset": -1}, {"query": "가" * 201}]:
        with pytest.raises(KODFCError, match="INVALID_"):
            service.search_datasets(**kwargs)
    with pytest.raises(KODFCError, match="INVALID_DATASET_ID"):
        service.get_dataset("../../secret")
    with pytest.raises(KODFCError, match="DATASET_NOT_FOUND"):
        service.get_dataset("absent-id")
    with service._connect() as db, pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM datasets")
    assert service.search_datasets(limit=2)["total"] == 2
    assert service.search_datasets()["limit"] == 2
    assert service.search_datasets(offset=2**100, limit=2) == {
        "items": [],
        "total": 2,
        "offset": 2**100,
        "limit": 2,
    }


@pytest.mark.parametrize("module", ["kodfc.mcp_server", "kodfc"])
def test_index_stdio_six_tools_resources_and_unchanged_file(
    repository_root: Path, module: str
) -> None:
    report, entries = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    before = hashlib.sha256((output / "catalog.sqlite").read_bytes()).hexdigest()

    async def scenario() -> None:
        args = ["-m", module]
        if module == "kodfc":
            args += ["mcp", "serve"]
        args += ["--inventory-index", str(output)]
        async with Client(
            stdio_client(StdioServerParameters(command=sys.executable, args=args))
        ) as client:
            listed = await client.list_tools()
            assert len(listed.tools) == 6 and all(
                t.annotations and t.annotations.read_only_hint for t in listed.tools
            )
            result = await client.call_tool(
                "search_datasets", {"query": "", "limit": 1, "offset": 1, "view": "full"}
            )
            assert result.structured_content == {
                "contract_version": MCP_CONTRACT_VERSION,
                "view": "full",
                "items": [entries[1]],
                "total": 2,
                "offset": 1,
                "limit": 1,
                "next_offset": None,
                "has_more": False,
            }
            first = await client.call_tool("search_datasets", {"limit": 1})
            assert first.structured_content is not None
            assert first.structured_content["items"] == [summarize_entry(entries[0])]
            assert first.structured_content["next_offset"] == 1
            assert first.structured_content["has_more"] is True
            detail = await client.call_tool("get_dataset", {"dataset_id": entries[0]["dataset_id"]})
            assert detail.structured_content == entries[0]
            status = await client.call_tool("get_catalog_status", {})
            assert status.structured_content["dataset_count"] == 2
            resource = await client.read_resource("kodfc://datasets/second-korean-text")
            assert json.loads(resource.contents[0].text) == entries[1]
            prompt = await client.get_prompt(
                "plan_dataset_selection", {"project_goal": "교통 자료 확인"}
            )
            assert prompt.messages
        server = create_mcp_server(InventoryIndexConfig(output))
        async with Client(server) as client:
            missing = await client.call_tool("get_dataset", {"dataset_id": "not-present"})
            assert missing.is_error and str(repository_root) not in str(missing)

    asyncio.run(scenario())
    assert hashlib.sha256((output / "catalog.sqlite").read_bytes()).hexdigest() == before
