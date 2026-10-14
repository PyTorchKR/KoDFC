from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import runpy
import shutil
import sys
from pathlib import Path

import pytest
from mcp import Client

from kodfc.inventory_index import build_index
from kodfc.mcp_server import create_mcp_server
from kodfc.repository import RepositoryConfig

poc = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "poc_catalog_agent.py"))
snapshot_scope = poc["snapshot_scope"]


def test_poc_requires_completed_unchanged_snapshot_and_preserves_partial_scope(
    tmp_path: Path,
) -> None:
    root = tmp_path / "part-001"
    (root / "catalog").mkdir(parents=True)
    catalog = root / "catalog" / "datasets.jsonl"
    content = b"{}\n"
    catalog.write_bytes(content)
    with pytest.raises(RuntimeError, match="완료 manifest"):
        snapshot_scope(root)
    manifest = {
        "format_version": "0.1.0",
        "source": "synthetic",
        "collected_at": "2026-10-03",
        "input_sha256": "a" * 64,
        "expected_rows": 2,
        "processed_count": 2,
        "accepted_count": 1,
        "rejected_count": 1,
        "status": "partial",
        "shards": [
            {
                "repository_root": root.name,
                "count": 1,
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        ],
    }
    marker = tmp_path / "manifest.json"
    marker.write_text(json.dumps(manifest))
    scope = snapshot_scope(root)
    assert scope["status"] == "partial"
    assert scope["rejected_count"] == 1
    assert scope["collected_at"] == "2026-10-03"
    assert scope["input_sha256"] == "a" * 64
    assert scope["provider_catalog_coverage"] == "not_assessed"
    catalog.write_bytes(b"{ }\n")
    with pytest.raises(RuntimeError, match="지문"):
        snapshot_scope(root)
    catalog.write_bytes(content)
    for invalid in (
        {**manifest, "shards": [{**manifest["shards"][0], "repository_root": "part-002"}]},
        {**manifest, "status": "complete_for_input_snapshot"},
        {**manifest, "accepted_count": 2},
    ):
        marker.write_text(json.dumps(invalid))
        with pytest.raises(RuntimeError, match="manifest 형식"):
            snapshot_scope(root)
    marker.write_text('{"format_version":"0.1.0","format_version":"0.1.0"}')
    with pytest.raises(RuntimeError, match="manifest 형식"):
        snapshot_scope(root)


def test_reference_card_requires_native_identity_and_preserves_separate_urls(
    repository_root: Path,
) -> None:
    entry = json.loads((repository_root / "catalog" / "datasets.jsonl").read_text())

    async def scenario() -> None:
        server = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server) as client:
            get_reference = poc["reference_card"]
            same = await get_reference(client, entry)
            assert same["status"] == "reference_card_available"
            assert same["url_strings_equal"]
            assert same["input_version_match"] == "not_assessed"
            variant = copy.deepcopy(entry)
            variant["source"]["dataset_url"] += "?revision=2"
            different_url = await get_reference(client, variant)
            assert different_url["status"] == "reference_card_available"
            assert not different_url["url_strings_equal"]
            assert different_url["snapshot_dataset_url"] == variant["source"]["dataset_url"]
            assert different_url["reference_dataset_url"] == entry["source"]["dataset_url"]
            assert different_url["card"] == same["card"]
            for key, value in (
                ("id", "aihub"),
                ("source_dataset_id", "OTHER"),
                ("source_dataset_id", " EXAMPLE-001 "),
                ("source_dataset_id", None),
                ("source_dataset_id", ""),
                ("source_dataset_id", " \t"),
            ):
                mismatch = copy.deepcopy(entry)
                mismatch["source"][key] = value
                assert (await get_reference(client, mismatch))["status"] == (
                    "reference_identity_not_verified"
                )
            missing = {**entry, "dataset_id": "does-not-exist"}
            assert (await get_reference(client, missing))["status"] == (
                "reference_dataset_unavailable"
            )
            (repository_root / entry["card_path"]).write_text("dataset_id: invalid\n")
            assert (await get_reference(client, entry))["status"] == "reference_card_unavailable"

    asyncio.run(scenario())


