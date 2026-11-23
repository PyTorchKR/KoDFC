"""AI Hub 커넥터.

AI Hub가 공개한 ``aihubshell``이 쓰는 HTTP API를 호출한다(https://api.aihub.or.kr).

- 목록: ``GET /info/dataset.do`` → ``datasetkey, 이름`` 줄 목록(텍스트)
- 파일 구조: ``GET /info/{datasetkey}.do`` → ``이름 | 크기 | filekey`` 줄(텍스트)
- 내려받기: ``GET /down/0.6/{datasetkey}.do?fileSn=키,키`` + ``apikey`` 헤더 → tar.
  tar 안의 ``*.part숫자`` 조각은 이름순으로 이어 붙여 원래 파일로 만든다.

내려받기 전에 AI Hub 누리집에서 데이터별 이용 신청·승인이 끝나 있어야 한다. 데이터별 이용
조건(내국인 제한, 안심존 등)은 목록 API가 알려 주지 않으므로 ``unknown``으로 둔다.
"""

from __future__ import annotations

import hashlib
import re
import tarfile
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, raise_for_status
from kodfc.providers.base import (
    ProviderDataset,
    ProviderFile,
    SavedFile,
    SearchResult,
    safe_relative_path,
    validate_query,
)
from kodfc.secrets import SecretStore

API_URL: Final[str] = "https://api.aihub.or.kr"
DOWNLOAD_API_VERSION: Final[str] = "0.6"
_VIEW_URL: Final[str] = "https://aihub.or.kr/aihubdata/data/view.do?dataSetSn="
_POLICY_NOTE: Final[str] = (
    "AI Hub 누리집에서 로그인 후 데이터별 이용 신청·승인이 필요합니다. 내국인 제한·안심존 등 "
    "개별 조건과 이용정책은 상세 페이지에서 확인하세요."
)
_LIST_LINE = re.compile(r"^\s*(\d{1,9})\s*,\s*(\S.*?)\s*$")
_FILE_LINE = re.compile(
    r"^(?P<name>.*?)\s*\|\s*(?P<size>\d+(?:\.\d+)?)\s*(?P<unit>[KMGT]?B)\s*\|\s*(?P<key>\d+)\s*$"
)
_TREE_PREFIX = re.compile(r"^[\s│├└─|+\-`]+")
_PART_SUFFIX = re.compile(r"^(?P<base>.+)\.part(?P<index>\d+)$")
_UNITS: Final[dict[str, int]] = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3, "TB": 1024**4}
_LIST_TTL_SECONDS: Final[float] = 600.0
_CHUNK: Final[int] = 1024 * 1024


class AihubProvider:
    provider_id = "aihub"
    title = "AI Hub"
    key_needed_for = frozenset({"download"})

    def __init__(self, secrets: SecretStore, client: HttpClient | None = None) -> None:
        self._secrets = secrets
        self._client = client or HttpClient(["api.aihub.or.kr"])
        self._listing: tuple[float, dict[str, str]] | None = None

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult:
        cleaned = validate_query(query, limit=limit, offset=offset)
        words = cleaned.casefold().split()
        matches = [
            (key, title)
            for key, title in self._datasets().items()
            if all(word in title.casefold() for word in words)
        ]
        page = matches[offset : offset + limit]
        return SearchResult(
            tuple(self._dataset(key, title) for key, title in page),
            len(matches),
            offset,
            limit,
            has_more=offset + len(page) < len(matches),
            note="AI Hub 목록 API는 이름만 제공하므로 데이터셋 이름에서만 찾습니다.",
        )

    def get(self, dataset_id: str) -> ProviderDataset:
        _check_key(dataset_id)
        title = self._datasets().get(dataset_id)
        if title is None:
            raise KODFCError("PROVIDER_NOT_FOUND: AI Hub 공개 목록에 해당 datasetkey가 없습니다.")
        return self._dataset(dataset_id, title)

    def list_files(self, dataset_id: str) -> list[ProviderFile]:
        _check_key(dataset_id)
        url = f"{API_URL}/info/{dataset_id}.do"
        response = self._client.get(url)
        raise_for_status(response.status, url)
        files = parse_file_tree(response.text())
        if not files:
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: AI Hub 파일 구조 응답에서 파일을 찾지 못했습니다."
            )
        return files

    def download(
        self,
        dataset_id: str,
        file_ids: list[str],
        destination: Path,
        *,
        max_bytes: int,
        options: Mapping[str, str],
    ) -> list[SavedFile]:
        _check_key(dataset_id)
        if not file_ids:
            raise KODFCError(
                "FILE_SELECTION_REQUIRED: AI Hub 데이터는 크기가 커서 file_id를 골라야 합니다. "
                "list_dataset_files로 크기를 확인하세요."
            )
        if not all(file_id.isdigit() and len(file_id) <= 12 for file_id in file_ids):
            raise KODFCError("INVALID_FILE_ID: AI Hub filekey는 숫자입니다.")
        key = self._secrets.require(self.provider_id)
        url = f"{API_URL}/down/{DOWNLOAD_API_VERSION}/{dataset_id}.do"
        archive = destination / ".kodfc-download.tar"
        try:
            self._client.download(
                url,
                archive,
                params={"fileSn": ",".join(dict.fromkeys(file_ids))},
                headers={"apikey": key},
                max_bytes=max_bytes,
            )
            names = _extract_tar(archive, destination, max_bytes=max_bytes)
        except KODFCError as error:
            if error.code == "PROVIDER_AUTH_FAILED":
                raise KODFCError(
                    "PROVIDER_ACCESS_NOT_APPROVED: "
                    "AI Hub가 내려받기를 거부했습니다. 인증키가 맞는지, "
                    "누리집에서 이 데이터의 이용 신청이 승인됐는지 확인하세요."
                ) from error
            raise
        finally:
            archive.unlink(missing_ok=True)
        merged = _merge_parts(destination, names)
        return [_saved(destination, name) for name in merged]

    def _datasets(self) -> dict[str, str]:
        now = time.monotonic()
        if self._listing is not None and now - self._listing[0] < _LIST_TTL_SECONDS:
            return self._listing[1]
        url = f"{API_URL}/info/dataset.do"
        response = self._client.get(url)
        raise_for_status(response.status, url)
        datasets = parse_dataset_list(response.text())
        if not datasets:
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: AI Hub 목록 응답에서 데이터셋을 찾지 못했습니다."
            )
        self._listing = (now, datasets)
        return datasets

    def _dataset(self, key: str, title: str) -> ProviderDataset:
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=key,
            title=title,
            url=_VIEW_URL + key,
            organization="한국지능정보사회진흥원(NIA) AI Hub",
            access_type="approval_required",
            access_note=_POLICY_NOTE,
            languages=("ko",),
        )


