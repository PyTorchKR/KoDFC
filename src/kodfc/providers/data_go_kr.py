"""공공데이터포털(data.go.kr) 커넥터.

검색
    목록개방현황 조회서비스 ``GET https://api.odcloud.kr/api/15077093/v1/dataset``.
    ``Authorization: Infuser <키>`` 헤더와 ``cond[title::LIKE]`` 필터를 쓴다. 포털에서 이
    서비스의 활용신청이 필요하다. 행 필드는 공개 Swagger의 ``dataset_model``을 따른다
    (2026-11-24 확인): ``id``, ``title``, ``desc``, ``keywords``, ``org_nm``, ``ext``,
    ``list_type``, ``updated_at``, ``page_url``, ``providing_scope`` 등.

상세
    포털이 공개하는 schema.org JSON ``https://www.data.go.kr/catalog/{id}/fileData.json``
    (오픈API는 ``openapi.json``). 키가 필요 없다. ``name``, ``description``,
    ``license``(이용허락범위 문구), ``creator.name``, ``encodingFormat``, ``dateModified`` 등이
    있고 파일 주소는 없다(2026-11-24 확인).

파일
    파일데이터 가운데 포털이 자동 변환 API를 만든 것은
    ``https://infuser.odcloud.kr/oas/docs?namespace={id}/v1``의 Swagger에 경로가 있다.
    이 경로를 ``api.odcloud.kr``에서 페이지 단위로 받아 CSV로 저장한다. 데이터별 활용신청이
    필요하다.

자동 변환 API가 없는 파일데이터는 포털 상세 페이지에서 직접 받아야 한다. 일반 오픈API(기관 서버
호출)는 이 커넥터 범위 밖이다.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, raise_for_status
from kodfc.providers.base import (
    ProviderDataset,
    ProviderFile,
    SavedFile,
    SearchResult,
    first_text,
    safe_segment,
    split_values,
    text_or_none,
    validate_query,
)
from kodfc.secrets import SecretStore

API_URL: Final[str] = "https://api.odcloud.kr/api"
CATALOG_API_URL: Final[str] = f"{API_URL}/15077093/v1/dataset"
OAS_URL: Final[str] = "https://infuser.odcloud.kr/oas/docs"
PORTAL_URL: Final[str] = "https://www.data.go.kr"
_KINDS: Final[tuple[str, ...]] = ("fileData", "openapi")
_PAGE_URL = re.compile(r"/data/(\d{1,12})/(fileData|openapi|standard)\.do")
# Swagger가 준 경로는 요청 주소와 파일 이름에 쓰이므로 글자 종류를 제한한다(쿼리·상위 경로 금지).
_AUTO_API_PATH = re.compile(r"/\d{1,12}/v\d{1,3}/[A-Za-z0-9:_\-]{1,120}")
_PER_PAGE: Final[int] = 1000
_DEFAULT_MAX_ROWS: Final[int] = 100_000
_MAX_ROWS_LIMIT: Final[int] = 5_000_000


class DataGoKrProvider:
    provider_id = "data-go-kr"
    title = "공공데이터포털"
    key_needed_for = frozenset({"search", "download"})

    def __init__(self, secrets: SecretStore, client: HttpClient | None = None) -> None:
        self._secrets = secrets
        self._client = client or HttpClient(["odcloud.kr", "data.go.kr"])

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult:
        cleaned = validate_query(query, limit=limit, offset=offset)
        if offset % limit:
            raise KODFCError(
                "INVALID_OFFSET: 공공데이터포털 검색의 offset은 limit의 배수여야 합니다."
            )
        document = self._api(
            CATALOG_API_URL,
            {
                "page": str(offset // limit + 1),
                "perPage": str(limit),
                "returnType": "JSON",
                "cond[title::LIKE]": cleaned,
            },
        )
        rows = document.get("data")
        if not isinstance(rows, list):
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: 공공데이터포털 목록 응답에 data가 없습니다."
            )
        items = tuple(
            dataset
            for row in rows
            if isinstance(row, dict) and (dataset := self._from_row(row)) is not None
        )
        total = document.get("matchCount", document.get("totalCount"))
        total = total if isinstance(total, int) else None
        has_more = offset + len(rows) < total if total is not None else len(rows) >= limit
        return SearchResult(items, total, offset, limit, has_more)

    def get(self, dataset_id: str) -> ProviderDataset:
        document, kind = self._catalog_document(dataset_id)
        creator = document.get("creator")
        organization = first_text(creator, "name") if isinstance(creator, dict) else None
        license_text, license_url = _license_fields(document.get("license"))
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=dataset_id,
            title=first_text(document, "name") or dataset_id,
            url=first_text(document, "url") or f"{PORTAL_URL}/data/{dataset_id}/{kind}.do",
            description=first_text(document, "description"),
            organization=organization,
            # 포털이 적은 이용허락범위 문구만 옮긴다. 주소만 있으면 문구는 없는 것으로 둔다.
            license_text=license_text,
            license_url=license_url,
            access_type="approval_required" if kind == "openapi" else "unknown",
            access_note=(
                "오픈API는 포털에서 활용신청 후 인증키로 호출합니다. 이 도구는 기관 API를 대신 "
                "호출하지 않습니다."
                if kind == "openapi"
                else "포털 상세 페이지에서 직접 받거나, list_dataset_files에 자동 변환 API가 "
                "나오면 포털에서 그 데이터의 활용신청을 한 뒤 이 도구로 받을 수 있습니다."
            ),
            formats=tuple(v.lower() for v in split_values(document.get("encodingFormat"))),
            languages=("ko",),
            keywords=split_values(document.get("keywords")),
            updated_at=first_text(document, "dateModified", "datePublished"),
            provider_metadata={
                "kind": kind,
                "category": first_text(document, "additionalType"),
                "update_cycle": first_text(document, "datasetTimeInterval"),
                "alternate_name": first_text(document, "alternateName"),
            },
        )

    def list_files(self, dataset_id: str) -> list[ProviderFile]:
        _check_id(dataset_id)
        return [
            ProviderFile(
                file_id=path,
                name=summary or path.rsplit("/", 1)[-1],
                format="csv",
                note="자동 변환 API를 페이지 단위로 받아 "
                "CSV로 저장합니다. 포털에서 활용신청이 필요합니다.",
            )
            for path, summary in self._auto_api_paths(dataset_id).items()
        ]

    def download(
        self,
        dataset_id: str,
        file_ids: list[str],
        destination: Path,
        *,
        max_bytes: int,
        options: Mapping[str, str],
    ) -> list[SavedFile]:
        _check_id(dataset_id)
        paths = self._auto_api_paths(dataset_id)
        if not paths:
            raise KODFCError(
                "NO_DOWNLOADABLE_FILES: 이 항목은 자동 변환 API가 없어 이 도구로 받을 수 없습니다. "
                "포털 상세 페이지에서 직접 받아 데이터 루트에 두고 분석하세요."
            )
        wanted = list(dict.fromkeys(file_ids)) or [next(iter(paths))]
        if any(path not in paths for path in wanted):
            raise KODFCError(
                "INVALID_FILE_ID: list_dataset_files가 돌려준 file_id만 쓸 수 있습니다."
            )
        max_rows = _max_rows(options.get("max_rows"))
        saved: list[SavedFile] = []
        remaining = max_bytes
        for path in wanted:
            # 이름에 경로의 고유 부분을 넣어, 고른 순서나 같은 요약 때문에 겹치지 않게 한다.
            label = safe_segment(paths[path] or dataset_id)[:40]
            name = f"{label}-{safe_segment(path.rsplit('/', 1)[-1])[-60:]}.csv"
            target = destination / name
            try:
                handle = target.open("xb")
            except FileExistsError as error:
                raise KODFCError(
                    "DOWNLOAD_TARGET_EXISTS: 같은 이름의 파일이 이미 있습니다."
                ) from error
            except OSError as error:
                raise KODFCError(
                    "WORKSPACE_UNAVAILABLE: 받은 자료를 저장할 수 없습니다."
                ) from error
            try:
                with handle:
                    size, digest, note = self._write_rows(
                        path, handle, max_rows=max_rows, max_bytes=remaining
                    )
            except BaseException:
                target.unlink(missing_ok=True)
                raise
            remaining -= size
            saved.append(SavedFile(name, size, digest, note))
        return saved

    def _write_rows(
        self, path: str, handle: Any, *, max_rows: int, max_bytes: int
    ) -> tuple[int, str, str | None]:
        """자동 변환 API를 쪽 단위로 받아 CSV로 쓴다. (바이트, 지문, 잘림 안내)를 돌려준다."""

        digest = hashlib.sha256()
        size = 0
        columns: list[str] = []
        dropped: set[str] = set()
        written = 0
        received = 0
        total: int | None = None
        page = 1
        exhausted = False

        def emit(values: list[str]) -> None:
            nonlocal size
            buffer = io.StringIO(newline="")
            csv.writer(buffer).writerow(values)
            data = buffer.getvalue().encode("utf-8")
            size += len(data)
            if size > max_bytes:
                raise KODFCError(
                    "DOWNLOAD_TOO_LARGE: 받은 자료가 내려받기 상한을 넘습니다. options.max_rows를 "
                    "줄이세요."
                )
            digest.update(data)
            handle.write(data)

        while written < max_rows:
            try:
                document = self._api(
                    API_URL + path,
                    {"page": str(page), "perPage": str(_PER_PAGE), "returnType": "JSON"},
                )
            except KODFCError as error:
                if error.code == "PROVIDER_AUTH_FAILED":
                    raise KODFCError(
                        "PROVIDER_ACCESS_NOT_APPROVED: "
                        "공공데이터포털이 호출을 거부했습니다. 포털에서 "
                        "이 데이터의 오픈API 활용신청이 승인됐는지 확인하세요."
                    ) from error
                raise
            rows = document.get("data")
            if not isinstance(rows, list):
                raise KODFCError(
                    "PROVIDER_RESPONSE_INVALID: 공공데이터포털 자료 응답에 data가 없습니다."
                )
            rows = [row for row in rows if isinstance(row, dict)]
            # 0이나 음수는 "모름"으로 본다. 받은 행보다 작은 값도 믿지 않는다.
            reported = document.get("totalCount")
            if isinstance(reported, int) and not isinstance(reported, bool) and reported > 0:
                total = reported
            if not rows:
                exhausted = True
                break
            received += len(rows)
            if not columns:
                columns = list(dict.fromkeys(key for row in rows for key in row))
                emit(columns)
            for row in rows[: max_rows - written]:
                dropped.update(key for key in row if key not in columns)
                emit(["" if row.get(key) is None else str(row[key]) for key in columns])
                written += 1
            # 서버가 한 쪽 크기를 줄여 줄 수 있으므로 쪽 번호가 아니라 받은 행 수로 끝을 판단한다.
            if total is not None and received >= total:
                exhausted = True
                break
            page += 1
        if not columns:
            raise KODFCError("PROVIDER_NOT_FOUND: 공공데이터포털이 자료 행을 돌려주지 않았습니다.")
        notes = []
        if not exhausted:
            # 끝을 확인하지 못하고 max_rows에서 멈춘 경우다.
            known = f"전체 {total:,}행 중 " if total is not None and total > written else ""
            notes.append(
                f"{known}{written:,}행만 받았습니다(max_rows={max_rows:,}). 더 받으려면 "
                "options.max_rows를 늘리세요."
            )
        elif written < received:
            notes.append(
                f"받은 {received:,}행 중 {written:,}행만 저장했습니다(max_rows={max_rows:,})."
            )
        if dropped:
            notes.append(f"첫 쪽에 없던 열 {len(dropped)}개는 저장하지 않았습니다.")
        return size, digest.hexdigest(), " ".join(notes) or None

    def _api(self, url: str, params: Mapping[str, str]) -> dict[str, Any]:
        response = self._client.get(
            url,
            params=params,
            headers={"Authorization": f"Infuser {self._secrets.require(self.provider_id)}"},
        )
        raise_for_status(response.status, url)
        document = response.json()
        if not isinstance(document, dict):
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: 공공데이터포털 응답 형식이 예상과 다릅니다."
            )
        return document

    def _auto_api_paths(self, dataset_id: str) -> dict[str, str]:
        """자동 변환 API의 경로와 이름. Swagger가 없으면 빈 사전이다."""

        response = self._client.get(OAS_URL, params={"namespace": f"{dataset_id}/v1"})
        if response.status == 404:
            return {}
        raise_for_status(response.status, OAS_URL)
        try:
            document = response.json()
        except KODFCError:
            return {}
        paths = document.get("paths") if isinstance(document, dict) else None
        if not isinstance(paths, dict):
            return {}
        prefix = f"/{dataset_id}/"
        result: dict[str, str] = {}
        for path, operations in paths.items():
            if not isinstance(path, str) or not _AUTO_API_PATH.fullmatch(path):
                continue
            if not path.startswith(prefix):
                continue
            operation = operations.get("get") if isinstance(operations, dict) else None
            summary = first_text(operation, "summary") if isinstance(operation, dict) else None
            result[path] = summary or ""
        return result

    def _catalog_document(self, dataset_id: str) -> tuple[dict[str, Any], str]:
        _check_id(dataset_id)
        for kind in _KINDS:
            url = f"{PORTAL_URL}/catalog/{dataset_id}/{kind}.json"
            response = self._client.get(url)
            if response.status == 404:
                continue
            raise_for_status(response.status, url)
            try:
                document = response.json()
            except KODFCError:
                continue
            if isinstance(document, dict) and document.get("name"):
                return document, kind
        raise KODFCError(
            "PROVIDER_NOT_FOUND: 공공데이터포털에서 해당 ID의 공개 메타데이터를 찾지 못했습니다."
        )

    def _from_row(self, row: Mapping[str, Any]) -> ProviderDataset | None:
        page_url = first_text(row, "page_url")
        match = _PAGE_URL.search(page_url or "")
        dataset_id = match.group(1) if match else first_text(row, "id")
        title = first_text(row, "title")
        if dataset_id is None or not dataset_id.isdigit() or title is None:
            return None
        kind = match.group(2) if match else None
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=dataset_id,
            title=title,
            url=page_url or f"{PORTAL_URL}/data/{dataset_id}/fileData.do",
            description=first_text(row, "desc"),
            organization=first_text(row, "org_nm"),
            access_type="approval_required" if kind == "openapi" else "unknown",
            formats=tuple(value.lower() for value in split_values(row.get("ext"))),
            languages=("ko",),
            keywords=split_values(row.get("keywords")),
            updated_at=first_text(row, "updated_at"),
            provider_metadata={
                "kind": kind,
                "list_type": first_text(row, "list_type"),
                "category": first_text(row, "new_category_nm", "category_nm"),
                "providing_scope": first_text(row, "providing_scope"),
            },
        )


def _license_fields(value: object) -> tuple[str | None, str | None]:
    """상세 JSON의 ``license``를 (문구, 주소)로 나눈다.

    포털은 이 값을 schema.org ``CreativeWork`` 객체(``name``, ``url``)로 주며, 문구나 주소 하나만
    줄 수도 있다. 주소처럼 보이는 문구는 문구로 옮기지 않는다.
    """

    if isinstance(value, Mapping):
        text, url = first_text(value, "name"), first_text(value, "url")
    else:
        text, url = text_or_none(value), None
    if text is not None and text.startswith(("https://", "http://")):
        text, url = None, url or text
    if url is not None and not url.startswith(("https://", "http://")):
        url = None
    return text, url


def _check_id(dataset_id: str) -> None:
    if not dataset_id.isdigit() or len(dataset_id) > 12:
        raise KODFCError("INVALID_DATASET_ID: 공공데이터포털 ID는 숫자입니다(예: 15012345).")


def _max_rows(value: str | None) -> int:
    if value is None:
        return _DEFAULT_MAX_ROWS
    if not value.isdigit() or not 1 <= int(value) <= _MAX_ROWS_LIMIT:
        raise KODFCError(
            f"INVALID_OPTION: max_rows는 1 이상 {_MAX_ROWS_LIMIT:,} 이하 정수여야 합니다."
        )
    return int(value)
