"""네트워크 없이 작업의 실제 프로파일·취소·실패·worker 잠금 복구를 검증한다."""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import pytest

from kodfc.errors import KODFCError
from kodfc.local_input import LocalInputContract, load_input_contract
from kodfc.local_workflow import LocalWorkflow

FIXTURES = Path(__file__).parent / "fixtures/local-input"


def planned(tmp_path: Path) -> tuple[LocalWorkflow, str, Path]:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    path = inputs / "input.synthetic.csv"
    path.write_bytes((FIXTURES / path.name).read_bytes())
    contract = load_input_contract(FIXTURES / "contract.synthetic.json")
    jobs = LocalWorkflow(tmp_path / "jobs")
    result = jobs.plan(
        contract,
        allowed_root=inputs,
        catalog_entry={
            "dataset_id": contract.dataset_id,
            "source": contract.to_document()["source"],
        },
    )
    assert result["status"] == "planned"
    return jobs, result["job_id"], path


def test_real_profile_requires_separate_authorization_and_stays_private(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    with pytest.raises(KODFCError, match="NOT_AUTHORIZED"):
        jobs.run(job_id, authorized=False)
    assert jobs.status(job_id)["attempt"] == 0
    summary = jobs.run(job_id, authorized=True)
    assert summary["status"] == "succeeded"
    assert summary["fitness"] == "not_assessed"
    assert not summary["publication_approved"]
    assert "allowed_root" not in summary and "input" not in summary
    report = json.loads((jobs.root / job_id / "profile-attempt-1.json").read_text())
    assert report["record_count"] == 3
    assert "비공개라벨" not in json.dumps(report, ensure_ascii=False)
    assert jobs.status(job_id) == summary
    with pytest.raises(KODFCError, match="NOT_READY"):
        jobs.run(job_id, authorized=True)
    with pytest.raises(KODFCError, match="RETRY_INVALID"):
        jobs.retry(job_id)


def test_changed_input_fails_and_manual_retry_preserves_history(tmp_path: Path) -> None:
    jobs, job_id, path = planned(tmp_path)
    original = path.read_bytes()
    path.write_text("private content has changed")
    assert jobs.run(job_id, authorized=True)["status"] == "failed"
    state = json.loads((jobs.root / job_id / "state.json").read_text())
    assert state["events"][-1]["event"] == "local_processing_failed"
    assert "private content has changed" not in json.dumps(state)
    path.write_bytes(original)
    assert jobs.retry(job_id)["status"] == "planned"
    summary = jobs.run(job_id, authorized=True)
    assert summary["status"] == "succeeded" and summary["attempt"] == 2


def test_cancel_before_execution_can_be_retried(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    assert jobs.cancel(job_id)["status"] == "cancelled"
    with pytest.raises(KODFCError, match="NOT_READY"):
        jobs.run(job_id, authorized=True)
    jobs.retry(job_id)
    assert jobs.run(job_id, authorized=True)["status"] == "succeeded"


def test_concurrent_cancel_discards_result_and_live_worker_is_not_recovered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import kodfc.local_workflow as module

    jobs, job_id, _ = planned(tmp_path)
    entered, release = threading.Event(), threading.Event()
    original = module.profile_authorized_input

    def slow(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "profile_authorized_input", slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(jobs.run, job_id, authorized=True)
        try:
            assert entered.wait(5)
            cancelled = jobs.cancel(job_id)
            assert cancelled["status"] == "cancel_requested"
            assert cancelled["worker_active"] is True
            assert jobs.status(job_id)["worker_active"] is True
            with pytest.raises(KODFCError, match="BUSY"):
                jobs.retry(job_id)
            with pytest.raises(KODFCError, match="BUSY"):
                jobs.run(job_id, authorized=True)
        finally:
            release.set()
        assert task.result()["status"] == "cancelled"
    assert not list((jobs.root / job_id).glob("profile-attempt-*.json"))


def test_missing_worker_recovery_uses_lock_not_pid_guess(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    with jobs._lock(job_id, "state.lock"):
        state = jobs._read(job_id)
        state["attempt"] = 1
        jobs._save(state, "running", event="local_processing_authorized")
    assert jobs.retry(job_id)["status"] == "planned"
    state = json.loads((jobs.root / job_id / "state.json").read_text())
    assert state["events"][-1]["event"] == "worker_lost_recovered"
    assert jobs.run(job_id, authorized=True)["attempt"] == 2


def test_root_overlap_symlinks_and_untrusted_ids_are_rejected(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    with pytest.raises(KODFCError, match="ID_INVALID"):
        jobs.cancel("../state")
    root_link = tmp_path / "linked"
    root_link.symlink_to(jobs.root, target_is_directory=True)
    with pytest.raises(KODFCError, match="ROOT_INVALID"):
        LocalWorkflow(root_link)
    state = jobs._read(job_id)
    from kodfc.local_input import LocalInputContract

    with pytest.raises(KODFCError, match="ROOT_OVERLAP"):
        jobs.plan(
            LocalInputContract.from_document(state["contract"]),
            allowed_root=tmp_path,
            catalog_entry=state["catalog_entry"],
        )
    (jobs.root / job_id / "worker.lock").symlink_to(tmp_path / "outside")
    with pytest.raises(KODFCError, match="BUSY"):
        jobs.run(job_id, authorized=True)
    assert not (tmp_path / "outside").exists()


def test_cli_lifecycle_and_no_implicit_authorization(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from kodfc.cli import main

    jobs, job_id, _ = planned(tmp_path)
    args = ["--job-root", str(jobs.root), "--job-id", job_id]
    with pytest.raises(SystemExit) as error:
        main(["workflow", "run", *args])
    assert error.value.code == 2
    capsys.readouterr()
    assert main(["workflow", "run", *args, "--allow-local-processing"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "succeeded"
    assert main(["workflow", "status", *args]) == 0
    assert json.loads(capsys.readouterr().out)["result_available_locally"]


@pytest.mark.parametrize("preceding_matches", [0, 50, 100])
def test_real_stdio_agent_plans_then_runs_locally(
    repository_root: Path, tmp_path: Path, preceding_matches: int
) -> None:
    import asyncio
    import runpy

    agent = runpy.run_path(str(Path(__file__).parents[1] / "scripts/poc_workflow_agent.py"))
    entry = json.loads((repository_root / "catalog/datasets.jsonl").read_text())
    entries = [
        entry | {"dataset_id": f"{entry['dataset_id']}-{index}", "card_path": None}
        for index in range(preceding_matches)
    ]
    (repository_root / "catalog/datasets.jsonl").write_text(
        "".join(json.dumps(item) + "\n" for item in [*entries, entry])
    )
    document = load_input_contract(FIXTURES / "contract.synthetic.json").to_document()
    document["dataset_id"] = entry["dataset_id"]
    document["source"] = {key: entry["source"][key] for key in document["source"]}
    inputs = tmp_path / "input-files"
    inputs.mkdir()
    (inputs / "input.synthetic.csv").write_bytes((FIXTURES / "input.synthetic.csv").read_bytes())
    contract_path = tmp_path / "contract.json"
    contract_path.write_text(json.dumps(document))
    for authorized in (False, True):
        result = asyncio.run(
            agent["run"](
                repository_root,
                contract_path,
                inputs,
                tmp_path / "agent-jobs",
                authorized=authorized,
            )
        )
        assert result["job"]["status"] == ("succeeded" if authorized else "planned")
        assert result["raw_rows_sent_to_mcp"] == 0 and result["mcp_tools"] == 6
    # 합성 집계만 검토된 보고서 경로로 옮겨 기존 카드 연결과 호환됨을 확인한다.
    from datetime import date

    from kodfc.card_template import attach_profile_report_to_draft, create_card_draft

    report_relative = f"reports/profiles/{entry['dataset_id']}/synthetic.json"
    report_path = repository_root / report_relative
    report_path.parent.mkdir(parents=True)
    private_report = tmp_path / "agent-jobs" / result["job"]["job_id"] / "profile-attempt-1.json"
    report_path.write_bytes(private_report.read_bytes())
    draft = create_card_draft(entry, reviewer="synthetic-test", reviewed_at=date(2026, 10, 14))
    linked = attach_profile_report_to_draft(
        draft, repository_root=repository_root, report_path=report_relative
    )
    assert linked["review"]["status"] == "draft"
    assert linked["review"]["level"] == "local_profile"


def test_cpu_contract_through_cli_and_stdio(
    repository_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio
    import runpy

    from kodfc.cli import main
    from kodfc.cpu_baseline import load_cpu_contract

    entry = json.loads((repository_root / "catalog/datasets.jsonl").read_text())
    document = load_input_contract(FIXTURES / "contract.synthetic.json").to_document()
    document["dataset_id"] = entry["dataset_id"]
    document["source"] = {key: entry["source"][key] for key in document["source"]}
    inputs = tmp_path / "cpu-inputs"
    inputs.mkdir()
    data = b"month_index,count\n0,10\n1,12\n2,14\n3,16\n4,18\n"
    (inputs / "series.csv").write_bytes(data)
    document["input"] = {
        "path": "series.csv",
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }
    model_path = FIXTURES / "model.synthetic.json"
    jobs = LocalWorkflow(tmp_path / "cpu-jobs")
    with pytest.raises(KODFCError, match="ACTION_NOT_PERMITTED"):
        jobs.plan(
            LocalInputContract.from_document(document),
            allowed_root=inputs,
            catalog_entry=entry,
            model_contract=load_cpu_contract(model_path),
        )
    document["permitted_actions"] = ["cpu_baseline"]
    contract_path = tmp_path / "cpu-contract.json"
    contract_path.write_text(json.dumps(document))
    assert (
        main(
            [
                "workflow",
                "plan",
                "--repository-root",
                str(repository_root),
                "--contract",
                str(contract_path),
                "--model-contract",
                str(model_path),
                "--allowed-root",
                str(inputs),
                "--job-root",
                str(jobs.root),
            ]
        )
        == 0
    )
    planned_job = json.loads(capsys.readouterr().out)
    assert planned_job["action"] == "cpu_baseline"
    assert jobs.run(planned_job["job_id"], authorized=True)["status"] == "succeeded"
    report = json.loads(
        (jobs.root / planned_job["job_id"] / "cpu_baseline-attempt-1.json").read_text()
    )
    assert report["mae"] == 0 and report["input_sha256"] == document["input"]["sha256"]
    agent = runpy.run_path(str(Path(__file__).parents[1] / "scripts/poc_workflow_agent.py"))
    result = asyncio.run(
        agent["run"](
            repository_root,
            contract_path,
            inputs,
            jobs.root,
            model_path=model_path,
            authorized=True,
        )
    )
    assert result["job"]["status"] == "succeeded" and result["job"]["successful_cpu_results"] == 1
    assert result["job"]["llm_calls"] == 0 and result["raw_rows_sent_to_mcp"] == 0


def _state(jobs: LocalWorkflow, job_id: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((jobs.root / job_id / "state.json").read_text()))


def _set_state(jobs: LocalWorkflow, job_id: str, status: str, *, events: int) -> None:
    """실행 경로와 같은 잠금·저장으로 이벤트 수와 상태를 맞춘다."""
    with jobs._lock(job_id, "state.lock"):
        state = jobs._read(job_id)
        state["events"] = [dict(state["events"][0]) for _ in range(events - 1)]
        jobs._save(state, status, event="test_fixture")


def test_cancel_retry_loop_stops_before_history_becomes_unreadable(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    for _ in range(300):
        assert jobs.cancel(job_id)["status"] == "cancelled"
        try:
            jobs.retry(job_id)
        except KODFCError as error:
            assert str(error).startswith("WORKFLOW_RETRY_LIMIT:")
            break
    else:
        pytest.fail("cancel/retry 반복이 한도 없이 계속되었습니다.")
    assert len(_state(jobs, job_id)["events"]) <= 500
    assert jobs.status(job_id)["status"] == "cancelled"
    assert jobs.cancel(job_id)["status"] == "cancelled"


def test_last_permitted_retry_still_runs_to_a_readable_result(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    _set_state(jobs, job_id, "failed", events=496)
    assert jobs.retry(job_id)["status"] == "planned"
    assert jobs.run(job_id, authorized=True)["status"] == "succeeded"
    assert len(_state(jobs, job_id)["events"]) <= 500
    assert jobs.status(job_id)["status"] == "succeeded"

    (tmp_path / "other").mkdir()
    other, other_id, _ = planned(tmp_path / "other")
    _set_state(other, other_id, "failed", events=497)
    before = _state(other, other_id)
    with pytest.raises(KODFCError, match="RETRY_LIMIT"):
        other.retry(other_id)
    assert _state(other, other_id) == before


@pytest.mark.parametrize("stale_status", ["running", "cancel_requested"])
def test_cancel_finishes_job_whose_worker_is_gone(tmp_path: Path, stale_status: str) -> None:
    jobs, job_id, _ = planned(tmp_path)
    with jobs._lock(job_id, "state.lock"):
        state = jobs._read(job_id)
        state["attempt"] = 1
        jobs._save(state, stale_status, event="local_processing_authorized")
    status = jobs.status(job_id)
    assert status["status"] == stale_status
    assert status["worker_active"] is False

    cancelled = jobs.cancel(job_id)
    assert cancelled["status"] == "cancelled"
    assert cancelled["worker_active"] is False
    assert _state(jobs, job_id)["events"][-1]["event"] == "worker_lost_cancelled"
    assert not list((jobs.root / job_id).glob("profile-attempt-*.json"))
    assert jobs.retry(job_id)["status"] == "planned"
    assert jobs.run(job_id, authorized=True)["attempt"] == 2


def test_status_never_reads_a_half_replaced_state(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    stop = threading.Event()

    def rewrite() -> int:
        writes = 0
        while not stop.is_set():
            with jobs._lock(job_id, "state.lock"):
                state = jobs._read(job_id)
                state["events"] = state["events"][:1]
                jobs._save(state, "planned", event="test_rewrite")
            writes += 1
        return writes

    with ThreadPoolExecutor(max_workers=1) as pool:
        writer = pool.submit(rewrite)
        try:
            for _ in range(300):
                assert jobs.status(job_id)["status"] == "planned"
        finally:
            stop.set()
        assert writer.result() > 0


def test_failures_record_fixed_codes_and_retry_clears_them(tmp_path: Path) -> None:
    jobs, job_id, path = planned(tmp_path)
    original = path.read_bytes()
    path.write_text("private content has changed")
    failed = jobs.run(job_id, authorized=True)
    assert failed["status"] == "failed"
    assert failed["error"] == {"code": "LOCAL_INPUT_CHANGED", "retryable": True}
    assert "private content" not in json.dumps(_state(jobs, job_id))
    path.write_bytes(original)
    assert jobs.retry(job_id)["error"] is None
    succeeded = jobs.run(job_id, authorized=True)
    assert succeeded["error"] is None
    assert succeeded["result"]["file"] == "profile-attempt-2.json"


def test_unsupported_input_format_is_reported_without_raw_text(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    raw = b'{"secret": "raw value"}'
    (inputs / "input.json").write_bytes(raw)
    document = load_input_contract(FIXTURES / "contract.synthetic.json").to_document()
    document["input"] = {
        "path": "input.json",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size_bytes": len(raw),
    }
    contract = LocalInputContract.from_document(document)
    jobs = LocalWorkflow(tmp_path / "jobs")
    job = jobs.plan(
        contract,
        allowed_root=inputs,
        catalog_entry={"dataset_id": contract.dataset_id, "source": document["source"]},
    )
    failed = jobs.run(job["job_id"], authorized=True)
    assert failed["status"] == "failed"
    assert failed["error"]["code"] in {"PROFILE_INPUT_REJECTED", "LOCAL_INPUT_INVALID"}
    assert failed["error"]["retryable"] is False
    assert "raw value" not in json.dumps(_state(jobs, job["job_id"]))


def test_explicit_action_must_match_model_contract(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    state = jobs._read(job_id)
    contract = LocalInputContract.from_document(state["contract"])
    inputs = Path(state["allowed_root"])
    with pytest.raises(KODFCError, match="WORKFLOW_ACTION_INVALID"):
        jobs.plan(
            contract,
            allowed_root=inputs,
            catalog_entry=state["catalog_entry"],
            action="cpu_baseline",
        )
    with pytest.raises(KODFCError, match="WORKFLOW_ACTION_INVALID"):
        jobs.plan(contract, allowed_root=inputs, catalog_entry=state["catalog_entry"], action="x")
    explicit = jobs.plan(
        contract, allowed_root=inputs, catalog_entry=state["catalog_entry"], action="profile"
    )
    assert explicit["action"] == "profile"


def test_list_and_verified_result(tmp_path: Path) -> None:
    jobs, job_id, _ = planned(tmp_path)
    with pytest.raises(KODFCError, match="WORKFLOW_RESULT_UNAVAILABLE"):
        jobs.result(job_id)
    jobs.run(job_id, authorized=True)
    state = jobs._read(job_id)
    second = jobs.plan(
        LocalInputContract.from_document(state["contract"]),
        allowed_root=Path(state["allowed_root"]),
        catalog_entry=state["catalog_entry"],
    )
    broken = jobs.root / ("f" * 32)
    broken.mkdir(mode=0o700)
    (broken / "state.json").write_text("{}")

    listed = jobs.list_jobs()
    assert listed["job_count"] == 3
    by_id = {job["job_id"]: job for job in listed["jobs"]}
    assert by_id[job_id]["status"] == "succeeded"
    assert by_id[second["job_id"]]["status"] == "planned"
    assert by_id["f" * 32]["error"]["code"] == "WORKFLOW_STATE_INVALID"

    result = jobs.result(job_id)
    assert result["result_document"]["record_count"] == 3
    assert "비공개라벨" not in json.dumps(result, ensure_ascii=False)
    (jobs.root / job_id / "profile-attempt-1.json").write_text("{}")
    with pytest.raises(KODFCError, match="WORKFLOW_RESULT_INVALID"):
        jobs.result(job_id)


def test_cli_list_and_result(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from kodfc.cli import main

    jobs, job_id, _ = planned(tmp_path)
    jobs.run(job_id, authorized=True)
    assert main(["workflow", "list", "--job-root", str(jobs.root)]) == 0
    assert json.loads(capsys.readouterr().out)["jobs"][0]["job_id"] == job_id
    assert main(["workflow", "result", "--job-root", str(jobs.root), "--job-id", job_id]) == 0
    assert json.loads(capsys.readouterr().out)["result_document"]["record_count"] == 3
