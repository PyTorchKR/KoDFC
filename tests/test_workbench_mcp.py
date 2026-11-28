"""워크벤치 서비스와 MCP 도구의 끝에서 끝까지 흐름(합성 제공처 응답)."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client
from provider_fakes import FakeOpener, FakeResponse, json_response

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, HttpRequest
from kodfc.mcp_contract import parse_tool_error
from kodfc.mcp_server import create_mcp_server
from kodfc.providers import create_providers
from kodfc.providers.huggingface import HuggingFaceProvider
from kodfc.repository import RepositoryConfig
from kodfc.secrets import SecretStore
from kodfc.workbench import Workbench, WorkbenchConfig, parse_capabilities
from kodfc.workspace import DataRoot

SHA = "b" * 40
INFO = {
    "id": "synthetic/korean-qa",
    "sha": SHA,
    "author": "synthetic",
    "private": False,
    "gated": False,
    "lastModified": "2026-03-01T00:00:00.000Z",
    "tags": ["license:cc-by-4.0", "language:ko"],
    "cardData": {"license": "cc-by-4.0", "language": ["ko"]},
}
ROWS = b'{"question": "q1", "answer": "a1"}\n{"question": "q2", "answer": "a2"}\n'


def _hf_handler(request: HttpRequest) -> FakeResponse:
    path = urlsplit(request.url).path
    if path == "/api/datasets":
        return json_response([INFO])
    if path == "/api/datasets/synthetic/korean-qa":
        return json_response(INFO)
    if path.endswith(f"/tree/{SHA}"):
        return json_response([{"type": "file", "path": "train.jsonl", "size": len(ROWS)}])
    if path.endswith("/train.jsonl"):
        return FakeResponse(200, ROWS)
    return FakeResponse(404)


class RecordingUploader:
    def __init__(self) -> None:
        self.repos: list[str] = []

    def upload(
        self,
        *,
        repo_id: str,
        private: bool,
        files: Sequence[tuple[Path, str]],
        card: str,
        token: str,
    ) -> str:
        self.repos.append(repo_id)
        return f"https://huggingface.co/datasets/{repo_id}"


def _workbench(
    tmp_path: Path, enable: str | None = "all", uploader: RecordingUploader | None = None
) -> Workbench:
    mine = tmp_path / "mine"
    mine.mkdir(exist_ok=True)
    (mine / "notes.csv").write_text("text,label\n가,a\n나,b\n", "utf-8")
    secrets = SecretStore(env={"HF_TOKEN": "hf_SECRET"}, config_dir=tmp_path / "cfg")
    providers = create_providers(secrets)
    providers["huggingface"] = HuggingFaceProvider(
        secrets, HttpClient(["huggingface.co"], opener=FakeOpener(_hf_handler))
    )
    config = WorkbenchConfig(
        workspace_root=tmp_path / "ws",
        data_roots=(DataRoot("mine", mine.resolve()),),
        capabilities=parse_capabilities(enable),
    )
    return Workbench(config, secrets=secrets, providers=providers, uploader=uploader)


def test_capabilities_parse_and_validate(tmp_path: Path) -> None:
    assert parse_capabilities(None) == {"network"}
    assert parse_capabilities("all") == {"network", "download", "publish"}
    assert parse_capabilities("none") == frozenset()
    with pytest.raises(KODFCError, match="INVALID_CAPABILITY"):
        WorkbenchConfig(tmp_path, capabilities=frozenset({"root"}))
    for alone in ("download", "publish"):
        with pytest.raises(KODFCError, match="INVALID_CAPABILITY"):
            WorkbenchConfig(tmp_path, capabilities=frozenset({alone}))


def test_capability_gates_are_enforced_in_the_service(tmp_path: Path) -> None:
    offline = _workbench(tmp_path, "none")
    for action in (
        lambda: offline.search_live("korean"),
        lambda: offline.get_live_dataset("huggingface:synthetic/korean-qa"),
        lambda: offline.download_dataset("huggingface:synthetic/korean-qa"),
        lambda: offline.publish_dataset("0" * 16, confirm=True),
    ):
        with pytest.raises(KODFCError, match="CAPABILITY_DISABLED"):
            action()
    assert offline.profile_data("@mine/notes.csv")["record_count"] == 2

    default = _workbench(tmp_path, None)
    assert default.search_live("korean", providers=["huggingface"])["results"]
    with pytest.raises(KODFCError, match="CAPABILITY_DISABLED"):
        default.download_dataset("huggingface:synthetic/korean-qa")


def test_search_reports_per_provider_errors_without_failing(tmp_path: Path) -> None:
    result = _workbench(tmp_path).search_live("korean", providers=["huggingface", "kosis"])
    assert [item["provider"] for item in result["results"]] == ["huggingface"]
    assert result["errors"] == [
        {
            "provider": "kosis",
            "code": "PROVIDER_AUTH_REQUIRED",
            "message": result["errors"][0]["message"],
        }
    ]
    assert "hf_SECRET" not in json.dumps(result, ensure_ascii=False)


def test_full_flow_through_mcp_tools(tmp_path: Path) -> None:
    uploader = RecordingUploader()
    workbench = _workbench(tmp_path, uploader=uploader)

    async def call(client: Client, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await client.call_tool(name, arguments)
        assert not result.is_error, result.content
        assert result.structured_content is not None
        return result.structured_content

    async def scenario() -> None:
        async with Client(create_mcp_server(workbench=workbench)) as client:
            listed = await client.list_tools()
            assert len(listed.tools) == 13
            assert {tool.name for tool in listed.tools} >= {
                "get_setup_status",
                "search_live",
                "get_live_dataset",
                "list_dataset_files",
                "download_dataset",
                "list_workspace",
                "profile_data",
                "preview_data",
                "assess_fit",
                "prepare_publication",
                "publish_dataset",
            }
            status = await call(client, "get_setup_status", {})
            hub = next(p for p in status["providers"] if p["provider"] == "huggingface")
            assert hub["key_configured"] is True and "hf_SECRET" not in json.dumps(status)
            assert status["capabilities"] == {"network": True, "download": True, "publish": True}

            # 가짜 opener를 붙인 제공처만 검색한다. 생략하면 나머지 제공처가 실제 주소를 부른다.
            found = await call(
                client, "search_live", {"query": "korean qa", "providers": ["huggingface"]}
            )
            assert [item["provider"] for item in found["results"]] == ["huggingface"]
            ref = found["results"][0]["items"][0]["ref"]
            assert ref == "huggingface:synthetic/korean-qa"

            spec = {
                "goal": "한국어 QA 미세조정",
                "requirements": [
                    {"id": "biz", "kind": "commercial_use"},
                    {"id": "cols", "kind": "required_fields", "value": ["question", "answer"]},
                    {"id": "n", "kind": "min_records", "value": 2},
                ],
            }
            before = await call(client, "assess_fit", {"problem_spec": spec, "dataset_ref": ref})
            assert before["conclusion"] == "needs_verification"

            files = await call(client, "list_dataset_files", {"ref": ref})
            assert files["files"][0]["file_id"] == "train.jsonl"
            job = await call(client, "download_dataset", {"ref": ref, "file_ids": ["train.jsonl"]})
            assert job["state"] == "succeeded" and job["next_action"] is None
            again = await call(client, "get_job", {"job_id": job["job_id"]})
            assert again["result"] == job["result"]
            location = job["result"]["location"]
            assert location == "downloads/huggingface/synthetic__korean-qa"
            listing = await call(client, "list_workspace", {})
            assert listing["downloads"][0]["ref"] == ref

            profile = (await call(client, "profile_data", {"location": location}))["result"]
            assert profile["record_count"] == 2
            preview = await call(
                client, "preview_data", {"location": location + "/train.jsonl", "rows": 1}
            )
            assert preview["rows"] == [{"question": "q1", "answer": "a1"}]
            after = await call(
                client,
                "assess_fit",
                {"problem_spec": spec, "dataset_ref": ref, "report_id": profile["report_id"]},
            )
            assert after["conclusion"] == "candidate"

            arguments = {
                "location": location,
                "repo_id": "tester/korean-qa-copy",
                "license": "cc-by-4.0",
                "pretty_name": "합성 QA 사본",
                "description": "합성 자료",
            }
            blocked = (await call(client, "prepare_publication", arguments))["result"]
            assert blocked["ready"] is False
            refused = await client.call_tool(
                "publish_dataset", {"plan_id": blocked["plan_id"], "confirm": True}
            )
            assert refused.is_error
            error = parse_tool_error(refused.content[0].text)  # type: ignore[union-attr]
            assert error is not None and error["code"] == "PUBLICATION_BLOCKED"

            prepared = await call(
                client, "prepare_publication", {**arguments, "rights_confirmed": True}
            )
            ready = prepared["result"]
            unconfirmed = await client.call_tool("publish_dataset", {"plan_id": ready["plan_id"]})
            assert unconfirmed.is_error and uploader.repos == []
            published = await call(
                client, "publish_dataset", {"plan_id": ready["plan_id"], "confirm": True}
            )
            assert published["state"] == "succeeded"
            assert published["result"]["url"].endswith("tester/korean-qa-copy")
            assert uploader.repos == ["tester/korean-qa-copy"]

            hidden = await client.call_tool("preview_data", {"location": "@mine/notes.csv"})
            assert hidden.is_error
            escaped = await client.call_tool("profile_data", {"location": "/etc/passwd"})
            assert escaped.is_error
            too_big = await call(client, "download_dataset", {"ref": ref, "file_ids": ["nope"]})
            assert too_big["state"] == "failed"
            assert too_big["error"]["code"] == "INVALID_FILE_ID"
            assert too_big["error"]["next_action"] is None or too_big["error"]["retryable"] is False
            status = await call(client, "get_setup_status", {})
            assert status["recent_jobs"][0]["kind"] == "download"

    asyncio.run(scenario())


def test_catalog_and_workbench_tools_can_be_served_together(
    repository_root: Path, tmp_path: Path
) -> None:
    async def scenario() -> None:
        server = create_mcp_server(
            RepositoryConfig(repository_root=repository_root), _workbench(tmp_path)
        )
        async with Client(server) as client:
            names = {tool.name for tool in (await client.list_tools()).tools}
            assert {"search_datasets", "search_live", "assess_fit"} <= names
            assert len(names) == 19

    asyncio.run(scenario())
    with pytest.raises(KODFCError, match="SERVER_NOT_CONFIGURED"):
        create_mcp_server()


def test_stdio_server_starts_with_workspace_only(tmp_path: Path) -> None:
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "kodfc.mcp_server", "--workspace", str(tmp_path / "ws"), "--enable", "none"],
        env={"KODFC_CONFIG_DIR": str(tmp_path / "cfg"), "PATH": ""},
    )

    async def scenario() -> None:
        async with Client(stdio_client(parameters)) as client:
            status = await client.call_tool("get_setup_status", {})
            assert status.structured_content is not None
            assert status.structured_content["capabilities"]["network"] is False
            denied = await client.call_tool("search_live", {"query": "korean"})
            assert denied.is_error

    asyncio.run(scenario())


def test_failed_download_leaves_nothing_and_can_be_retried(tmp_path: Path) -> None:
    workbench = _workbench(tmp_path)
    ref = "huggingface:synthetic/korean-qa"
    small = Workbench(
        WorkbenchConfig(
            workspace_root=tmp_path / "ws",
            capabilities=parse_capabilities("all"),
            max_download_bytes=5,
        ),
        secrets=workbench._secrets,
        providers=workbench._providers,
    )
    with pytest.raises(KODFCError, match="DOWNLOAD_TOO_LARGE"):
        small.download_dataset(ref, file_ids=["train.jsonl"])
    folder = tmp_path / "ws" / "downloads" / "huggingface" / "synthetic__korean-qa"
    assert list(folder.iterdir()) == []

    saved = workbench.download_dataset(ref, file_ids=["train.jsonl"])
    assert saved["file_count"] == 1 and (folder / "train.jsonl").is_file()
    assert sorted(p.name for p in folder.iterdir()) == [".kodfc-source.json", "train.jsonl"]
    # 같은 내용을 다시 받으면 이미 받은 것으로 처리한다. 내용이 다른 파일은 덮어쓰지 않는다.
    again = workbench.download_dataset(ref, file_ids=["train.jsonl"])
    assert again["file_count"] == 1
    assert sorted(p.name for p in folder.iterdir()) == [".kodfc-source.json", "train.jsonl"]
    # 같은 이름에 내용이 다른 파일이 있으면 기존 파일은 그대로 두고 새 이름으로 저장한다.
    (folder / "train.jsonl").write_text("손으로 바꾼 내용\n", "utf-8")
    versioned = workbench.download_dataset(ref, file_ids=["train.jsonl"])
    new_name = versioned["files"][0]["path"]
    assert (
        new_name != "train.jsonl" and new_name.startswith("train.") and new_name.endswith(".jsonl")
    )
    assert "받은 시각" in versioned["files"][0]["note"] and versioned["incomplete"] is False
    assert (folder / "train.jsonl").read_text("utf-8") == "손으로 바꾼 내용\n"
    assert (folder / new_name).read_bytes() == ROWS
    manifest = json.loads((folder / ".kodfc-source.json").read_text("utf-8"))
    assert {item["path"] for item in manifest["files"]} == {"train.jsonl", new_name}


def test_profile_of_other_data_cannot_back_a_live_dataset(tmp_path: Path) -> None:
    workbench = _workbench(tmp_path)
    report = workbench.profile_data("@mine/notes.csv")
    spec = {"goal": "g", "requirements": [{"kind": "min_records", "value": 1}]}
    # 사용자가 따로 확보해 데이터 루트에 둔 자료의 프로파일은 받아들인다.
    own = workbench.assess_fit(
        spec, dataset_ref="huggingface:synthetic/korean-qa", report_id=report["report_id"]
    )
    assert own["evidence_used"]["profile_location"] == "@mine/notes.csv"
    # 다른 데이터셋을 받은 위치의 프로파일은 거부하고, 확인하느라 빈 폴더를 만들지 않는다.
    other_dir, other = workbench.workspace.download_dir("kosis", "101:DT_X")
    (other_dir / "x.csv").write_text("a\n1\n", "utf-8")
    foreign = workbench.profile_data(other)
    with pytest.raises(KODFCError, match="REPORT_MISMATCH"):
        workbench.assess_fit(
            spec, dataset_ref="huggingface:synthetic/korean-qa", report_id=foreign["report_id"]
        )
    assert not (tmp_path / "ws" / "downloads" / "huggingface").exists()


def test_reports_of_identical_content_do_not_overwrite_each_other(tmp_path: Path) -> None:
    content = "question,answer\n질문,답변\n"
    shown = tmp_path / "shown"
    hidden = tmp_path / "hidden"
    for folder in (shown, hidden):
        folder.mkdir()
        (folder / "qa.csv").write_text(content, "utf-8")
    workbench = Workbench(
        WorkbenchConfig(
            workspace_root=tmp_path / "ws",
            data_roots=(
                DataRoot("shown", shown.resolve(), preview=True),
                DataRoot("hidden", hidden.resolve()),
            ),
            capabilities=parse_capabilities("all"),
        ),
        secrets=_workbench(tmp_path)._secrets,
        providers=_workbench(tmp_path)._providers,
    )
    plain = workbench.profile_data("@shown/qa.csv")
    # 내용이 같은 파일을 열 이름이 가려지는 위치에서 다시 프로파일해도 앞의 보고서가 남는다.
    masked = workbench.profile_data("@hidden/qa.csv")
    resampled = workbench.profile_data("@shown/qa.csv", sample_size=1)
    assert plain["input_fingerprint"] == masked["input_fingerprint"]
    assert len({plain["report_id"], masked["report_id"], resampled["report_id"]}) == 3
    assert workbench.profile_data("@shown/qa.csv")["report_id"] == plain["report_id"]

    spec = {
        "goal": "g",
        "requirements": [{"kind": "required_fields", "value": ["question", "answer"]}],
    }
    ref = "huggingface:synthetic/korean-qa"
    with_names = workbench.assess_fit(spec, dataset_ref=ref, report_id=plain["report_id"])
    assert with_names["results"][0]["status"] == "met"
    assert with_names["evidence_used"]["profile_location"] == "@shown/qa.csv"
    without = workbench.assess_fit(spec, dataset_ref=ref, report_id=masked["report_id"])
    assert without["results"][0]["status"] == "unknown"
    assert without["evidence_used"]["profile_location"] == "@hidden/qa.csv"


class _OneEntryCatalog:
    """카탈로그 항목 하나만 돌려주는 합성 백엔드."""

    def __init__(self, entries: dict[str, dict[str, Any]]) -> None:
        self._entries = entries

    def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        return self._entries[dataset_id]


def _catalog_entry(dataset_id: str, source_id: str, native_id: str | None) -> dict[str, Any]:
    return {
        "dataset_id": dataset_id,
        "name": {"ko": "합성 항목"},
        "source": {"id": source_id, "source_dataset_id": native_id},
        "modalities": ["text"],
        "languages": ["ko"],
        "access": {"type": "approval_required", "basis": "provider_declared"},
        "license": {"commercial_use": "unknown", "redistribution": "unknown"},
    }


def test_profile_of_other_data_cannot_back_a_catalog_dataset(tmp_path: Path) -> None:
    base = _workbench(tmp_path)
    workbench = Workbench(
        base._config,
        secrets=base._secrets,
        providers=base._providers,
        catalog=_OneEntryCatalog(  # type: ignore[arg-type]
            {
                "aihub-71565": _catalog_entry("aihub-71565", "aihub", "71565"),
                "community-x": _catalog_entry("community-x", "community", "X-1"),
            }
        ),
    )
    spec = {"goal": "g", "requirements": [{"kind": "min_records", "value": 1}]}
    own_dir, own = workbench.workspace.download_dir("aihub", "71565")
    (own_dir / "a.csv").write_text("a\n1\n", "utf-8")
    other_dir, other = workbench.workspace.download_dir("huggingface", "fake/other")
    (other_dir / "b.csv").write_text("b\n1\n2\n", "utf-8")
    own_report = workbench.profile_data(own)["report_id"]
    other_report = workbench.profile_data(other)["report_id"]
    root_report = workbench.profile_data("@mine/notes.csv")["report_id"]

    # 카탈로그 항목의 출처 ID로 받은 위치(downloads/aihub/71565)의 프로파일만 받아들인다.
    matched = workbench.assess_fit(spec, dataset_ref="aihub-71565", report_id=own_report)
    assert matched["evidence_used"]["profile_location"] == own
    with pytest.raises(KODFCError, match="REPORT_MISMATCH: 이 프로파일은 다른 데이터셋"):
        workbench.assess_fit(spec, dataset_ref="aihub-71565", report_id=other_report)
    # 출처가 워크벤치 제공처가 아닌 항목은 받은 자료와 대응시킬 수 없다.
    with pytest.raises(KODFCError, match="REPORT_MISMATCH: 이 카탈로그 항목은"):
        workbench.assess_fit(spec, dataset_ref="community-x", report_id=own_report)
    # 사용자가 데이터 루트에 둔 자료는 사용자가 대응을 정한 것으로 보고 받아들인다.
    for ref in ("aihub-71565", "community-x"):
        accepted = workbench.assess_fit(spec, dataset_ref=ref, report_id=root_report)
        assert accepted["evidence_used"]["profile_location"] == "@mine/notes.csv"


def test_publication_cannot_skip_rights_or_reach_hidden_files(tmp_path: Path) -> None:
    workbench = _workbench(tmp_path)
    workbench.download_dataset("huggingface:synthetic/korean-qa", file_ids=["train.jsonl"])
    arguments = {
        "repo_id": "tester/x",
        "license_id": "cc-by-4.0",
        "pretty_name": "x",
        "description": "x",
    }
    for shallow in ("downloads", "downloads/huggingface"):
        with pytest.raises(KODFCError, match="SOURCE_RECORD_MISSING"):
            workbench.prepare_publication(shallow, **arguments)
    (tmp_path / "mine" / ".env").write_text("TOKEN=secret", "utf-8")
    with pytest.raises(KODFCError, match="INVALID_LOCATION"):
        workbench.prepare_publication("@mine/.env", **arguments)
    plan = workbench.prepare_publication("@mine", **arguments)
    assert [item["path"] for item in plan["files"]] == ["notes.csv"]


def test_tampered_plan_is_rejected(tmp_path: Path) -> None:
    uploader = RecordingUploader()
    workbench = _workbench(tmp_path, uploader=uploader)
    workbench.download_dataset("huggingface:synthetic/korean-qa", file_ids=["train.jsonl"])
    plan = workbench.prepare_publication(
        "downloads/huggingface/synthetic__korean-qa",
        repo_id="tester/x",
        license_id="cc-by-4.0",
        pretty_name="x",
        description="x",
    )
    assert plan["ready"] is False
    path = tmp_path / "ws" / "publications" / f"{plan['plan_id']}.json"
    document = json.loads(path.read_text("utf-8"))
    document["blocking"] = []
    path.write_text(json.dumps(document, ensure_ascii=False), "utf-8")
    with pytest.raises(KODFCError, match="PLAN_NOT_FOUND"):
        workbench.publish_dataset(plan["plan_id"], confirm=True)
    assert uploader.repos == []


def test_unexpected_exceptions_do_not_leak_details(tmp_path: Path) -> None:
    workbench = _workbench(tmp_path)

    def boom(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("/Users/someone/secret/path hf_SECRET")

    workbench.setup_status = boom  # type: ignore[method-assign]

    async def scenario() -> None:
        async with Client(create_mcp_server(workbench=workbench)) as client:
            result = await client.call_tool("get_setup_status", {})
            assert result.is_error
            text = result.content[0].text  # type: ignore[union-attr]
            error = parse_tool_error(text)
            assert error is not None and error["code"] == "INTERNAL_ERROR"
            assert "secret" not in text and "hf_SECRET" not in text

    asyncio.run(scenario())


def test_slow_download_returns_running_job_then_result(tmp_path: Path) -> None:
    import threading

    gate = threading.Event()
    secrets = SecretStore(env={}, config_dir=tmp_path / "cfg")

    def slow(request: HttpRequest) -> FakeResponse:
        if urlsplit(request.url).path.endswith("/train.jsonl"):
            gate.wait(10)
        return _hf_handler(request)

    providers = create_providers(secrets)
    providers["huggingface"] = HuggingFaceProvider(
        secrets, HttpClient(["huggingface.co"], opener=FakeOpener(slow))
    )
    workbench = Workbench(
        WorkbenchConfig(workspace_root=tmp_path / "ws", capabilities=parse_capabilities("all")),
        secrets=secrets,
        providers=providers,
    )
    ref = "huggingface:synthetic/korean-qa"
    running = workbench.start_download(ref, file_ids=["train.jsonl"], wait_seconds=0.1)
    assert running["state"] == "running" and running["result"] is None
    same = workbench.start_download(ref, file_ids=["train.jsonl"], wait_seconds=0)
    assert same["job_id"] == running["job_id"]
    gate.set()
    done = workbench.get_job(running["job_id"], wait_seconds=10)
    assert done["state"] == "succeeded" and done["result"]["file_count"] == 1
    assert done["progress"]["bytes_received"] >= len(ROWS)
    other = workbench.start_download(ref, file_ids=[], wait_seconds=10)
    assert other["job_id"] != running["job_id"]
    with pytest.raises(KODFCError, match="INVALID_WAIT"):
        workbench.start_download(ref, file_ids=["train.jsonl"], wait_seconds=500)


def test_publish_prechecks_happen_before_a_job_is_created(tmp_path: Path) -> None:
    workbench = _workbench(tmp_path, uploader=RecordingUploader())
    with pytest.raises(KODFCError, match="CONFIRMATION_REQUIRED"):
        workbench.start_publish("0" * 16, confirm=False)
    with pytest.raises(KODFCError, match="PLAN_NOT_FOUND"):
        workbench.start_publish("0" * 16, confirm=True)
    assert workbench.setup_status()["recent_jobs"] == []
    no_download = _workbench(tmp_path, None)
    with pytest.raises(KODFCError, match="CAPABILITY_DISABLED"):
        no_download.start_download("huggingface:synthetic/korean-qa")
