"""오래 걸리는 작업을 도구 호출과 분리해 실행하는 작업 관리자.

MCP 호스트는 도구 호출 하나에 시간 제한을 둔다(예: 60초). 내려받기·프로파일·공개 준비·업로드는
그보다 오래 걸릴 수 있으므로 서버 안의 작업 스레드에서 실행하고, 도구는 ``job_id``와 상태를
돌려준다. 작업이 짧으면 호출자가 준 대기 시간 안에 끝나 결과가 함께 돌아간다.

작업 기록은 작업공간 ``jobs/``에 남긴다. 서버가 작업 중에 끝나면 다음 시작 때 그 기록을
``interrupted``로 바꾼다. 실행 중·성공으로 방치하지 않는다.
"""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from kodfc.errors import KODFCError
from kodfc.http import Activity, use_activity

JOB_STATES: Final[tuple[str, ...]] = (
    "running",
    "succeeded",
    "failed",
    "cancelled",
    "interrupted",
)
FINISHED_STATES: Final[frozenset[str]] = frozenset(JOB_STATES) - {"running"}
MAX_RUNNING_JOBS: Final[int] = 2
MAX_WAIT_SECONDS: Final[float] = 50.0
MAX_KEPT_RECORDS: Final[int] = 200
_JOB_ID = re.compile(r"^[0-9a-f]{16}$")


@dataclass(slots=True)
class Job:
    job_id: str
    kind: str
    summary: dict[str, Any]
    state: str = "running"
    created_at: str = ""
    finished_at: str | None = None
    result: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    cancel_requested: bool = False
    pid: int = field(default_factory=os.getpid)
    activity: Activity = field(default_factory=Activity, repr=False)
    done: threading.Event = field(default_factory=threading.Event, repr=False)
    dedupe_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "kind": self.kind,
            "state": self.state,
            "summary": self.summary,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "progress": {"bytes_received": self.activity.bytes_received},
            "cancel_requested": self.cancel_requested,
            "result": self.result,
            "error": self.error,
        }