def parse_dataset_list(text: str) -> dict[str, str]:
    """``datasetkey, 이름`` 줄만 골라낸다. 안내 문구 등 다른 줄은 무시한다."""

    datasets: dict[str, str] = {}
    for line in text.splitlines():
        match = _LIST_LINE.match(line)
        if match:
            datasets.setdefault(match.group(1), match.group(2))
    return datasets


def parse_file_tree(text: str) -> list[ProviderFile]:
    """``이름 | 크기 | filekey`` 줄을 파일 목록으로 바꾼다."""

    files: list[ProviderFile] = []
    for line in text.splitlines():
        match = _FILE_LINE.match(line)
        if not match:
            continue
        name = _TREE_PREFIX.sub("", match.group("name")).strip()
        if not name:
            continue
        size = int(float(match.group("size")) * _UNITS[match.group("unit")])
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else None
        files.append(ProviderFile(match.group("key"), name, size, extension, "표시 크기는 근삿값"))
    return files


def _check_key(dataset_id: str) -> None:
    if not dataset_id.isdigit() or len(dataset_id) > 9:
        raise KODFCError("INVALID_DATASET_ID: AI Hub datasetkey는 숫자입니다(예: 569).")


def _extract_tar(archive: Path, destination: Path, *, max_bytes: int) -> list[str]:
    """일반 파일만 꺼낸다. 링크·장치 파일과 대상 폴더 밖 경로는 건너뛴다."""

    names: list[str] = []
    total = 0
    try:
        with tarfile.open(archive, mode="r:*") as bundle:
            for member in bundle:
                if not member.isfile():
                    continue
                total += member.size
                if total > max_bytes:
                    raise KODFCError(
                        "DOWNLOAD_TOO_LARGE: 압축을 푼 크기가 내려받기 상한을 넘습니다."
                    )
                relative = safe_relative_path(member.name)
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                source = bundle.extractfile(member)
                if source is None:
                    continue
                with source, target.open("xb") as handle:
                    while chunk := source.read(_CHUNK):
                        handle.write(chunk)
                names.append(relative)
    except FileExistsError as error:
        raise KODFCError("DOWNLOAD_TARGET_EXISTS: 같은 이름의 파일이 이미 있습니다.") from error
    except tarfile.TarError as error:
        raise KODFCError(
            "PROVIDER_RESPONSE_INVALID: AI Hub 응답이 "
            "tar 형식이 아닙니다. 승인 상태와 filekey를 확인하세요."
        ) from error
    return names


def _merge_parts(destination: Path, names: list[str]) -> list[str]:
    """``이름.part0``, ``이름.part1`` … 조각을 번호순으로 이어 붙이고 조각은 지운다."""

    groups: dict[str, list[tuple[int, str]]] = {}
    result: list[str] = []
    for name in names:
        match = _PART_SUFFIX.match(name)
        if match:
            groups.setdefault(match.group("base"), []).append((int(match.group("index")), name))
        else:
            result.append(name)
    for base, parts in groups.items():
        try:
            with (destination / base).open("xb") as handle:
                for _, part in sorted(parts):
                    with (destination / part).open("rb") as source:
                        while chunk := source.read(_CHUNK):
                            handle.write(chunk)
        except FileExistsError as error:
            raise KODFCError("DOWNLOAD_TARGET_EXISTS: 같은 이름의 파일이 이미 있습니다.") from error
        for _, part in parts:
            (destination / part).unlink()
        result.append(base)
    return sorted(result)


def _saved(destination: Path, name: str) -> SavedFile:
    digest = hashlib.sha256()
    size = 0
    with (destination / name).open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return SavedFile(name, size, digest.hexdigest())
