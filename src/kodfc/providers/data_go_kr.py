"""공공데이터포털(data.go.kr) 커넥터.

- 검색: 목록개방현황 조회서비스 ``https://api.odcloud.kr/api/15077093/v1/dataset``
  (``Authorization: Infuser <키>`` 헤더, ``cond[title::LIKE]`` 필터). 포털에서 이 서비스의
  활용신청이 필요하다.
- 상세·파일: 포털이 공개하는 schema.org JSON ``https://www.data.go.kr/catalog/{id}/fileData.json``
  (오픈API는 ``openapi.json``). 키가 필요 없다.

응답 필드 이름은 서비스 개정에 따라 달라질 수 있어 후보 이름을 순서대로 찾고, 원래 행을
``provider_metadata``에 그대로 남긴다. 개별 오픈API 호출(활용신청 필요)은 이 커넥터 범위 밖이다.
"""

from __future__ import annotations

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

CATALOG_API_URL: Final[str] = "https://api.odcloud.kr/api/15077093/v1/dataset"
PORTAL_URL: Final[str] = "https://www.data.go.kr"
_KINDS: Final[tuple[str, ...]] = ("fileData", "openapi")


class DataGoKrProvider:
    provider_id = "data-go-kr"
    title = "공공데이터포털"
    key_needed_for = frozenset({"search"})

    def __init__(self, secrets: SecretStore, client: HttpClient | None = None) -> None:
        self._secrets = secrets
        self._client = client or HttpClient(["api.odcloud.kr", "data.go.kr"])

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult:
        cleaned = validate_query(query, limit=limit, offset=offset)
        if offset % limit:
            raise KODFCError(
                "INVALID_OFFSET: 공공데이터포털 검색의 offset은 limit의 배수여야 합니다."
            )
        response = self._client.get(
            CATALOG_API_URL,
            params={
                "page": str(offset // limit + 1),
                "perPage": str(limit),
                "returnType": "JSON",
                "cond[title::LIKE]": cleaned,
            },
            headers={"Authorization": f"Infuser {self._secrets.require(self.provider_id)}"},
        )
        raise_for_status(response.status, CATALOG_API_URL)
        document = response.json()
        rows = document.get("data") if isinstance(document, dict) else None
        if not isinstance(rows, list):
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: 공공데이터포털 목록 응답 형식이 예상과 다릅니다."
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
        license_value = text_or_none(document.get("license"))
        files = _distributions(document)
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=dataset_id,
            title=first_text(document, "name") or dataset_id,
            url=first_text(document, "url") or f"{PORTAL_URL}/data/{dataset_id}/{kind}.do",
            description=first_text(document, "description"),
            organization=organization,
            license_text=license_value,
            license_url=license_value if (license_value or "").startswith("https://") else None,
            access_type=(
                "approval_required" if kind == "openapi" else "open" if files else "unknown"
            ),
            access_note=_access_note(kind, bool(files)),
            formats=tuple(dict.fromkeys(f.format for f in files if f.format)),
            languages=("ko",),
            keywords=split_values(document.get("keywords")),
            updated_at=first_text(document, "dateModified", "datePublished"),
            provider_metadata={"kind": kind, "schema_org": document},
        )

    def list_files(self, dataset_id: str) -> list[ProviderFile]:
        document, _ = self._catalog_document(dataset_id)
        return _distributions(document)

    def download(
        self,
        dataset_id: str,
        file_ids: list[str],
        destination: Path,
        *,
        max_bytes: int,
        options: Mapping[str, str],
    ) -> list[SavedFile]:
        document, _ = self._catalog_document(dataset_id)
        files = _distributions(document)
        if not files:
            raise KODFCError(
                "NO_DOWNLOADABLE_FILES: 이 항목은 받을 수 있는 파일 주소를 공개하지 않습니다. "
                "포털 상세 페이지에서 제공 방식을 확인하세요."
            )
        urls = _distribution_urls(document)
        wanted = file_ids or [files[0].file_id]
        unknown = [file_id for file_id in wanted if file_id not in urls]
        if unknown:
            raise KODFCError(
                "INVALID_FILE_ID: list_dataset_files가 돌려준 file_id만 쓸 수 있습니다."
            )
        saved: list[SavedFile] = []
        remaining = max_bytes
        by_id = {item.file_id: item for item in files}
        for file_id in dict.fromkeys(wanted):
            name = safe_segment(by_id[file_id].name, fallback=f"file-{file_id}")
            result = self._client.download(urls[file_id], destination / name, max_bytes=remaining)
            remaining -= result.size_bytes
            saved.append(SavedFile(name, result.size_bytes, result.sha256))
        return saved

    def _catalog_document(self, dataset_id: str) -> tuple[dict[str, Any], str]:
        if not dataset_id.isdigit() or len(dataset_id) > 12:
            raise KODFCError("INVALID_DATASET_ID: 공공데이터포털 ID는 숫자입니다(예: 15012345).")
        for kind in _KINDS:
            url = f"{PORTAL_URL}/catalog/{dataset_id}/{kind}.json"
            response = self._client.get(url)
            if response.status == 404:
                continue
            raise_for_status(response.status, url)
            document = response.json()
            if isinstance(document, dict) and document.get("name"):
                return document, kind
        raise KODFCError(
            "PROVIDER_NOT_FOUND: 공공데이터포털에서 해당 ID의 공개 메타데이터를 찾지 못했습니다."
        )

    def _from_row(self, row: Mapping[str, Any]) -> ProviderDataset | None:
        dataset_id = first_text(row, "list_id", "id", "data_id", "public_data_pk")
        title = first_text(row, "title", "list_title", "data_nm")
        if dataset_id is None or title is None:
            return None
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=dataset_id,
            title=title,
            url=first_text(row, "page_url", "url") or f"{PORTAL_URL}/data/{dataset_id}/fileData.do",
            description=first_text(row, "desc", "description"),
            organization=first_text(row, "org_nm", "organization", "provider"),
            license_text=first_text(row, "license", "use_prmisn_ennc"),
            formats=split_values(first_text(row, "ext", "extension", "data_format")),
            languages=("ko",),
            keywords=split_values(first_text(row, "keywords", "keyword")),
            updated_at=first_text(row, "updated_at", "updt_dt", "modified_date"),
            provider_metadata={"row": dict(row)},
        )