class JobManager:
    """작업을 스레드에서 실행하고 상태를 기록한다."""

    def __init__(self, directory: Path, *, max_running: int = MAX_RUNNING_JOBS) -> None:
        self._directory = directory
        self._max_running = max_running
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        try:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as error:
            raise KODFCError("WORKSPACE_UNAVAILABLE: 작업 기록 폴더를 만들 수 없습니다.") from error
        self._mark_interrupted()

    def submit(
        self,
        kind: str,
        summary: Mapping[str, Any],
        run: Callable[[], dict[str, Any]],
        *,
        dedupe_key: str | None = None,
    ) -> Job:
        """작업을 시작한다. 같은 ``dedupe_key``의 작업이 실행 중이면 그 작업을 돌려준다."""

        with self._lock:
            running = [job for job in self._jobs.values() if job.state == "running"]
            if dedupe_key is not None:
                for job in running:
                    if job.dedupe_key == dedupe_key:
                        return job
            if len(running) >= self._max_running:
                raise KODFCError(
                    f"JOB_LIMIT_REACHED: 동시에 실행할 수 있는 작업은 {self._max_running}개입니다. "
                    "get_job으로 진행 중인 작업이 끝나기를 기다린 뒤 다시 시도하세요."
                )
            job = Job(
                job_id=uuid.uuid4().hex[:16],
                kind=kind,
                summary=dict(summary),
                created_at=_now(),
                dedupe_key=dedupe_key,
            )
            self._jobs[job.job_id] = job
            self._save(job)
        thread = threading.Thread(
            target=self._run, args=(job, run), name=f"kodfc-job-{job.job_id}", daemon=True
        )
        thread.start()
        return job

    def get(self, job_id: str, *, wait_seconds: float = 0.0) -> dict[str, Any]:
        """작업 상태를 돌려준다. ``wait_seconds`` 동안 끝나기를 기다릴 수 있다."""

        if not 0 <= wait_seconds <= MAX_WAIT_SECONDS:
            raise KODFCError(
                f"INVALID_WAIT: wait_seconds는 0 이상 {MAX_WAIT_SECONDS:g} 이하여야 합니다."
            )
        job = self._jobs.get(_checked(job_id))
        if job is None:
            return self._load(job_id)
        if wait_seconds:
            job.done.wait(wait_seconds)
        with self._lock:
            return job.to_dict()

    def cancel(self, job_id: str) -> dict[str, Any]:
        """취소를 요청한다.

        내려받기는 다음 조각이나 다음 요청에서 멈춘다. 중간에 멈출 지점이 없는 작업(프로파일,
        업로드)은 끝까지 실행되고 결과가 그대로 남는다. 이미 끝난 일을 취소됐다고 하지 않는다.
        """

        job = self._jobs.get(_checked(job_id))
        if job is None:
            return self._load(job_id)
        with self._lock:
            if job.state == "running":
                job.cancel_requested = True
                job.activity.cancel()
            return job.to_dict()

    def recent(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda job: job.created_at, reverse=True)
            return [
                {key: value for key, value in job.to_dict().items() if key != "result"}
                for job in jobs[:limit]
            ]

    def _run(self, job: Job, run: Callable[[], dict[str, Any]]) -> None:
        state, result, error = "succeeded", None, None
        try:
            with use_activity(job.activity):
                result = run()
        except KODFCError as raised:
            cancelled = raised.code == "JOB_CANCELLED" or job.activity.cancelled
            state = "cancelled" if cancelled else "failed"
            error = {"code": raised.code or "KODFC_ERROR", "message": raised.detail}
        except Exception as raised:
            # 예상하지 못한 예외의 문구에는 경로 등이 섞일 수 있어 종류만 남긴다.
            state = "failed"
            error = {
                "code": "INTERNAL_ERROR",
                "message": f"예상하지 못한 오류가 났습니다({type(raised).__name__}).",
            }
        with self._lock:
            job.state, job.result, job.error = state, result, error
            job.finished_at = _now()
            self._save(job)
        job.done.set()

    def _path(self, job_id: str) -> Path:
        return self._directory / f"{job_id}.json"

    def _save(self, job: Job) -> None:
        document = {**job.to_dict(), "pid": job.pid}
        payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        temporary = self._path(job.job_id).with_suffix(".tmp")
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(temporary, self._path(job.job_id))
        except OSError:
            # 기록을 못 남겨도 작업 자체는 계속한다. 상태는 이 프로세스 안에서 조회할 수 있다.
            return

    def _load(self, job_id: str) -> dict[str, Any]:
        try:
            document = json.loads(self._path(job_id).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise KODFCError(
                "JOB_NOT_FOUND: 해당 작업이 없습니다. 작업을 시작한 도구가 돌려준 job_id를 쓰세요."
            ) from error
        if not isinstance(document, dict) or document.get("state") not in JOB_STATES:
            raise KODFCError("JOB_NOT_FOUND: 작업 기록 형식이 올바르지 않습니다.")
        document.pop("pid", None)
        return document

    def _mark_interrupted(self) -> None:
        """이전 서버가 실행 중으로 남긴 기록을 정리하고 오래된 기록을 지운다."""

        try:
            paths = sorted(self._directory.glob("*.json"), key=lambda path: path.stat().st_mtime)
        except OSError:
            return
        for path in paths[:-MAX_KEPT_RECORDS] if len(paths) > MAX_KEPT_RECORDS else []:
            path.unlink(missing_ok=True)
        for path in paths[-MAX_KEPT_RECORDS:]:
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(document, dict) or document.get("state") != "running":
                continue
            if _alive(document.get("pid")):
                continue
            document.update(
                {
                    "state": "interrupted",
                    "finished_at": _now(),
                    "error": {
                        "code": "JOB_INTERRUPTED",
                        "message": "서버가 작업 중에 종료됐습니다. 작업을 다시 시작하세요.",
                    },
                }
            )
            try:
                path.write_text(
                    json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
            except OSError:
                continue


def _checked(job_id: str) -> str:
    if not _JOB_ID.match(job_id):
        raise KODFCError("JOB_NOT_FOUND: job_id는 작업을 시작한 도구가 돌려준 값이어야 합니다.")
    return job_id


def _alive(pid: object) -> bool:
    if not isinstance(pid, int) or pid <= 0 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
