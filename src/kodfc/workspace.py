"""워크벤치 작업공간과 경로 경계.

도구는 절대경로를 받지 않는다. 위치는 두 가지 형태만 쓴다.

- ``downloads/<제공처>/<ID>[/하위경로]``: 제공처에서 내려받은 자료
- ``@<루트이름>[/하위경로]``: 서버 시작 때 사용자가 등록한 본인 데이터 폴더

위치를 풀 때 각 조각을 따라가며 심볼릭 링크를 거부하므로 루트 밖 파일에 닿을 수 없다.
"""

from __future__ import annotations

import json
import os
import re
import stat
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from kodfc.errors import KODFCError
from kodfc.providers.base import ProviderDataset, SavedFile, safe_segment

DOWNLOADS_DIR: Final[str] = "downloads"
REPORTS_DIR: Final[str] = "reports"
PUBLICATIONS_DIR: Final[str] = "publications"
SOURCE_MANIFEST: Final[str] = ".kodfc-source.json"
DEFAULT_MAX_DOWNLOAD_BYTES: Final[int] = 2 * 1024**3
PREVIEWABLE_ACCESS_TYPES: Final[frozenset[str]] = frozenset({"open", "api_key"})
MAX_LOCATION_LENGTH: Final[int] = 500
MAX_LISTED_FILES: Final[int] = 500
_ROOT_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_MAX_MANIFEST_BYTES: Final[int] = 4 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class DataRoot:
    """사용자가 등록한 본인 데이터 폴더. ``preview``가 참이면 원문 미리보기를 허용한다."""

    name: str
    path: Path
    preview: bool = False


@dataclass(frozen=True, slots=True)
class ResolvedLocation:
    location: str
    root: Path
    relative: Path
    kind: str
    preview_allowed: bool

    @property
    def path(self) -> Path:
        return self.root / self.relative


