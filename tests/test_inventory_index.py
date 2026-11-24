from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from mcp import Client, MCPError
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
                "size_limited": False,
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


def test_domain_status_and_card_filters_match_between_backends(repository_root: Path) -> None:
    report, entries = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    indexed = IndexedCatalogService(InventoryIndexConfig(output))
    assert isinstance(entries[0].get("card_path"), str)
    assert "card_path" not in entries[1]
    cases: list[dict[str, Any]] = [
        {"domain": "korean_language"},
        {"domain": "finance"},
        {"status": entries[0]["status"]},
        {"status": "deprecated"},
        {"has_card": True},
        {"has_card": False},
        {"has_card": True, "domain": "korean_language", "query": "한국어"},
    ]
    for kwargs in cases:
        expected = search_catalog(entries, **kwargs)
        result = indexed.search_datasets(limit=2, **kwargs)
        assert result["items"] == expected, kwargs
        assert result["total"] == len(expected), kwargs
    assert search_catalog(entries, has_card=True) == [entries[0]]
    assert search_catalog(entries, has_card=False) == [entries[1]]


@pytest.mark.parametrize("with_fts", [True, False])
def test_trigram_index_matches_substring_search(
    repository_root: Path, monkeypatch: pytest.MonkeyPatch, with_fts: bool
) -> None:
    report, entries = make_report(repository_root)
    output = repository_root / "index"
    if not with_fts:
        # FTS5 trigram이 없던 이전 색인이나 지원하지 않는 SQLite에서 만든 색인을 흉내 낸다.
        monkeypatch.setattr(index_module, "_build_search_index", lambda db: False)
    build_index(repository_root, [report], output)
    service = IndexedCatalogService(InventoryIndexConfig(output))
    assert service._fts is with_fts
    queries = [
        "한국어",
        "예시 한",
        "도로 100%_",
        "STRASSE",
        "strasse",
        "' OR 1=1 --",
        '"따옴표"',
        "   ",
        "가나",
        "zz",
        "example-korean-text",
        "없는검색어입니다",
    ]
    for query in queries:
        expected = search_catalog(entries, query=query)
        result = service.search_datasets(query=query, limit=2)
        assert result["items"] == expected, query
        assert result["total"] == len(expected), query