def _access_note(kind: str, has_files: bool) -> str:
    if kind == "openapi":
        return (
            "오픈API는 포털에서 활용신청 후 인증키로 호출합니다. 이 도구는 개별 API를 대신 "
            "호출하지 않습니다."
        )
    if has_files:
        return "포털이 파일 주소를 공개한 파일데이터입니다."
    return "파일 주소가 공개되어 있지 않습니다. 포털 상세 페이지에서 제공 방식을 확인하세요."


def _distribution_entries(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = document.get("distribution")
    entries = raw if isinstance(raw, list) else [raw]
    return [entry for entry in entries if isinstance(entry, dict) and entry.get("contentUrl")]


def _distributions(document: Mapping[str, Any]) -> list[ProviderFile]:
    title = first_text(document, "name") or "data"
    files = []
    for index, entry in enumerate(_distribution_entries(document), start=1):
        extension = first_text(entry, "encodingFormat", "fileFormat")
        suffix = f".{extension.lower()}" if extension and extension.isalnum() else ""
        files.append(
            ProviderFile(
                file_id=str(index),
                name=first_text(entry, "name") or f"{title}{suffix}",
                format=extension.lower() if extension else None,
            )
        )
    return files


def _distribution_urls(document: Mapping[str, Any]) -> dict[str, str]:
    return {
        str(index): str(entry["contentUrl"])
        for index, entry in enumerate(_distribution_entries(document), start=1)
    }
