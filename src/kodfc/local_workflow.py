"""읽기 전용 MCP 바깥에서 실행하는 로컬 작업의 상태·취소·재시도."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import time
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from kodfc.cpu_baseline import evaluate_cpu_baseline, validate_cpu_contract
from kodfc.errors import KODFCError
from kodfc.json_safety import loads_finite_json, unique_json_object
from kodfc.local_input import LocalInputContract, profile_authorized_input, read_authorized_input
from kodfc.profile_output import write_profile_output
from kodfc.profilers import ProfileConfig
from kodfc.secure_io import read_repository_file

_STATES = {"planned", "running", "cancel_requested", "cancelled", "failed", "succeeded"}
_ACTIVE_STATES = {"running", "cancel_requested"}
_MAX_EVENTS = 500
_MAX_ATTEMPTS = 100
# 실행 한 번은 시작·취소 요청·종료 기록으로 이벤트를 최대 3개 남긴다. 새 주기를 열기 전에
# 이만큼의 여유를 확인해, 저장한 기록이 읽기 상한(_MAX_EVENTS)을 넘지 않게 한다.
_RUN_EVENTS = 3
# 상태 확인이 worker 잠금을 잠깐 잡은 순간과 겹쳐도 바로 BUSY로 판정하지 않는다.
_NONBLOCKING_LOCK_ATTEMPTS = 5
_NONBLOCKING_LOCK_DELAY_SECONDS = 0.02


def _now() -> str:
    return datetime.now(UTC).isoformat()


class LocalWorkflow:
    """명시적으로 지정한 전용 디렉터리에 로컬 작업 이력을 보관한다.

    스케줄러나 MCP 실행 도구가 아니다. run은 호출한 프로세스 안에서 동기 실행하며
    별도 프로세스의 cancel은 결과 게시 전 취소를 요청한다.
    """

    def __init__(self, job_root: Path) -> None:
        try:
            job_root.mkdir(mode=0o700, parents=False, exist_ok=True)
            status = job_root.lstat()
            if not stat.S_ISDIR(status.st_mode) or status.st_mode & 0o077:
                raise ValueError
            self.root = job_root.resolve(strict=True)
        except (OSError, ValueError, RuntimeError):
            raise KODFCError(
                "WORKFLOW_ROOT_INVALID: 부모가 존재하는 전용 비공개 디렉터리(0700)가 필요합니다."
            ) from None

    def _directory(self, job_id: str) -> Path:
        if re.fullmatch(r"[a-f0-9]{32}", job_id) is None:
            raise KODFCError("WORKFLOW_ID_INVALID: 작업 ID가 올바르지 않습니다.")
        directory = self.root / job_id
        try:
            status = directory.lstat()
            if not stat.S_ISDIR(status.st_mode) or status.st_mode & 0o077:
                raise ValueError
        except (OSError, ValueError):
            raise KODFCError("WORKFLOW_NOT_FOUND: 작업을 안전하게 찾을 수 없습니다.") from None
        return directory

    @contextmanager
    def _lock(
        self,
        job_id: str,
        name: str,
        *,
        blocking: bool = True,
        attempts: int = _NONBLOCKING_LOCK_ATTEMPTS,
    ) -> Iterator[Path]:
        directory = self._directory(job_id)
        descriptor = -1
        try:
            descriptor = os.open(
                directory / name,
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
                0o600,
            )
            status = os.fstat(descriptor)
            if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
                raise OSError
            if blocking:
                fcntl.flock(descriptor, fcntl.LOCK_EX)
            else:
                _flock_nonblocking(descriptor, attempts=attempts)
        except OSError:
            if descriptor >= 0:
                os.close(descriptor)
            raise KODFCError(
                "WORKFLOW_BUSY: 다른 실행 중이거나 잠금 파일을 열 수 없습니다."
            ) from None
        try:
            yield directory
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)

    @contextmanager
    def _worker_idle(
        self, job_id: str, *, attempts: int = _NONBLOCKING_LOCK_ATTEMPTS
    ) -> Iterator[bool]:
        """worker 잠금을 잡았으면 True를 주고 블록이 끝날 때까지 유지한다.

        잠금을 잡을 수 없으면 살아 있는 worker가 있다고 보고 False를 준다.
        잠금 파일을 안전하게 열 수 없는 경우도 보수적으로 False다.
        """
        with ExitStack() as stack:
            idle = True
            try:
                stack.enter_context(
                    self._lock(job_id, "worker.lock", blocking=False, attempts=attempts)
                )
            except KODFCError as error:
                if not str(error).startswith("WORKFLOW_BUSY:"):
                    raise
                idle = False
            yield idle

    @staticmethod
    def _ensure_capacity(state: dict[str, Any], events_needed: int) -> None:
        """새 실행 주기를 열 여유가 없으면 기록을 바꾸지 않고 거부한다."""
        if state["attempt"] >= _MAX_ATTEMPTS or len(state["events"]) + events_needed > _MAX_EVENTS:
            raise KODFCError(
                "WORKFLOW_RETRY_LIMIT: 작업 기록 한도에 도달했습니다. "
                "새 계약으로 작업을 계획해야 합니다."
            )

    def _read(self, job_id: str) -> dict[str, Any]:
        _, raw, error = read_repository_file(
            self._directory(job_id), ("state.json",), max_bytes=1024 * 1024
        )
        try:
            if error or raw is None:
                raise ValueError
            state = loads_finite_json(raw, object_pairs_hook=unique_json_object)
            if (
                not isinstance(state, dict)
                or state.get("format_version") != "0.1.0"
                or state.get("job_id") != job_id
                or state.get("status") not in _STATES
                or state.get("action") not in {"profile", "cpu_baseline"}
                or type(state.get("attempt")) is not int
                or not 0 <= state["attempt"] <= _MAX_ATTEMPTS
                or not isinstance(state.get("events"), list)
                or len(state["events"]) > _MAX_EVENTS
            ):
                raise ValueError
            LocalInputContract.from_document(state["contract"])
            if state["action"] == "cpu_baseline":
                validate_cpu_contract(state["model_contract"])
            return state
        except (ValueError, KeyError, TypeError, RecursionError):
            raise KODFCError(
                "WORKFLOW_STATE_INVALID: 작업 기록을 안전하게 읽을 수 없습니다."
            ) from None

    def _save(self, state: dict[str, Any], status: str, *, event: str) -> None:
        if len(state["events"]) >= _MAX_EVENTS:
            # _ensure_capacity가 지키는 불변식이다. 읽을 수 없는 기록을 쓰지 않는다.
            raise KODFCError(
                "WORKFLOW_RETRY_LIMIT: 작업 기록 한도에 도달했습니다. "
                "새 계약으로 작업을 계획해야 합니다."
            )
        state["status"] = status
        state["updated_at"] = _now()
        state["events"].append(
            {
                "event": event,
                "status": status,
                "attempt": state["attempt"],
                "at": state["updated_at"],
            }
        )
        write_profile_output(
            self._directory(state["job_id"]) / "state.json",
            json.dumps(state, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            force=True,
        )

    @staticmethod
    def _summary(state: dict[str, Any], *, worker_active: bool = False) -> dict[str, Any]:
        return {
            **{key: state[key] for key in ("job_id", "status", "action", "attempt", "updated_at")},
            "worker_active": worker_active,
            "result_available_locally": state["status"] == "succeeded",
            "fitness": "not_assessed",
            "network_requests": 0,
            "successful_cpu_results": int(
                state["action"] == "cpu_baseline" and state["status"] == "succeeded"
            ),
            "llm_calls": 0,
            "publication_approved": False,
        }

    def plan(
        self,
        contract: LocalInputContract,
        *,
        allowed_root: Path,
        catalog_entry: Mapping[str, Any],
        model_contract: object | None = None,
    ) -> dict[str, Any]:
        """입력 파일을 읽거나 권리를 승인하지 않고 계획만 기록한다."""
        LocalInputContract.from_document(contract.to_document())
        model = validate_cpu_contract(model_contract) if model_contract is not None else None
        action = "cpu_baseline" if model is not None else "profile"
        if action not in contract.permitted_actions:
            raise KODFCError("WORKFLOW_ACTION_NOT_PERMITTED: 계약이 허용한 작업이 아닙니다.")
        try:
            root = allowed_root.resolve(strict=True)
            if not root.is_dir():
                raise ValueError
        except (OSError, RuntimeError, ValueError):
            raise KODFCError(
                "WORKFLOW_INPUT_ROOT_INVALID: 허용 루트가 올바르지 않습니다."
            ) from None
        if self.root == root or self.root.is_relative_to(root) or root.is_relative_to(self.root):
            raise KODFCError("WORKFLOW_ROOT_OVERLAP: 작업 디렉터리와 입력 루트는 분리해야 합니다.")
        source = catalog_entry.get("source")
        if (
            not isinstance(source, Mapping)
            or catalog_entry.get("dataset_id") != contract.dataset_id
            or any(
                source.get(key) != value for key, value in contract.to_document()["source"].items()
            )
        ):
            raise KODFCError("WORKFLOW_SOURCE_MISMATCH: 카탈로그 출처가 계약과 다릅니다.")
        job_id = uuid4().hex
        (self.root / job_id).mkdir(mode=0o700)
        state: dict[str, Any] = {
            "format_version": "0.1.0",
            "job_id": job_id,
            "action": action,
            "model_contract": model,
            "attempt": 0,
            "allowed_root": str(root),
            "contract": contract.to_document(),
            "catalog_entry": {
                "dataset_id": contract.dataset_id,
                "source": contract.to_document()["source"],
            },
            "events": [],
        }
        self._save(state, "planned", event="planned_without_execution_authorization")
        return self._summary(state)

    def status(self, job_id: str) -> dict[str, Any]:
        """경로·원문·상세 결과를 제외한 상태와 worker 생존 여부를 반환한다.

        저장 중인 기록을 읽지 않도록 상태 잠금 아래에서 읽는다.
        """
        with self._lock(job_id, "state.lock"):
            state = self._read(job_id)
        worker_active = False
        if state["status"] in _ACTIVE_STATES:
            with self._worker_idle(job_id, attempts=1) as idle:
                worker_active = not idle
        return self._summary(state, worker_active=worker_active)

    def cancel(self, job_id: str) -> dict[str, Any]:
        """계획을 취소하거나 진행 중인 결과의 게시를 취소 요청한다.

        진행 중으로 기록됐지만 worker 잠금이 비어 있으면 worker가 사라진 것이므로
        결과 없이 바로 cancelled로 종결한다.
        """
        with self._worker_idle(job_id) as idle, self._lock(job_id, "state.lock"):
            state = self._read(job_id)
            if state["status"] == "planned":
                self._save(state, "cancelled", event="cancel_requested")
            elif state["status"] in _ACTIVE_STATES and idle:
                self._save(state, "cancelled", event="worker_lost_cancelled")
            elif state["status"] == "running":
                self._save(state, "cancel_requested", event="cancel_requested")
            worker_active = state["status"] in _ACTIVE_STATES and not idle
            return self._summary(state, worker_active=worker_active)

    def retry(self, job_id: str) -> dict[str, Any]:
        """종료/실패 작업만 다시 계획한다. 살아 있는 worker의 잠금은 회수하지 않는다."""
        with self._lock(job_id, "worker.lock", blocking=False), self._lock(job_id, "state.lock"):
            state = self._read(job_id)
            if state["status"] not in {"failed", "cancelled", "running", "cancel_requested"}:
                raise KODFCError("WORKFLOW_RETRY_INVALID: 재시도할 상태가 아닙니다.")
            # 재계획 1개와 이어질 실행 한 번의 기록이 모두 들어가야 한다.
            self._ensure_capacity(state, 1 + _RUN_EVENTS)
            event = (
                "worker_lost_recovered"
                if state["status"] in {"running", "cancel_requested"}
                else "retry_planned"
            )
            self._save(state, "planned", event=event)
            return self._summary(state)

    def run(self, job_id: str, *, authorized: bool) -> dict[str, Any]:
        """명시적인 로컬 처리 허용을 받은 작업을 현재 프로세스에서 실행한다."""
        if authorized is not True:
            raise KODFCError("LOCAL_INPUT_NOT_AUTHORIZED: 로컬 작업의 명시적 허용이 필요합니다.")
        with self._lock(job_id, "worker.lock", blocking=False):
            with self._lock(job_id, "state.lock"):
                state = self._read(job_id)
                if state["status"] != "planned":
                    raise KODFCError("WORKFLOW_NOT_READY: 먼저 계획하거나 재시도해야 합니다.")
                self._ensure_capacity(state, _RUN_EVENTS)
                state["attempt"] += 1
                self._save(state, "running", event="local_processing_authorized")
            try:
                contract = LocalInputContract.from_document(state["contract"])
                if state["action"] == "profile":
                    result = profile_authorized_input(
                        contract,
                        config=ProfileConfig(allowed_root=Path(state["allowed_root"])),
                        catalog_entry=state["catalog_entry"],
                        authorized=True,
                    )
                else:
                    data = read_authorized_input(
                        contract,
                        allowed_root=Path(state["allowed_root"]),
                        catalog_entry=state["catalog_entry"],
                        action="cpu_baseline",
                        authorized=True,
                    )
                    result = evaluate_cpu_baseline(data, state["model_contract"])
                    result["input_sha256"] = contract.sha256
                    result["input_version"] = contract.version
                    result["model_contract"] = state["model_contract"]
                content = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
                with self._lock(job_id, "state.lock") as directory:
                    state = self._read(job_id)
                    if state["status"] == "cancel_requested":
                        self._save(state, "cancelled", event="result_discarded_after_cancel")
                    else:
                        name = f"{state['action']}-attempt-{state['attempt']}.json"
                        write_profile_output(directory / name, content)
                        state["result"] = {
                            "file": name,
                            "sha256": hashlib.sha256(content.encode()).hexdigest(),
                        }
                        self._save(state, "succeeded", event="private_result_saved")
            except Exception:
                # 원문 값·개인 경로가 섞일 수 있는 예외 문자열을 상태·CLI에 복사하지 않는다.
                with self._lock(job_id, "state.lock"):
                    state = self._read(job_id)
                    target = "cancelled" if state["status"] == "cancel_requested" else "failed"
                    self._save(state, target, event="local_processing_failed")
            return self._summary(state)


def _flock_nonblocking(descriptor: int, *, attempts: int) -> None:
    """비차단 배타 잠금을 짧게 몇 번 시도한다. 끝내 못 잡으면 BlockingIOError를 낸다."""
    for remaining in range(max(attempts, 1) - 1, -1, -1):
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if remaining == 0:
                raise
            time.sleep(_NONBLOCKING_LOCK_DELAY_SECONDS)