def test_report_selection_checks_source_paths_and_snapshot_integrity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report_path = tmp_path / "report.json"
    batches = []
    for source in ("first", "second"):
        root = tmp_path / source / "part-001"
        (root / "catalog").mkdir(parents=True)
        content = b"{}\n"
        (root / "catalog" / "datasets.jsonl").write_bytes(content)
        manifest = {
            "format_version": "0.1.0",
            "source": source,
            "collected_at": "2026-10-04",
            "input_sha256": "a" * 64,
            "expected_rows": 1,
            "processed_count": 1,
            "accepted_count": 1,
            "rejected_count": 0,
            "status": "complete_for_input_snapshot",
            "shards": [
                {
                    "repository_root": "part-001",
                    "count": 1,
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            ],
        }
        (root.parent / "manifest.json").write_text(json.dumps(manifest))
        batches.append(
            {
                **manifest,
                "manifest_path": f"{source}/manifest.json",
                "shards": [{**manifest["shards"][0], "repository_root": f"{source}/part-001"}],
            }
        )
    report = {"format_version": "0.1.0", "sources": batches}
    report_path.write_text(json.dumps(report))
    select = poc["report_snapshots"]
    assert len(select(tmp_path, report_path)) == 2
    chosen = select(tmp_path, report_path, ["second"])
    assert chosen == [
        (tmp_path / "second" / "part-001", snapshot_scope(tmp_path / "second" / "part-001"))
    ]
    separate_reports = [tmp_path / f"{batch['source']}-report.json" for batch in batches]
    for path, batch in zip(separate_reports, batches, strict=True):
        path.write_text(json.dumps({"format_version": "0.1.0", "sources": [batch]}))
    assert select(tmp_path, separate_reports) == select(tmp_path, report_path)
    assert select(tmp_path, separate_reports, ["second"]) == chosen
    for paths, sources in (
        (separate_reports, ["missing"]),
        ([report_path, separate_reports[0]], None),
        ([*separate_reports, separate_reports[1]], ["second"]),
        ([], None),
    ):
        with pytest.raises(RuntimeError, match="수집 보고서"):
            select(tmp_path, paths, sources)

    async def inspect_selected(root: Path, query: str, card_root: Path | None, **kwargs: object):
        assert root == chosen[0][0] and query == "한국어"
        assert card_root is None and kwargs["expected_scope"] == chosen[0][1]
        return {"source": "second"}

    with monkeypatch.context() as patch:
        patch.setitem(poc["main"].__globals__, "__file__", str(tmp_path / "scripts" / "poc.py"))
        patch.setitem(poc["main"].__globals__, "inspect_catalog", inspect_selected)
        patch.setattr(
            sys,
            "argv",
            [
                "poc_catalog_agent.py",
                "--inventory-report",
                str(separate_reports[0]),
                "--inventory-report",
                str(separate_reports[1]),
                "--source",
                "second",
                "--query",
                "한국어",
            ],
        )
        poc["main"]()
    assert json.loads(capsys.readouterr().out) == {"source": "second"}

    bad = copy.deepcopy(batches[1])
    bad["shards"][0]["sha256"] = "0" * 64
    separate_reports[1].write_text(json.dumps({"format_version": "0.1.0", "sources": [bad]}))
    with pytest.raises(RuntimeError, match="수집 보고서"):
        select(tmp_path, separate_reports, ["second"])
    with pytest.raises(RuntimeError, match="수집 보고서"):
        select(tmp_path, report_path, ["missing"])
    for field, value in (
        ("accepted_count", 2),
        ("accepted_count", True),
        ("input_sha256", "b" * 64),
        ("shards", []),
        ("manifest_path", "../first/manifest.json"),
        ("manifest_path", "/first/manifest.json"),
    ):
        bad = copy.deepcopy(report)
        bad["sources"][0][field] = value
        report_path.write_text(json.dumps(bad))
        with pytest.raises(RuntimeError, match="수집 보고서"):
            select(tmp_path, report_path)
    for path in ("first/../second/part-001", "first//part-001", "first\\part-001"):
        bad = copy.deepcopy(report)
        bad["sources"][0]["shards"][0]["repository_root"] = path
        report_path.write_text(json.dumps(bad))
        with pytest.raises(RuntimeError, match="수집 보고서"):
            select(tmp_path, report_path)
    report_path.write_text(json.dumps(report))
    real = tmp_path / "first"
    moved = tmp_path / "moved"
    real.rename(moved)
    real.symlink_to(moved, target_is_directory=True)
    with pytest.raises(RuntimeError, match="수집 보고서"):
        select(tmp_path, report_path)
    real.unlink()
    moved.rename(real)
    bad = copy.deepcopy(report)
    bad["sources"].append(bad["sources"][0])
    report_path.write_text(json.dumps(bad))
    with pytest.raises(RuntimeError, match="수집 보고서"):
        select(tmp_path, report_path)
    report_path.write_text('{"format_version":"0.1.0","format_version":"0.1.0"}')
    with pytest.raises(RuntimeError, match="수집 보고서"):
        select(tmp_path, report_path)


def test_stdio_reference_keeps_snapshot_unassessed_and_survives_reference_failures(
    repository_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    part = repository_root / "inventory" / "part-001"
    (part / "catalog").mkdir(parents=True)
    (part / "cards").mkdir()
    for name in ("sources.yaml", "taxonomy.yaml"):
        shutil.copyfile(repository_root / "catalog" / name, part / "catalog" / name)
    entry = json.loads((repository_root / "catalog" / "datasets.jsonl").read_text())
    entry.pop("card_path")
    entry["source"]["dataset_url"] += "?revision=2"
    content = (json.dumps(entry, ensure_ascii=False) + "\n").encode()
    (part / "catalog" / "datasets.jsonl").write_bytes(content)
    fingerprint = hashlib.sha256(content).hexdigest()
    manifest = {
        "format_version": "0.1.0",
        "source": "community",
        "collected_at": "2026-10-03",
        "input_sha256": fingerprint,
        "expected_rows": 1,
        "processed_count": 1,
        "accepted_count": 1,
        "rejected_count": 0,
        "status": "complete_for_input_snapshot",
        "shards": [
            {
                "repository_root": part.name,
                "count": 1,
                "bytes": len(content),
                "sha256": fingerprint,
            }
        ],
    }
    (part.parent / "manifest.json").write_text(json.dumps(manifest))
    report_path = repository_root / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "format_version": "0.1.0",
                "sources": [
                    {
                        **manifest,
                        "manifest_path": "inventory/manifest.json",
                        "shards": [
                            {**manifest["shards"][0], "repository_root": "inventory/part-001"}
                        ],
                    }
                ],
            }
        )
    )
    selected, scope = poc["report_snapshots"](repository_root, report_path, ["community"])[0]
    inspect = poc["inspect_catalog"]
    with pytest.raises(RuntimeError, match="선택 이후"):
        asyncio.run(inspect(selected, "한국어", expected_scope={**scope, "accepted_count": 2}))
    result = asyncio.run(inspect(selected, "한국어", repository_root, expected_scope=scope))
    assert result["matches_in_shard"] == 1
    example = result["examples"][0]
    assert example["fitness"] == "not_assessed"
    assert example["model_execution"] == "not_executed"
    assert example["reference_card"]["status"] == "reference_card_available"
    assert not example["reference_card"]["url_strings_equal"]
    assert example["reference_card"]["input_version_match"] == "not_assessed"
    assert result["card_repository_root"] == str(repository_root)
    index_root = repository_root / "index"
    build_index(repository_root, [report_path], index_root)
    indexed = asyncio.run(
        inspect(index_root, "한국어", repository_root, is_index=True, source="community")
    )
    assert indexed["input_index"]["records"] == 1
    assert indexed["input_index"]["snapshots"] == 1
    assert indexed["input_index"]["provider_catalog_coverage"] == "not_assessed"
    assert indexed["matches_in_index"] == 1
    assert indexed["source_filter"] == "community"
    assert indexed["examples"] == result["examples"]
    empty = asyncio.run(inspect(index_root, "", is_index=True, source="missing"))
    assert empty["matches_in_index"] == 0 and empty["examples"] == []

    async def change_index_manifest(*args: object) -> list[dict[str, str]]:
        with (index_root / "manifest.json").open("a") as handle:
            handle.write("\n")
        return [{"status": "reference_timeout"}]

    with monkeypatch.context() as patch:
        patch.setitem(inspect.__globals__, "card_references", change_index_manifest)
        with pytest.raises(RuntimeError, match="카드 참조 중"):
            asyncio.run(inspect(index_root, "한국어", repository_root, is_index=True))
    for error, expected in (
        (TimeoutError(), "reference_timeout"),
        (RuntimeError("reference failed"), "reference_server_unavailable"),
    ):

        async def fail_reference(*args: object, error: Exception = error) -> None:
            raise error

        monkeypatch.setitem(inspect.__globals__, "card_references", fail_reference)
        result = asyncio.run(inspect(part, "한국어", repository_root))
        assert result["matches_in_shard"] == 1
        assert result["examples"][0]["fitness"] == "not_assessed"
        assert result["examples"][0]["reference_card"] == {"status": expected}