def parse_data_root(value: str) -> DataRoot:
    """``이름=경로`` 또는 ``이름=경로:preview`` 형식의 시작 인자를 해석한다."""

    name, separator, rest = value.partition("=")
    preview = rest.endswith(":preview")
    raw_path = rest[: -len(":preview")] if preview else rest
    if not separator or not _ROOT_NAME.match(name) or not raw_path:
        raise KODFCError(
            "INVALID_DATA_ROOT: --data-root는 '이름=경로' 또는 '이름=경로:preview' 형식이며 "
            "이름은 영문 소문자·숫자·-·_ 32자 이하입니다."
        )
    try:
        path = Path(raw_path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise KODFCError("INVALID_DATA_ROOT: 데이터 루트 폴더가 없습니다.") from error
    if not path.is_dir():
        raise KODFCError("INVALID_DATA_ROOT: 데이터 루트는 폴더여야 합니다.")
    return DataRoot(name, path, preview)


def add_index_arguments(parser: Any) -> None:
    """``kodfc-mcp``와 ``kodfc mcp serve``가 함께 쓰는 수집 색인 인자."""

    parser.add_argument(
        "--index-verification",
        choices=("cached", "always"),
        default="cached",
        help=(
            "수집 색인의 전체 지문 대조 방식. cached(기본)는 한 번 대조한 뒤 파일이 바뀌지 "
            "않았으면 건너뛰고, always는 시작할 때마다 전체를 대조"
        ),
    )


def add_workbench_arguments(parser: Any) -> None:
    """``kodfc-mcp``와 ``kodfc mcp serve``가 함께 쓰는 워크벤치 인자."""

    parser.add_argument(
        "--workspace",
        help="워크벤치 작업공간 폴더. 주면 실시간 검색·분석·공개 도구가 켜집니다",
    )
    parser.add_argument(
        "--data-root",
        action="append",
        default=[],
        metavar="NAME=PATH[:preview]",
        help="분석할 본인 데이터 폴더(여러 번 가능). :preview를 붙이면 원문 미리보기를 허용",
    )
    parser.add_argument(
        "--enable",
        default=None,
        metavar="CAPS",
        help="켤 권한을 쉼표로 나열: network,download,publish 또는 all·none (기본 network)",
    )
    parser.add_argument(
        "--max-download-bytes",
        type=int,
        default=DEFAULT_MAX_DOWNLOAD_BYTES,
        help="내려받기 한 번의 최대 바이트(기본 2GiB)",
    )


class Workspace:
    """작업공간 폴더와 등록된 데이터 루트."""

    def __init__(
        self,
        root: Path,
        data_roots: Mapping[str, DataRoot] | None = None,
        *,
        protected_dirs: Sequence[Path] = (),
    ) -> None:
        try:
            root = root.expanduser()
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._root = root.resolve(strict=True)
            for name in (DOWNLOADS_DIR, REPORTS_DIR, PUBLICATIONS_DIR):
                (self._root / name).mkdir(exist_ok=True, mode=0o700)
        except (OSError, RuntimeError) as error:
            raise KODFCError("WORKSPACE_UNAVAILABLE: 작업공간 폴더를 만들 수 없습니다.") from error
        self._data_roots = dict(data_roots or {})
        for data_root in self._data_roots.values():
            if _overlaps(data_root.path, self._root):
                raise KODFCError(
                    "INVALID_DATA_ROOT: 데이터 루트와 작업공간은 서로를 포함할 수 없습니다."
                )
            for protected in protected_dirs:
                target = protected.expanduser().resolve(strict=False)
                if data_root.path == target or data_root.path in target.parents:
                    raise KODFCError(
                        "INVALID_DATA_ROOT: 인증키 설정 폴더를 포함하는 폴더(예: 홈 폴더 전체)는 "
                        "데이터 루트로 쓸 수 없습니다. 데이터가 있는 하위 폴더를 지정하세요."
                    )

    @property
    def root(self) -> Path:
        return self._root

    @property
    def data_roots(self) -> Mapping[str, DataRoot]:
        return self._data_roots

    def subdir(self, name: str) -> Path:
        return self._root / name

    def resolve(self, location: str) -> ResolvedLocation:
        """위치 문자열을 루트 안의 실제 경로로 푼다. 없는 경로·링크·루트 밖은 거부한다."""

        parts = _location_parts(location)
        if parts[0].startswith("@"):
            data_root = self._data_roots.get(parts[0][1:])
            if data_root is None:
                raise KODFCError(
                    "LOCATION_NOT_FOUND: 등록되지 않은 데이터 루트입니다. list_workspace로 "
                    "쓸 수 있는 위치를 확인하세요."
                )
            root, relative, kind = data_root.path, Path(*parts[1:]), "data_root"
            preview_allowed = data_root.preview
        elif parts[0] == DOWNLOADS_DIR:
            root, relative, kind = self._root / DOWNLOADS_DIR, Path(*parts[1:]), "download"
            # 승인·동의가 필요한 자료는 내려받았더라도 원문을 기본으로 보여 주지 않는다.
            manifest = (
                self._read_manifest(root / Path(*relative.parts[:2]))
                if len(relative.parts) >= 2
                else None
            )
            preview_allowed = (manifest or {}).get("access_type") in PREVIEWABLE_ACCESS_TYPES
        else:
            raise KODFCError(
                "INVALID_LOCATION: 위치는 'downloads/…' 또는 '@루트이름/…' 형식이어야 합니다."
            )
        _walk_without_links(root, relative)
        return ResolvedLocation(location, root, relative, kind, preview_allowed)

    @staticmethod
    def download_location(provider: str, dataset_id: str) -> str:
        """데이터셋을 받는 위치 문자열. 폴더를 만들지 않는다."""

        # 'a/b'와 'a_b'가 같은 폴더가 되지 않도록 구분자를 따로 적는다.
        relative = Path(safe_segment(provider)) / safe_segment(dataset_id.replace("/", "__"))
        return f"{DOWNLOADS_DIR}/{relative.as_posix()}"

    def download_dir(self, provider: str, dataset_id: str) -> tuple[Path, str]:
        """내려받을 폴더를 만들고 (경로, 위치 문자열)을 돌려준다."""

        relative = Path(self.download_location(provider, dataset_id)).relative_to(DOWNLOADS_DIR)
        target = self._root / DOWNLOADS_DIR / relative
        try:
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as error:
            raise KODFCError("WORKSPACE_UNAVAILABLE: 내려받을 폴더를 만들 수 없습니다.") from error
        _walk_without_links(self._root / DOWNLOADS_DIR, relative)
        return target, f"{DOWNLOADS_DIR}/{relative.as_posix()}"

    def record_source(
        self, directory: Path, dataset: ProviderDataset, files: list[SavedFile]
    ) -> None:
        """내려받은 자료의 출처·이용조건 표기·파일 지문을 폴더에 남긴다(키는 쓰지 않는다)."""

        manifest = self._read_manifest(directory) or {}
        previous = manifest.get("files")
        known = {
            item["path"]: item
            for item in (previous if isinstance(previous, list) else [])
            if isinstance(item, dict) and isinstance(item.get("path"), str)
        }
        for saved in files:
            known[saved.path] = {
                "path": saved.path,
                "size_bytes": saved.size_bytes,
                "sha256": saved.sha256,
            }
            if saved.note:
                known[saved.path]["note"] = saved.note
            if saved.info:
                known[saved.path]["info"] = saved.info
        manifest.update(
            {
                "format_version": "0.1.0",
                "provider": dataset.provider,
                "dataset_id": dataset.dataset_id,
                "title": dataset.title,
                "url": dataset.url,
                "license_text": dataset.license_text,
                "license_url": dataset.license_url,
                "access_type": dataset.access_type,
                "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "files": [known[path] for path in sorted(known)],
            }
        )
        write_private_json(directory / SOURCE_MANIFEST, manifest, what="출처 기록")

    def source_of(self, resolved: ResolvedLocation) -> dict[str, Any] | None:
        """내려받은 위치라면 그 자료의 출처 기록을 찾는다."""

        if resolved.kind != "download" or len(resolved.relative.parts) < 2:
            return None
        return self._read_manifest(resolved.root / Path(*resolved.relative.parts[:2]))

    def overview(self) -> dict[str, Any]:
        downloads = []
        base = self._root / DOWNLOADS_DIR
        for provider_dir in sorted(_real_dirs(base)):
            for dataset_dir in sorted(_real_dirs(provider_dir)):
                manifest = self._read_manifest(dataset_dir) or {}
                downloads.append(
                    {
                        "location": f"{DOWNLOADS_DIR}/{provider_dir.name}/{dataset_dir.name}",
                        "ref": _ref(manifest),
                        "title": manifest.get("title"),
                        "file_count": len(manifest.get("files") or []),
                        "retrieved_at": manifest.get("retrieved_at"),
                    }
                )
        return {
            "downloads": downloads[:MAX_LISTED_FILES],
            "data_roots": [
                {"location": f"@{root.name}", "preview_allowed": root.preview}
                for root in self._data_roots.values()
            ],
        }

    def list_files(self, location: str, *, limit: int = 100) -> dict[str, Any]:
        if not 1 <= limit <= MAX_LISTED_FILES:
            raise KODFCError(f"INVALID_LIMIT: limit은 1 이상 {MAX_LISTED_FILES} 이하여야 합니다.")
        resolved = self.resolve(location)
        target = resolved.path
        entries: list[dict[str, Any]] = []
        truncated = False
        if target.is_file():
            candidates = [target]
            base = target.parent
        else:
            candidates = sorted(_walk_files(target))
            base = target
        for path in candidates:
            if len(entries) >= limit:
                truncated = True
                break
            try:
                size = path.lstat().st_size
            except OSError:
                continue
            entries.append({"path": path.relative_to(base).as_posix(), "size_bytes": size})
        return {
            "location": location,
            "kind": resolved.kind,
            "files": entries,
            "truncated": truncated,
        }

    def _read_manifest(self, directory: Path) -> dict[str, Any] | None:
        path = directory / SOURCE_MANIFEST
        try:
            status = path.lstat()
            if not stat.S_ISREG(status.st_mode) or status.st_size > _MAX_MANIFEST_BYTES:
                return None
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return document if isinstance(document, dict) else None


def write_private_json(path: Path, document: Mapping[str, Any], *, what: str) -> None:
    """소유자만 읽는 JSON 파일을 임시 파일에 쓴 뒤 바꿔 넣는다.

    쓰다 실패해도 기존 파일은 그대로 남는다. 제공처가 준 문자열에 깨진 문자가 있어도 쓸 수
    있도록 ASCII로 적는다.
    """

    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        payload = json.dumps(document, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(payload)
        os.replace(temporary, path)
    except (OSError, ValueError, TypeError) as error:
        temporary.unlink(missing_ok=True)
        raise KODFCError(f"WORKSPACE_UNAVAILABLE: {what}을(를) 저장할 수 없습니다.") from error


def _location_parts(location: str) -> list[str]:
    if (
        not location
        or len(location) > MAX_LOCATION_LENGTH
        or location.startswith(("/", "~"))
        or "\\" in location
        or "\0" in location
    ):
        raise KODFCError(
            "INVALID_LOCATION: 위치는 'downloads/…' 또는 '@루트이름/…' 형식의 상대 위치여야 합니다."
        )
    parts = location.rstrip("/").split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise KODFCError("INVALID_LOCATION: 위치에 빈 조각이나 '.', '..'을 쓸 수 없습니다.")
    if any(part.startswith(".") for part in parts):
        raise KODFCError("INVALID_LOCATION: 점(.)으로 시작하는 숨김 파일·폴더는 쓸 수 없습니다.")
    return parts


def _walk_without_links(root: Path, relative: Path) -> None:
    current = root
    for part in relative.parts:
        current = current / part
        try:
            status = current.lstat()
        except OSError as error:
            raise KODFCError("LOCATION_NOT_FOUND: 해당 위치에 파일이나 폴더가 없습니다.") from error
        if stat.S_ISLNK(status.st_mode):
            raise KODFCError("INVALID_LOCATION: 심볼릭 링크를 거치는 위치는 쓸 수 없습니다.")


def _real_dirs(path: Path) -> list[Path]:
    try:
        return [item for item in path.iterdir() if item.is_dir() and not item.is_symlink()]
    except OSError:
        return []


def _walk_files(directory: Path) -> list[Path]:
    found: list[Path] = []
    for current, dirs, files in os.walk(directory, followlinks=False):
        dirs[:] = sorted(name for name in dirs if not name.startswith("."))
        for name in files:
            path = Path(current) / name
            if not name.startswith(".") and not path.is_symlink():
                found.append(path)
    return found


def _overlaps(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def _ref(manifest: Mapping[str, Any]) -> str | None:
    provider, dataset_id = manifest.get("provider"), manifest.get("dataset_id")
    return f"{provider}:{dataset_id}" if provider and dataset_id else None
