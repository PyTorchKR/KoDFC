"""AI Hub 커넥터.

AI Hub가 공개한 두 API를 쓴다.

1. ``aihubshell``이 쓰는 API (https://api.aihub.or.kr)
   - 목록: ``GET /info/dataset.do`` → ``datasetkey, 이름`` 줄 목록(텍스트). 키 불필요
   - 파일 구조: ``GET /info/{datasetkey}.do`` → ``이름 | 크기 | filekey`` 줄(텍스트). 키 불필요
   - 내려받기: ``GET /down/0.6/{datasetkey}.do?fileSn=키,키`` + ``apikey`` 헤더 → tar.
     tar 안의 ``*.part<바이트 위치>`` 조각은 위치순으로 이어 붙여 원래 파일로 만든다.
   - ``/info`` 요청은 앞단 프록시가 HTTP 502·503과 함께 정상 본문을 주는 일이 있어, 본문에서
     항목을 읽을 수 있으면 받아들인다.
2. 공식 MCP 서버가 쓰는 메타데이터 API (https://aihub.or.kr/mcp/)
   - 검색 ``dataSetList.do``, 상세 ``dataSetDetail.do``. ``X-API-KEY``와 ``X-MCP-Tool`` 헤더 필요
   - 응답은 ``{"result", "data", "totalCount"}``이고 값은 ``{value, label, description}``로
     싸여 있다.
   - 키가 있으면 이 API로 키워드 검색과 상세 조회를 하고, 없거나 실패하면 이름 목록으로 돌아간다.

API 형식의 근거: 공식 Shell 안내와 커뮤니티 명세 AIHub4All(aihubshell v0.6 소스, 공식 MCP 서버
소스, 2026-11-08 실측 기록). 내려받기 전에 AI Hub 누리집에서 데이터별 이용 신청·승인이 끝나
있어야 한다. 데이터별 이용조건(내국인 제한, 안심존 등)은 API가 판정해 주지 않으므로 ``unknown``으로
둔다.
"""

from __future__ import annotations

import hashlib
import html
import re
import tarfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, raise_for_status
from kodfc.providers.base import (
    ProviderDataset,
    ProviderFile,
    SavedFile,
    SearchResult,
    safe_relative_path,
    split_values,
    validate_query,
)
from kodfc.secrets import SecretStore

