"""워크벤치 서비스: 실시간 검색 → 받기 → 분석 → 적합성 검토 → 공개.

MCP 도구가 이 서비스를 호출한다(워크벤치용 CLI는 두지 않는다). 네트워크 호출·내려받기·공개는
시작 설정의 권한(``capabilities``)이 켜져 있을 때만 실행한다. 권한 검사는 여기서 하며, 도구
설명이나 스킬 문구에 맡기지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from kodfc import analysis, publish
from kodfc.catalog_backend import CatalogBackend
from kodfc.errors import KODFCError
from kodfc.fit import assess_fit
from kodfc.jobs import JobManager, check_wait
from kodfc.providers import (
    PROVIDER_IDS,
    Provider,
    ProviderDataset,
    SavedFile,
    create_providers,
    split_ref,
)
from kodfc.secrets import SecretStore
from kodfc.workspace import DEFAULT_MAX_DOWNLOAD_BYTES, DataRoot, Workspace

CAPABILITIES: Final[tuple[str, ...]] = ("network", "download", "publish")
DEFAULT_CAPABILITIES: Final[frozenset[str]] = frozenset({"network"})
MAX_DOWNLOAD_BYTES_LIMIT: Final[int] = 1024**4
DEFAULT_LIVE_LIMIT: Final[int] = 10
_MAX_FILE_IDS: Final[int] = 200
_MAX_LISTED_PROVIDER_FILES: Final[int] = 150
_MAX_METADATA_CHARS: Final[int] = 6_000
DEFAULT_WAIT_SECONDS: Final[float] = 20.0
JOBS_DIR: Final[str] = "jobs"
_STALE_STAGING_SECONDS: Final[float] = 6 * 3600


@dataclass(frozen=True, slots=True)
class WorkbenchConfig:
    workspace_root: Path
    data_roots: tuple[DataRoot, ...] = ()
    capabilities: frozenset[str] = DEFAULT_CAPABILITIES
    max_download_bytes: int = DEFAULT_MAX_DOWNLOAD_BYTES

    def __post_init__(self) -> None:
        unknown = set(self.capabilities) - set(CAPABILITIES)
        if unknown:
            raise KODFCError(
                "INVALID_CAPABILITY: 권한은 " + ", ".join(CAPABILITIES) + " 중에서 고릅니다."
            )
        needs_network = {"download", "publish"} & set(self.capabilities)
        if needs_network and "network" not in self.capabilities:
            raise KODFCError(
                "INVALID_CAPABILITY: download·publish 권한에는 network 권한이 함께 필요합니다."
            )
        if not 1 <= self.max_download_bytes <= MAX_DOWNLOAD_BYTES_LIMIT:
            raise KODFCError("INVALID_CAPABILITY: max_download_bytes 범위가 올바르지 않습니다.")
        names = [root.name for root in self.data_roots]
        if len(names) != len(set(names)):
            raise KODFCError("INVALID_DATA_ROOT: 데이터 루트 이름이 중복됩니다.")


def parse_capabilities(value: str | None) -> frozenset[str]:
    """``network,download`` 같은 시작 인자를 해석한다. ``all``·``none``도 받는다."""

    if value is None:
        return DEFAULT_CAPABILITIES
    if value == "all":
        return frozenset(CAPABILITIES)
    if value in {"none", ""}:
        return frozenset()
    return frozenset(part.strip() for part in value.split(",") if part.strip())


class Workbench:
    def __init__(
        self,
        config: WorkbenchConfig,
        *,
        secrets: SecretStore | None = None,
        providers: Mapping[str, Provider] | None = None,
        uploader: publish.Uploader | None = None,
        catalog: CatalogBackend | None = None,
    ) -> None:
        self._config = config
        self._secrets = secrets or SecretStore()
        self._providers = dict(providers or create_providers(self._secrets))
        self._uploader = uploader
        self._catalog = catalog
        self._workspace = Workspace(
            config.workspace_root,
            {root.name: root for root in config.data_roots},
            protected_dirs=(self._secrets.path.parent,),
        )
        self._jobs = JobManager(self._workspace.subdir(JOBS_DIR))
        self._locks_guard = threading.Lock()
        self._directory_locks: dict[Path, threading.Lock] = {}

    @property
    def workspace(self) -> Workspace:
        return self._workspace

    @property
    def capabilities(self) -> frozenset[str]:
        return self._config.capabilities

    def setup_status(self) -> dict[str, Any]:
        """키 값 없이 설정 상태만 알린다."""

        statuses = {item.provider: item for item in self._secrets.status()}
        providers = []
        for provider_id, provider in self._providers.items():
            status = statuses[provider_id]
            providers.append(
                {
                    "provider": provider_id,
                    "title": provider.title,
                    "key_configured": status.configured,
                    "key_source": status.source,
                    "key_needed_for": sorted(provider.key_needed_for),
                    "key_issue_url": status.issue_url,
                    "set_key_command": f"kodfc auth set {provider_id}",
                }
            )
        return {
            "providers": providers,
            "capabilities": {name: name in self.capabilities for name in CAPABILITIES},
            "max_download_bytes": self._config.max_download_bytes,
            "workspace": self._workspace.overview(),
            "catalog_available": self._catalog is not None,
            "recent_jobs": self._jobs.recent(),
            "note": (
                "인증키는 대화에 입력받지 않습니다. 사용자가 터미널에서 set_key_command를 "
                "실행하거나 환경변수로 설정합니다. 꺼진 권한은 서버 시작 인자 --enable로만 켭니다."
            ),
        }

    def search_live(
        self,
        query: str,
        *,
        providers: Sequence[str] | None = None,
        limit: int = DEFAULT_LIVE_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        """여러 제공처를 검색한다. 한 제공처의 실패가 다른 결과를 막지 않는다."""

        self._require("network")
        selected = list(dict.fromkeys(providers)) if providers else list(self._providers)
        unknown = [name for name in selected if name not in self._providers]
        if unknown:
            raise KODFCError(
                "UNKNOWN_PROVIDER: 지원하는 제공처는 " + ", ".join(PROVIDER_IDS) + "입니다."
            )
        results = []
        errors = []
        for name in selected:
            try:
                page = self._providers[name].search(query, limit=limit, offset=offset)
            except KODFCError as error:
                if error.code in {"INVALID_QUERY", "INVALID_LIMIT"}:
                    raise
                errors.append({"provider": name, "code": error.code, "message": error.detail})
                continue
            results.append(
                {
                    "provider": name,
                    "items": [item.to_dict(summary=True) for item in page.items],
                    "total": page.total,
                    "has_more": page.has_more,
                    "next_offset": offset + limit if page.has_more else None,
                    "note": page.note,
                }
            )
        return {
            "query": query,
            "results": results,
            "errors": errors,
            "note": (
                "제공처가 알려 준 표기입니다. 이용조건은 get_live_dataset으로 원문을 확인하고, "
                "문제에 맞는지는 assess_fit으로 요구조건별로 대조하세요."
            ),
        }

    def get_live_dataset(self, ref: str) -> dict[str, Any]:
        self._require("network")
        provider, dataset_id = self._split(ref)
        document = provider.get(dataset_id).to_dict()
        metadata = document["provider_metadata"]
        if len(json.dumps(metadata, ensure_ascii=False, default=str)) > _MAX_METADATA_CHARS:
            document["provider_metadata"] = {
                "kodfc_truncated": True,
                "keys": sorted(str(key) for key in metadata)[:50],
                "note": "제공처 원문 메타데이터가 커서 생략했습니다. url의 상세 페이지를 보세요.",
            }
        return document

    def list_dataset_files(self, ref: str) -> dict[str, Any]:
        self._require("network")
        provider, dataset_id = self._split(ref)
        files = provider.list_files(dataset_id)
        known = [item.size_bytes for item in files if item.size_bytes is not None]
        return {
            "ref": ref,
            "files": [item.to_dict() for item in files[:_MAX_LISTED_PROVIDER_FILES]],
            "file_count": len(files),
            "truncated": len(files) > _MAX_LISTED_PROVIDER_FILES,
            "known_total_size_bytes": sum(known) if known else None,
            "max_download_bytes": self._config.max_download_bytes,
            "download_enabled": "download" in self.capabilities,
        }

    def download_dataset(
        self,
        ref: str,
        *,
        file_ids: Sequence[str] = (),
        options: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """작업공간 ``downloads/``로 받는다. 받기 전에 접근 조건과 이용조건을 다시 붙여 돌려준다."""

        self._require("download")
        if (
            isinstance(file_ids, str)
            or len(file_ids) > _MAX_FILE_IDS
            or not all(isinstance(item, str) and 0 < len(item) <= 500 for item in file_ids)
        ):
            raise KODFCError("INVALID_FILE_ID: file_ids 형식이 올바르지 않습니다.")
        cleaned_options = {str(key): str(value) for key, value in (options or {}).items()}
        if len(cleaned_options) > 10:
            raise KODFCError("INVALID_OPTION: options 항목이 너무 많습니다.")
        provider, dataset_id = self._split(ref)
        dataset = provider.get(dataset_id)
        directory, location = self._workspace.download_dir(provider.provider_id, dataset_id)
        # 임시 폴더에 다 받은 뒤 옮긴다. 중간에 실패하면 받은 조각을 남기지 않는다.
        _remove_stale_staging(directory)
        staging = directory / f".incoming-{uuid.uuid4().hex}"
        try:
            staging.mkdir(mode=0o700)
            saved = provider.download(
                dataset_id,
                list(file_ids),
                staging,
                max_bytes=self._config.max_download_bytes,
                options=cleaned_options,
            )
            # 같은 데이터셋을 동시에 받는 작업끼리 비교·이동이 섞이지 않게 폴더별로 잠근다.
            with self._directory_lock(directory):
                saved = self._place_files(directory, staging, dataset, saved)
        except OSError as error:
            raise KODFCError("WORKSPACE_UNAVAILABLE: 받은 자료를 저장할 수 없습니다.") from error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return {
            "ref": ref,
            "location": location,
            "files": [
                {
                    "path": item.path,
                    "size_bytes": item.size_bytes,
                    "sha256": item.sha256,
                    "note": " ".join(part for part in (item.note, item.info) if part) or None,
                }
                for item in saved[:100]
            ],
            "file_count": len(saved),
            "total_size_bytes": sum(item.size_bytes for item in saved),
            "incomplete": any(item.note for item in saved),
            "license_text": dataset.license_text,
            "license_url": dataset.license_url,
            "access_type": dataset.access_type,
            "next_action": (
                f"profile_data(location='{location}')로 "
                "구조를 확인하세요. 이 자료를 다시 공개하려면 "
                "제공처 이용조건을 사용자가 확인해야 합니다."
            ),
        }

    def list_workspace(self, location: str | None = None, *, limit: int = 100) -> dict[str, Any]:
        if location is None:
            return self._workspace.overview()
        return self._workspace.list_files(location, limit=limit)

    def profile_data(
        self,
        location: str,
        *,
        label_column: str | None = None,
        sample_size: int = 1_000,
        include_label_values: bool = False,
    ) -> dict[str, Any]:
        return analysis.profile_location(
            self._workspace,
            location,
            label_column=label_column,
            sample_size=sample_size,
            include_label_values=include_label_values,
        )

    def preview_data(self, location: str, *, rows: int = 5) -> dict[str, Any]:
        return analysis.preview_location(self._workspace, location, rows=rows)

    def assess_fit(
        self,
        problem_spec: Mapping[str, Any],
        *,
        dataset_ref: str,
        report_id: str | None = None,
    ) -> dict[str, Any]:
        """``dataset_ref``는 ``제공처:ID``(실시간 조회) 또는 카탈로그 ``dataset_id``다."""

        is_live = ":" in dataset_ref and dataset_ref.partition(":")[0] in self._providers
        if is_live:
            dataset = self.get_live_dataset(dataset_ref)
        elif self._catalog is not None:
            dataset = self._catalog.get_dataset(dataset_ref)
        else:
            raise KODFCError(
                "INVALID_DATASET_REF: 참조는 '제공처:ID' 형식이어야 합니다. 이 서버에는 카탈로그가 "
                "연결되어 있지 않습니다."
            )
        profile = None
        profile_location = None
        if report_id is not None:
            saved = analysis.load_report(self._workspace, report_id)
            profile, profile_location = saved["report"], str(saved.get("location"))
            if not profile_location.startswith("@"):
                # 내려받은 자료의 프로파일은 그 데이터셋의 것이어야 한다. 사용자가 따로 확보해
                # 데이터 루트에 둔 자료(@…)는 사용자가 대응을 정한 것으로 보고 받아들인다.
                expected = self._download_location_of(dataset_ref, dataset, is_live=is_live)
                if expected is None:
                    raise KODFCError(
                        "REPORT_MISMATCH: 이 카탈로그 항목은 받은 위치와 대응시킬 수 없어 받은 "
                        "자료의 프로파일을 근거로 쓸 수 없습니다. 받은 자료라면 그 자료의 "
                        "'제공처:ID' 참조로 검토하세요."
                    )
                if not (
                    profile_location == expected or profile_location.startswith(expected + "/")
                ):
                    raise KODFCError(
                        "REPORT_MISMATCH: 이 프로파일은 다른 데이터셋을 받은 위치의 것입니다. "
                        f"{expected} 를 프로파일한 report_id를 넘기세요."
                    )
        result = assess_fit(problem_spec, dataset, profile=profile)
        result["evidence_used"]["profile_location"] = profile_location
        return result

    def prepare_publication(self, location: str, **arguments: Any) -> dict[str, Any]:
        return publish.prepare_publication(self._workspace, location, **arguments)

    def publish_dataset(self, plan_id: str, *, confirm: bool) -> dict[str, Any]:
        self._require("publish")
        if confirm is not True:
            raise KODFCError(
                "CONFIRMATION_REQUIRED: 사용자가 계획을 "
                "확인하고 동의한 뒤 confirm=true로 호출해야 합니다."
            )
        return publish.publish(
            self._workspace,
            plan_id,
            confirm=True,
            token=self._secrets.require("huggingface"),
            uploader=self._uploader,
        )

    def _directory_lock(self, directory: Path) -> threading.Lock:
        with self._locks_guard:
            return self._directory_locks.setdefault(directory, threading.Lock())

    def _place_files(
        self,
        directory: Path,
        staging: Path,
        dataset: ProviderDataset,
        saved: list[SavedFile],
    ) -> list[SavedFile]:
        """받은 파일을 제자리로 옮기고 출처를 기록한다.

        같은 내용이 이미 있으면 받은 것으로 본다. 같은 이름에 다른 내용이 있으면 기존 파일을
        그대로 두고 새 파일을 받은 시각이 붙은 이름으로 저장한다(자료가 갱신됐거나 다른 조건으로
        다시 받은 경우). 옮기다 실패하면 이번에 옮긴 파일을 되돌린다.
        """

        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        placed: list[SavedFile] = []
        moves: list[tuple[Path, Path]] = []
        for item in saved:
            target = directory / item.path
            if target.is_symlink():
                raise KODFCError(
                    "DOWNLOAD_TARGET_EXISTS: 같은 이름의 링크가 있어 저장하지 않았습니다."
                )
            if not target.exists():
                moves.append((staging / item.path, target))
                placed.append(item)
            elif _file_sha256(target) == item.sha256:
                placed.append(item)
            else:
                renamed = _versioned_path(item.path, stamp)
                if (directory / renamed).exists():
                    raise KODFCError(
                        "DOWNLOAD_TARGET_EXISTS: 같은 이름의 다른 파일이 이미 있습니다. 잠시 뒤 "
                        "다시 시도하세요."
                    )
                moves.append((staging / item.path, directory / renamed))
                note = "같은 이름의 기존 파일과 내용이 달라 받은 시각을 붙인 이름으로 저장했습니다."
                placed.append(
                    SavedFile(
                        renamed,
                        item.size_bytes,
                        item.sha256,
                        item.note,
                        f"{item.info} {note}" if item.info else note,
                    )
                )
        moved: list[Path] = []
        try:
            for source, target in moves:
                target.parent.mkdir(parents=True, exist_ok=True)
                source.replace(target)
                moved.append(target)
            self._workspace.record_source(directory, dataset, placed)
        except BaseException:
            for target in moved:
                target.unlink(missing_ok=True)
            raise
        return placed

    # --- 오래 걸릴 수 있는 일은 작업으로 실행한다 -------------------------------------------

    def start_download(
        self,
        ref: str,
        *,
        file_ids: Sequence[str] = (),
        options: Mapping[str, str] | None = None,
        wait_seconds: float = DEFAULT_WAIT_SECONDS,
    ) -> dict[str, Any]:
        check_wait(wait_seconds)
        self._require("download")
        self._split(ref)
        if isinstance(file_ids, str) or not all(isinstance(item, str) for item in file_ids):
            raise KODFCError("INVALID_FILE_ID: file_ids는 문자열 목록이어야 합니다.")
        ids = list(file_ids)
        selection = json.dumps([sorted(ids), sorted((options or {}).items())], ensure_ascii=True)
        selection_key = hashlib.sha256(selection.encode("ascii")).hexdigest()[:16]
        job = self._jobs.submit(
            "download",
            {"ref": ref, "file_ids": ids[:20], "file_id_count": len(ids)},
            lambda: self.download_dataset(ref, file_ids=ids, options=options),
            dedupe_key=f"download:{ref}:{selection_key}",
        )
        return self._jobs.get(job.job_id, wait_seconds=wait_seconds)

    def start_profile(
        self,
        location: str,
        *,
        label_column: str | None = None,
        sample_size: int = 1_000,
        include_label_values: bool = False,
        wait_seconds: float = DEFAULT_WAIT_SECONDS,
    ) -> dict[str, Any]:
        check_wait(wait_seconds)
        self._workspace.resolve(location)
        job = self._jobs.submit(
            "profile",
            {"location": location},
            lambda: self.profile_data(
                location,
                label_column=label_column,
                sample_size=sample_size,
                include_label_values=include_label_values,
            ),
            dedupe_key=f"profile:{location}:{label_column}:{sample_size}:{include_label_values}",
        )
        return self._jobs.get(job.job_id, wait_seconds=wait_seconds)

    def start_prepare_publication(
        self, location: str, *, wait_seconds: float = DEFAULT_WAIT_SECONDS, **arguments: Any
    ) -> dict[str, Any]:
        check_wait(wait_seconds)
        self._workspace.resolve(location)
        job = self._jobs.submit(
            "prepare_publication",
            {"location": location, "repo_id": arguments.get("repo_id")},
            lambda: self.prepare_publication(location, **arguments),
        )
        return self._jobs.get(job.job_id, wait_seconds=wait_seconds)

    def start_publish(
        self, plan_id: str, *, confirm: bool, wait_seconds: float = DEFAULT_WAIT_SECONDS
    ) -> dict[str, Any]:
        # 권한·동의·토큰·계획 상태는 작업을 만들기 전에 확인해 바로 알린다.
        check_wait(wait_seconds)
        self._require("publish")
        if confirm is not True:
            raise KODFCError(
                "CONFIRMATION_REQUIRED: 사용자가 계획을 확인하고 동의한 뒤 confirm=true로 "
                "호출해야 합니다."
            )
        self._secrets.require("huggingface")
        publish.check_plan(self._workspace, plan_id)
        job = self._jobs.submit(
            "publish",
            {"plan_id": plan_id},
            lambda: self.publish_dataset(plan_id, confirm=True),
            dedupe_key=f"publish:{plan_id}",
        )
        return self._jobs.get(job.job_id, wait_seconds=wait_seconds)

    def get_job(self, job_id: str, *, wait_seconds: float = 0.0) -> dict[str, Any]:
        return self._jobs.get(job_id, wait_seconds=wait_seconds)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        return self._jobs.cancel(job_id)

    def _split(self, ref: str) -> tuple[Provider, str]:
        provider_id, dataset_id = split_ref(ref)
        return self._providers[provider_id], dataset_id

    def _download_location_of(self, dataset_ref: str, dataset: Any, *, is_live: bool) -> str | None:
        """그 데이터셋을 받았다면 놓였을 위치. 카탈로그 항목은 출처 ID로 대응시킨다.

        카탈로그 항목의 출처가 워크벤치 제공처가 아니거나 원 식별자가 없으면 ``None``이다.
        """

        if is_live:
            provider, dataset_id = self._split(dataset_ref)
            return self._workspace.download_location(provider.provider_id, dataset_id)
        source = dataset.get("source") if isinstance(dataset, Mapping) else None
        if not isinstance(source, Mapping):
            return None
        source_id, native_id = source.get("id"), source.get("source_dataset_id")
        if source_id not in self._providers or not isinstance(native_id, str) or not native_id:
            return None
        return self._workspace.download_location(str(source_id), native_id)

    def _require(self, capability: str) -> None:
        if capability not in self.capabilities:
            raise KODFCError(
                "CAPABILITY_DISABLED: 이 서버는 "
                f"{capability} 권한이 꺼져 있습니다. 사용자가 서버를 "
                f"--enable 에 {capability}를 넣어 "
                "다시 시작해야 합니다. 다른 방법으로 우회하지 마세요."
            )


def _remove_stale_staging(directory: Path) -> None:
    """끝나지 못한 이전 내려받기의 임시 폴더를 지운다(서버가 중간에 종료된 경우).

    큰 파일 하나를 오래 받는 동안에는 폴더의 수정 시각이 바뀌지 않으므로, 안에 있는 파일의
    수정 시각까지 보고 최근에 쓰인 폴더는 건드리지 않는다.
    """

    try:
        candidates = [item for item in directory.iterdir() if item.name.startswith(".incoming-")]
    except OSError:
        return
    cutoff = time.time() - _STALE_STAGING_SECONDS
    for item in candidates:
        try:
            if not item.is_dir() or item.is_symlink():
                continue
            newest = max([item.stat().st_mtime, *(p.stat().st_mtime for p in item.rglob("*"))])
            if newest < cutoff:
                shutil.rmtree(item, ignore_errors=True)
        except OSError:
            continue


def _versioned_path(path: str, stamp: str) -> str:
    """``a/b.csv`` → ``a/b.20261124T010203Z.csv``"""

    head, _, name = path.rpartition("/")
    stem, dot, suffix = name.rpartition(".")
    renamed = f"{stem}.{stamp}.{suffix}" if dot and stem else f"{name}.{stamp}"
    return f"{head}/{renamed}" if head else renamed


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()