def test_index_cli_dispatches_one_server_and_rejects_ambiguous_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def inspect_index(root: Path, query: str, card_root: Path | None, **kwargs: object):
        assert root == tmp_path and query == "인구" and card_root is None
        assert kwargs == {"is_index": True, "source": "community"}
        return {"matches_in_index": 7}

    monkeypatch.setitem(poc["main"].__globals__, "inspect_catalog", inspect_index)
    args = [
        "poc_catalog_agent.py",
        "--inventory-index",
        str(tmp_path),
        "--query",
        "인구",
        "--source",
        "community",
    ]
    monkeypatch.setattr(sys, "argv", args)
    poc["main"]()
    assert json.loads(capsys.readouterr().out) == {"matches_in_index": 7}
    for extra in [["--source", "second"], ["--repository-root", str(tmp_path)]]:
        monkeypatch.setattr(sys, "argv", args + extra)
        with pytest.raises(SystemExit) as error:
            poc["main"]()
        assert error.value.code == 2


def test_index_scope_rejects_missing_unfinished_and_duplicate_manifest(tmp_path: Path) -> None:
    scope = poc["index_scope"]
    with pytest.raises(RuntimeError, match="완료 manifest"):
        scope(tmp_path)
    manifest = tmp_path / "manifest.json"
    for content in [
        '{"kind":"kodfc-inventory-index","format_version":"0.1.0","status":"building"}',
        '{"status":"complete","status":"complete"}',
        "[]",
    ]:
        manifest.write_text(content)
        with pytest.raises(RuntimeError, match="완료 manifest"):
            scope(tmp_path)