API_URL: Final[str] = "https://api.aihub.or.kr"
MCP_URL: Final[str] = "https://aihub.or.kr/mcp"
_HTML_TAG = re.compile(r"<[^>]+>")
_PROXY_STATUSES: Final[frozenset[int]] = frozenset({502, 503})
# "키워드"처럼 키와 무관한 낱말에 걸리지 않게 인증키를 가리키는 표현만 본다.
_KEY_REJECTED = re.compile(r"인증\s*키|api\s*[-_ ]?key|apikey|unauthori[sz]ed|인증에 실패", re.I)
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
_TREE_BRANCH = re.compile(r"[├└─+`\-]")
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
        self._client = client or HttpClient(["aihub.or.kr"])
        self._listing: tuple[float, dict[str, str]] | None = None

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult:
        cleaned = validate_query(query, limit=limit, offset=offset)
        fallback_reason = "AI Hub 키가 없어"
        if self._secrets.get(self.provider_id):
            try:
                return self._search_metadata(cleaned, limit=limit, offset=offset)
            except KODFCError as error:
                if error.code == "PROVIDER_AUTH_FAILED":
                    raise
                # 메타데이터 API가 응답하지 않으면 이름 목록 검색으로 돌아가고 이유를 알린다.
                fallback_reason = f"메타데이터 API 오류({error.code})로"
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
            note=(
                f"{fallback_reason} 데이터셋 이름에서만 찾았습니다. 키가 있고 메타데이터 API가 "
                "응답하면 설명·키워드까지 검색합니다."
            ),
        )

    def get(self, dataset_id: str) -> ProviderDataset:
        _check_key(dataset_id)
        if self._secrets.get(self.provider_id):
            try:
                return self._detail(dataset_id)
            except KODFCError as error:
                if error.code in {"PROVIDER_AUTH_FAILED", "PROVIDER_NOT_FOUND"}:
                    raise
                unavailable = error.code
        else:
            unavailable = None
        title = self._datasets().get(dataset_id)
        if title is None:
            raise KODFCError("PROVIDER_NOT_FOUND: AI Hub 공개 목록에 해당 datasetkey가 없습니다.")
        # 상세 API가 실패해 이름만 아는 경우 그 사실을 함께 알린다.
        return self._dataset(dataset_id, title, detail_error=unavailable)

    def list_files(self, dataset_id: str) -> list[ProviderFile]:
        _check_key(dataset_id)
        files = parse_file_tree(self._info_text(f"{API_URL}/info/{dataset_id}.do", parse_file_tree))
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
        datasets = parse_dataset_list(
            self._info_text(f"{API_URL}/info/dataset.do", parse_dataset_list)
        )
        if not datasets:
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: AI Hub 목록 응답에서 데이터셋을 찾지 못했습니다."
            )
        self._listing = (now, datasets)
        return datasets

    def _info_text(self, url: str, accepts: Callable[[str], object]) -> str:
        """``/info`` 응답 본문. ``accepts``는 본문에서 기대한 항목을 읽을 수 있는지 판단한다."""

        response = self._client.get(url)
        text = response.text()
        # 프록시 상태(502·503)라도 본문에서 기대한 항목을 읽을 수 있으면 받아들인다. 읽을 것이
        # 없으면 오류 페이지이므로 다시 시도할 수 있는 오류로 알린다.
        if response.status in _PROXY_STATUSES and accepts(text):
            return text
        raise_for_status(response.status, url)
        return text

    def _metadata(self, path: str, params: Mapping[str, str], tool: str) -> dict[str, Any]:
        url = f"{MCP_URL}/{path}"
        response = self._client.get(
            url,
            params=params,
            headers={
                "Accept": "application/json",
                "X-API-KEY": self._secrets.require(self.provider_id),
                "X-MCP-Tool": tool,
            },
        )
        raise_for_status(response.status, url)
        envelope = response.json()
        if not isinstance(envelope, dict):
            raise KODFCError("PROVIDER_RESPONSE_INVALID: AI Hub 메타데이터 응답 형식이 다릅니다.")
        if str(envelope.get("result", "")).strip().upper() == "FAIL":
            message = str(envelope.get("message") or "")[:200]
            if _KEY_REJECTED.search(message):
                raise KODFCError(f"PROVIDER_AUTH_FAILED: AI Hub가 키를 거부했습니다. {message}")
            raise KODFCError(
                f"PROVIDER_UNAVAILABLE: AI Hub 메타데이터 요청이 실패했습니다. {message}"
            )
        return envelope

    def _search_metadata(self, query: str, *, limit: int, offset: int) -> SearchResult:
        envelope = self._metadata(
            "dataSetList.do",
            {
                "searchKeyword": query,
                "firstIndex": str(offset),
                "recordCountPerPage": str(limit),
            },
            "searchDataSets",
        )
        data = envelope.get("data")
        rows = _unwrap(data.get("list") if isinstance(data, dict) else None)
        if not isinstance(rows, list):
            raise KODFCError("PROVIDER_RESPONSE_INVALID: AI Hub 검색 응답에 목록이 없습니다.")
        total = envelope.get("totalCount")
        count = total.get("총 개수") if isinstance(total, dict) else None
        count = count if isinstance(count, int) else None
        items = tuple(
            self._dataset(key, str(row.get("dataNm") or key), metadata=row)
            for row in rows
            if isinstance(row, dict) and (key := str(row.get("dataSetSn") or "")).isdigit()
        )
        has_more = offset + len(rows) < count if count is not None else len(rows) >= limit
        return SearchResult(items, count, offset, limit, has_more)

    def _detail(self, dataset_id: str) -> ProviderDataset:
        envelope = self._metadata("dataSetDetail.do", {"dataSetSn": dataset_id}, "getDataSet")
        detail = _unwrap(envelope.get("data"))
        core = detail.get("주요 정보") if isinstance(detail, dict) else None
        if not isinstance(core, dict) or not core.get("dataNm"):
            raise KODFCError("PROVIDER_NOT_FOUND: AI Hub에서 해당 데이터셋 상세를 찾지 못했습니다.")
        overview = detail.get("데이터 개요")
        overview = overview if isinstance(overview, dict) else {}
        return self._dataset(
            dataset_id,
            str(core["dataNm"]),
            metadata=core,
            description=_plain(overview.get("dataIntrcn")) or _plain(overview.get("cnstcPurps")),
            sections=sorted(str(name) for name in detail),
        )

    def _dataset(
        self,
        key: str,
        title: str,
        *,
        metadata: Mapping[str, Any] | None = None,
        description: str | None = None,
        sections: list[str] | None = None,
        detail_error: str | None = None,
    ) -> ProviderDataset:
        row = metadata or {}
        provider_metadata: dict[str, Any] = {
            name: row[name]
            for name in ("dataRealmNm", "dataTys", "dataCnstcYear", "rdcnt")
            if row.get(name) not in (None, "")
        }
        if sections:
            provider_metadata["detail_sections"] = sections
        if detail_error:
            provider_metadata["detail_unavailable"] = detail_error
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=key,
            title=title,
            url=_VIEW_URL + key,
            description=description,
            organization="한국지능정보사회진흥원(NIA) AI Hub",
            access_type="approval_required",
            access_note=_POLICY_NOTE,
            languages=("ko",),
            keywords=split_values(row.get("aiLrnDataMainKwrds")),
            provider_metadata=provider_metadata,
        )


