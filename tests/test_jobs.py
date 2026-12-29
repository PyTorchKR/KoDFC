from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

import pytest
from provider_fakes import FakeOpener, FakeResponse

from kodfc.errors import KODFCError
from kodfc.http import Activity, HttpClient, HttpRequest, use_activity
from kodfc.jobs import JobManager


def test_short_job_returns_result_within_wait(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")
    job = manager.submit("profile", {"location": "@x"}, lambda: {"record_count": 3})
    done = manager.get(job.job_id, wait_seconds=5)
    assert (done["state"], done["result"], done["error"]) == (
        "succeeded",
        {"record_count": 3},
        None,
    )
    saved = json.loads((tmp_path / "jobs" / f"{job.job_id}.json").read_text("utf-8"))
    assert saved["state"] == "succeeded" and saved["pid"] == os.getpid()
    assert manager.recent()[0]["job_id"] == job.job_id and "result" not in manager.recent()[0]


def test_recent_lists_newest_first_even_within_one_second(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 기록 시각은 초 단위다. 같은 초에 만든 작업도 나중 것이 먼저 나오고, 개수 제한은 오래된
    # 작업부터 잘라야 한다.
    monkeypatch.setattr("kodfc.jobs._now", lambda: "2026-12-29T00:00:00+00:00")
    manager = JobManager(tmp_path / "jobs")
    kinds = [f"job{index}" for index in range(12)]
    for kind in kinds:
        manager.get(manager.submit(kind, {}, dict).job_id, wait_seconds=5)
    assert [job["kind"] for job in manager.recent()] == kinds[:1:-1]
    assert [job["kind"] for job in manager.recent(limit=1)] == ["job11"]


def test_long_job_reports_running_then_finishes_and_dedupes(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")
    release = threading.Event()

    def run() -> dict[str, Any]:
        release.wait(10)
        return {"ok": True}

    first = manager.submit("download", {"ref": "a:1"}, run, dedupe_key="download:a:1")
    again = manager.submit("download", {"ref": "a:1"}, run, dedupe_key="download:a:1")
    assert again.job_id == first.job_id
    assert manager.get(first.job_id, wait_seconds=0.05)["state"] == "running"
    other = manager.submit("download", {"ref": "a:2"}, run, dedupe_key="download:a:2")
    with pytest.raises(KODFCError, match="JOB_LIMIT_REACHED"):
        manager.submit("download", {"ref": "a:3"}, run, dedupe_key="download:a:3")
    release.set()
    assert manager.get(first.job_id, wait_seconds=5)["state"] == "succeeded"
    assert manager.get(other.job_id, wait_seconds=5)["state"] == "succeeded"


def test_failures_keep_code_and_hide_unexpected_details(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")

    def known() -> dict[str, Any]:
        raise KODFCError("DOWNLOAD_TOO_LARGE: 상한을 넘습니다.")

    def unknown() -> dict[str, Any]:
        raise RuntimeError("/Users/someone/secret hf_SECRET")

    failed = manager.get(manager.submit("download", {}, known).job_id, wait_seconds=5)
    assert failed["state"] == "failed" and failed["error"]["code"] == "DOWNLOAD_TOO_LARGE"
    crashed = manager.get(manager.submit("profile", {}, unknown).job_id, wait_seconds=5)
    assert crashed["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in json.dumps(crashed, ensure_ascii=False)


def test_cancel_stops_a_download_but_never_relabels_finished_work(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")
    started = threading.Event()
    proceed = threading.Event()

    class SlowBody(FakeResponse):
        def read(self, size: int = -1, /) -> bytes:
            started.set()
            proceed.wait(10)
            return b"x" * 10

    client = HttpClient(["example.kr"], opener=FakeOpener(lambda request: SlowBody(200)))
    target = tmp_path / "file.bin"

    def download() -> dict[str, Any]:
        client.download("https://example.kr/big", target, max_bytes=10_000)
        return {"saved": True}

    job = manager.submit("download", {}, download)
    assert started.wait(5)
    assert manager.cancel(job.job_id)["cancel_requested"] is True
    proceed.set()
    cancelled = manager.get(job.job_id, wait_seconds=5)
    assert cancelled["state"] == "cancelled" and cancelled["error"]["code"] == "JOB_CANCELLED"
    assert not target.exists()

    finished = threading.Event()

    def upload() -> dict[str, Any]:
        finished.wait(10)
        return {"url": "https://huggingface.co/datasets/x/y"}

    publish = manager.submit("publish", {}, upload)
    manager.cancel(publish.job_id)
    finished.set()
    done = manager.get(publish.job_id, wait_seconds=5)
    assert done["state"] == "succeeded" and done["result"]["url"].endswith("x/y")
    assert done["cancel_requested"] is True


def test_records_from_a_dead_server_become_interrupted(tmp_path: Path) -> None:
    directory = tmp_path / "jobs"
    directory.mkdir()
    record = {
        "job_id": "a" * 16,
        "kind": "download",
        "state": "running",
        "pid": 2**22 + 12345,
        "summary": {},
        "created_at": "2026-11-24T00:00:00+00:00",
    }
    (directory / f"{'a' * 16}.json").write_text(json.dumps(record), "utf-8")
    manager = JobManager(directory)
    loaded = manager.get("a" * 16)
    assert loaded["state"] == "interrupted" and loaded["error"]["code"] == "JOB_INTERRUPTED"
    assert "pid" not in loaded
    for bad in ("../x", "zz", "b" * 16):
        with pytest.raises(KODFCError, match="JOB_NOT_FOUND"):
            manager.get(bad)
    with pytest.raises(KODFCError, match="INVALID_WAIT"):
        manager.get("a" * 16, wait_seconds=500)


def test_activity_is_scoped_to_the_job_thread() -> None:
    activity = Activity()
    seen: list[HttpRequest] = []

    def handler(request: HttpRequest) -> FakeResponse:
        seen.append(request)
        return FakeResponse(200, b"ok")

    client = HttpClient(["example.kr"], opener=FakeOpener(handler))
    activity.cancel()
    with use_activity(activity), pytest.raises(KODFCError, match="JOB_CANCELLED"):
        client.get("https://example.kr/x")
    assert seen == []
    assert client.get("https://example.kr/x").body == b"ok"


def test_unserializable_result_still_wakes_waiters(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")
    job = manager.submit("profile", {}, lambda: {"text": "\ud800", "obj": object()})
    done = manager.get(job.job_id, wait_seconds=5)
    assert done["state"] == "succeeded"
    assert json.loads((tmp_path / "jobs" / f"{job.job_id}.json").read_text("ascii"))


def test_cancel_requested_jobs_do_not_block_new_ones_and_real_failures_stay_failures(
    tmp_path: Path,
) -> None:
    manager = JobManager(tmp_path / "jobs", max_running=1)
    release = threading.Event()

    def stuck() -> dict[str, Any]:
        release.wait(10)
        raise KODFCError("PROVIDER_AUTH_FAILED: 거부됨")

    first = manager.submit("download", {}, stuck)
    with pytest.raises(KODFCError, match="JOB_LIMIT_REACHED"):
        manager.submit("profile", {}, lambda: {})
    manager.cancel(first.job_id)
    second = manager.submit("profile", {}, lambda: {"ok": True})
    assert manager.get(second.job_id, wait_seconds=5)["state"] == "succeeded"
    release.set()
    failed = manager.get(first.job_id, wait_seconds=5)
    assert failed["state"] == "failed" and failed["error"]["code"] == "PROVIDER_AUTH_FAILED"


def test_running_record_of_a_server_that_died_later_reads_as_interrupted(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")
    record = {"job_id": "c" * 16, "kind": "download", "state": "running", "pid": 2**22 + 54321}
    (tmp_path / "jobs" / f"{'c' * 16}.json").write_text(json.dumps(record), "utf-8")
    assert manager.get("c" * 16)["state"] == "interrupted"


def test_cancelling_work_that_cannot_stop_does_not_free_a_slot(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs", max_running=2)
    release = threading.Event()

    def profile() -> dict[str, Any]:
        release.wait(10)
        return {}

    for _ in range(2):
        manager.cancel(manager.submit("profile", {}, profile).job_id)
    with pytest.raises(KODFCError, match="JOB_LIMIT_REACHED"):
        manager.submit("profile", {}, profile)
    release.set()


def test_system_exit_inside_a_job_is_recorded_as_failed(tmp_path: Path) -> None:
    manager = JobManager(tmp_path / "jobs")

    def exits() -> dict[str, Any]:
        raise SystemExit(3)

    done = manager.get(manager.submit("profile", {}, exits).job_id, wait_seconds=5)
    assert done["state"] == "failed" and done["error"]["code"] == "INTERNAL_ERROR"


def test_startup_tolerates_odd_entries_in_the_jobs_folder(tmp_path: Path) -> None:
    directory = tmp_path / "jobs"
    (directory / "weird.tmp").mkdir(parents=True)
    (directory / "fresh.tmp").write_text("{}", "utf-8")
    JobManager(directory)
    assert (directory / "fresh.tmp").exists()