def test_agent_template_from_index_plans_and_runs_local_workflow(
    repository_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from kodfc.cli import main

    report, entries = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    dataset_id = entries[0]["dataset_id"]

    async def read_template() -> dict[str, Any]:
        async with Client(create_mcp_server(InventoryIndexConfig(output))) as client:
            try:
                await client.read_resource("kodfc://datasets/not-present/local-input-template")
            except MCPError as error:
                assert "DATASET_NOT_FOUND" in error.message
            else:
                raise AssertionError("없는 항목의 템플릿이 성공으로 반환되었습니다.")
            resource = await client.read_resource(
                f"kodfc://datasets/{dataset_id}/local-input-template"
            )
            return cast(dict[str, Any], json.loads(resource.contents[0].text))

    document = asyncio.run(read_template())
    assert document["plannable"] is True and document["missing_catalog_fields"] == []
    template = document["template"]
    assert template["source"] == {
        key: entries[0]["source"][key] for key in ("id", "source_dataset_id", "dataset_url")
    }
    assert template["rights_evidence_urls"] == [] and template["permitted_actions"] == []

    fixture = Path(__file__).parent / "fixtures/local-input/input.synthetic.csv"
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    raw = fixture.read_bytes()
    (inputs / fixture.name).write_bytes(raw)
    template.update(
        version="synthetic-v1",
        input={
            "path": fixture.name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw),
        },
        permitted_actions=["profile"],
        rights_evidence_urls=["https://example.org/synthetic-rights"],
    )
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps(template, ensure_ascii=False))
    jobs = tmp_path / "jobs"
    plan = [
        "workflow",
        "plan",
        "--job-root",
        str(jobs),
        "--inventory-index",
        str(output),
        "--contract",
        str(contract),
        "--allowed-root",
        str(inputs),
    ]
    capsys.readouterr()  # 색인 생성 진행 출력은 비운다.
    assert main(plan) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["status"] == "planned"
    run = ["workflow", "run", "--job-root", str(jobs), "--job-id", planned["job_id"]]
    assert main([*run, "--allow-local-processing"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "succeeded"


def test_index_can_migrate_snapshots_to_inventory_tier(repository_root: Path) -> None:
    report, entries = make_report(repository_root)
    before = {
        path: path.read_bytes() for path in repository_root.glob("batch-*/part-001/catalog/*.jsonl")
    }
    output = repository_root / "index"
    manifest = build_index(repository_root, [report], output, migrate_tier="inventory")
    assert manifest["catalog_migration"] == {"to_schema_version": "0.2.0", "tier": "inventory"}
    assert {path: path.read_bytes() for path in before} == before
    service = IndexedCatalogService(InventoryIndexConfig(output))
    page = service.search_datasets(limit=2)
    assert [item["dataset_id"] for item in page["items"]] == [e["dataset_id"] for e in entries]
    for item in page["items"]:
        assert item["schema_version"] == "0.2.0" and item["tier"] == "inventory"
        assert item["access"]["basis"] in {"provider_declared", "unknown"}
    assert service.search_datasets(tier="inventory")["total"] == 2
    assert service.search_datasets(tier="curated")["total"] == 0
    plain = repository_root / "plain-index"
    assert "catalog_migration" not in build_index(repository_root, [report], plain)


def test_interrupted_build_resumes_to_the_same_index(repository_root: Path) -> None:
    report, entries = make_report(repository_root)
    whole = repository_root / "whole"
    expected = build_index(repository_root, [report], whole, migrate_tier="inventory")
    output = repository_root / "resumed"
    phases = []
    result = build_index(
        repository_root, [report], output, migrate_tier="inventory", time_budget_seconds=0
    )
    while result.get("status") == "in_progress":
        phases.append((result["phase"], result["snapshots_done"]))
        assert not (output / "manifest.json").exists()
        with pytest.raises(KODFCError, match="INDEX_INVALID"):
            IndexedCatalogService(InventoryIndexConfig(output))
        result = build_index(
            repository_root,
            [report],
            output,
            migrate_tier="inventory",
            resume=True,
            time_budget_seconds=0,
        )
    assert phases == [
        ("snapshots", 1),
        ("search_index", 2),
        ("search_index", 2),
        ("search_index", 2),
        ("finalize", 2),
    ]
    for key in ("records", "linked_cards", "snapshots", "inputs", "snapshot_scope"):
        assert result[key] == expected[key]
    assert not (output / ".build.lock").exists()
    resumed = IndexedCatalogService(InventoryIndexConfig(output))
    original = IndexedCatalogService(InventoryIndexConfig(whole))
    assert resumed.search_datasets(limit=2) == original.search_datasets(limit=2)
    assert resumed.search_datasets(query="한국어") == original.search_datasets(query="한국어")
    assert resumed._fts and original._fts
    with pytest.raises(KODFCError, match="INDEX_CONFLICT"):
        build_index(repository_root, [report], output, migrate_tier="inventory", resume=True)
    assert len(entries) == result["records"]


def test_resume_rejects_changed_plan_or_snapshot(repository_root: Path) -> None:
    report, _ = make_report(repository_root)
    output = repository_root / "partial"
    first = build_index(repository_root, [report], output, time_budget_seconds=0)
    assert first["status"] == "in_progress" and first["snapshots_done"] == 1
    with pytest.raises(KODFCError, match="INDEX_CONFLICT"):
        build_index(repository_root, [report], output, migrate_tier="inventory", resume=True)
    with pytest.raises(KODFCError, match="INDEX_INVALID"):
        build_index(repository_root, [report], repository_root / "missing", resume=True)
    catalog = repository_root / "batch-0/part-001/catalog/datasets.jsonl"
    catalog.write_text(
        catalog.read_text(encoding="utf-8").replace("예시", "변경"), encoding="utf-8"
    )
    # 이미 넣은 snapshot이 바뀌면 계획 계산이나 완료 기록 재확인 단계에서 거부한다.
    with pytest.raises((KODFCError, RuntimeError)):
        build_index(repository_root, [report], output, resume=True)


def test_resume_rebuilds_search_table_left_by_an_interrupted_run(repository_root: Path) -> None:
    report, entries = make_report(repository_root)
    output = repository_root / "interrupted"
    result = build_index(repository_root, [report], output, time_budget_seconds=0)
    while result["phase"] == "snapshots":
        result = build_index(repository_root, [report], output, resume=True, time_budget_seconds=0)
    assert result["phase"] == "search_index"
    # 중단된 실행이 남긴 상태: DDL은 커밋됐지만 채우기는 롤백되어 빈 검색 표만 있다.
    with closing(sqlite3.connect(output / "catalog.sqlite")) as db:
        db.execute(
            "CREATE VIRTUAL TABLE datasets_fts USING fts5(search_text, content='datasets', "
            "content_rowid='rowid', tokenize='trigram case_sensitive 1')"
        )
        db.commit()
        assert not index_module._search_index_consistent(db, len(entries))
    build_index(repository_root, [report], output, resume=True)
    service = IndexedCatalogService(InventoryIndexConfig(output))
    assert service._fts
    assert service.search_datasets(query="한국어")["items"] == search_catalog(
        entries, query="한국어"
    )


def test_cached_verification_skips_unchanged_files_and_rechecks_changed_ones(
    repository_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import kodfc.inventory_index as module

    report, _ = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    cache_dir = repository_root / "cache"
    calls: list[Path] = []
    original = module._database_fingerprint

    def counting(root: Path) -> tuple[dict[str, object], tuple[int, ...]]:
        calls.append(root)
        return original(root)

    monkeypatch.setattr(module, "_database_fingerprint", counting)
    config = InventoryIndexConfig(output, verification="cached", cache_dir=cache_dir)

    first = IndexedCatalogService(config)
    assert len(calls) == 1 and (cache_dir / "index-verification.json").is_file()
    second = IndexedCatalogService(config)
    assert len(calls) == 1
    assert second.get_catalog_status() == first.get_catalog_status()

    # 기본값(always)은 캐시가 있어도 매번 전체를 대조한다.
    IndexedCatalogService(InventoryIndexConfig(output, cache_dir=cache_dir))
    assert len(calls) == 2

    # 내용이 바뀌면(크기·시각 변화) 캐시를 믿지 않고 전체를 대조해 거부한다.
    database = output / "catalog.sqlite"
    payload = bytearray(database.read_bytes())
    payload[-1] ^= 0xFF
    database.write_bytes(bytes(payload))
    with pytest.raises(KODFCError, match="INDEX_INVALID"):
        IndexedCatalogService(config)
    assert len(calls) == 3

    with pytest.raises(ValueError, match="verification"):
        InventoryIndexConfig(output, verification="never")


def test_cached_verification_ignores_a_cache_for_another_manifest(
    repository_root: Path,
) -> None:
    report, _ = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    cache_dir = repository_root / "cache"
    config = InventoryIndexConfig(output, verification="cached", cache_dir=cache_dir)
    IndexedCatalogService(config)
    cache_path = cache_dir / "index-verification.json"
    document = json.loads(cache_path.read_text("utf-8"))
    document[str(output.resolve())]["manifest_sha256"] = "0" * 64
    cache_path.write_text(json.dumps(document), "utf-8")
    # 캐시가 맞지 않으면 전체 대조로 돌아가고, 색인이 멀쩡하면 그대로 열린다.
    assert IndexedCatalogService(config).get_catalog_status()["is_valid"] is True
    cache_path.write_text("not json", "utf-8")
    assert IndexedCatalogService(config).get_catalog_status()["is_valid"] is True


def test_untrusted_or_unreadable_cache_falls_back_to_full_verification(
    repository_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import kodfc.inventory_index as module

    report, _ = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    cache_dir = repository_root / "cache"
    config = InventoryIndexConfig(output, verification="cached", cache_dir=cache_dir)
    IndexedCatalogService(config)
    cache_path = cache_dir / "index-verification.json"
    calls: list[Path] = []
    original = module._database_fingerprint

    def counting(root: Path) -> tuple[dict[str, object], tuple[int, ...]]:
        calls.append(root)
        return original(root)

    monkeypatch.setattr(module, "_database_fingerprint", counting)
    IndexedCatalogService(config)
    assert calls == []
    # 다른 사용자가 고칠 수 있는 기록은 믿지 않는다.
    cache_path.chmod(0o666)
    IndexedCatalogService(config)
    assert len(calls) == 1
    # 깊게 중첩된 기록이나 홈 폴더를 알 수 없는 계정에서도 서버는 뜬다.
    cache_path.chmod(0o600)
    cache_path.write_text("[" * 100_000, "utf-8")
    IndexedCatalogService(config)
    assert len(calls) == 2

    def no_home() -> Path:
        raise RuntimeError("no home")

    monkeypatch.setattr(module.Path, "home", staticmethod(no_home))
    monkeypatch.delenv("KODFC_CACHE_DIR", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    homeless = InventoryIndexConfig(output, verification="cached")
    assert IndexedCatalogService(homeless).get_catalog_status()["is_valid"] is True


def test_verify_index_command_primes_the_cache_and_server_opens_the_index_once(
    repository_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import kodfc.inventory_index as module
    from kodfc.cli import main as cli_main

    report, _ = make_report(repository_root)
    output = repository_root / "index"
    build_index(repository_root, [report], output)
    monkeypatch.setenv("KODFC_CACHE_DIR", str(repository_root / "cache"))
    assert cli_main(["mcp", "verify-index", "--inventory-index", str(output)]) == 0
    assert "검증을 마쳤습니다" in capsys.readouterr().out
    assert (repository_root / "cache" / "index-verification.json").is_file()

    opened: list[object] = []
    original = module.IndexedCatalogService.__init__

    def counting(self: object, config: InventoryIndexConfig) -> None:
        opened.append(config)
        original(self, config)  # type: ignore[arg-type]

    monkeypatch.setattr(module.IndexedCatalogService, "__init__", counting)
    import kodfc.mcp_server as server_module

    captured: dict[str, object] = {}

    def fake_run(config: object, workbench: object, *, backend: object) -> None:
        captured["server"] = server_module.create_mcp_server(
            config,
            workbench,
            backend=backend,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(server_module, "run_mcp_server", fake_run)
    arguments = ["--inventory-index", str(output), "--workspace", str(repository_root / "ws")]
    assert server_module.main(arguments) == 0
    assert len(opened) == 1 and captured["server"] is not None