def _unwrap(node: Any) -> Any:
    """메타데이터 API의 ``{value, label, description}`` 포장을 벗긴다."""

    if isinstance(node, dict):
        if "value" in node and set(node) <= {"value", "label", "description"}:
            return _unwrap(node["value"])
        return {key: _unwrap(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_unwrap(item) for item in node]
    return node


def _plain(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = html.unescape(_HTML_TAG.sub(" ", html.unescape(value)))
    text = " ".join(_HTML_TAG.sub(" ", text).split())
    return text or None


def parse_dataset_list(text: str) -> dict[str, str]:
    """``datasetkey, 이름`` 줄만 골라낸다. 안내 문구 등 다른 줄은 무시한다."""

    datasets: dict[str, str] = {}
    for line in text.splitlines():
        match = _LIST_LINE.match(line)
        if match:
            datasets.setdefault(match.group(1), match.group(2))
    return datasets


def parse_file_tree(text: str) -> list[ProviderFile]:
    """``이름 | 크기 | filekey`` 줄을 파일 목록으로 바꾼다.

    파일 이름 앞에 트리에서 읽은 상위 폴더를 ``/``로 붙인다. 원천데이터·라벨링데이터처럼 폴더만
    다르고 파일 이름이 같은 경우가 흔해서, 폴더를 버리면 서로 다른 파일을 구분할 수 없다.
    """

    files: list[ProviderFile] = []
    folders: list[tuple[int, str]] = []  # (이름이 시작하는 열, 폴더 이름)
    for line in text.splitlines():
        match = _FILE_LINE.match(line)
        raw = match.group("name") if match else line
        prefix = _TREE_PREFIX.match(raw)
        indent = prefix.end() if prefix else 0
        name = raw[indent:].strip()
        if not name:
            continue
        if match is None:
            # 가지 표시(└─, +-- 등)로 시작하는 줄만 폴더다. 안내 문구 줄은 건너뛴다.
            if prefix is not None and _TREE_BRANCH.search(prefix.group()) and "|" not in name:
                while folders and folders[-1][0] >= indent:
                    folders.pop()
                folders.append((indent, name))
            continue
        while folders and folders[-1][0] >= indent:
            folders.pop()
        size = int(float(match.group("size")) * _UNITS[match.group("unit")])
        path = "/".join([*(folder for _, folder in folders), name])
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else None
        files.append(ProviderFile(match.group("key"), path, size, extension, "표시 크기는 근삿값"))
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
