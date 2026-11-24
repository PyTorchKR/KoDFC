"""Hugging Face Hub 데이터셋 커넥터.

Hub HTTP API를 직접 호출한다(https://huggingface.co/docs/hub/api). 공개 데이터셋은 토큰 없이
조회할 수 있고, 비공개·gated 데이터셋은 사용자의 토큰이 필요하다. 파일은 조회 시점의 커밋
(``sha``)에서 받아 같은 버전을 다시 받을 수 있게 한다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final
from urllib.parse import quote, urljoin

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, raise_for_status
from kodfc.providers.base import (
    ProviderDataset,
    ProviderFile,
    SavedFile,
    SearchResult,
    safe_relative_path,
    split_values,
    text_or_none,
    validate_query,
)
from kodfc.secrets import SecretStore

HUB_URL: Final[str] = "https://huggingface.co"
_REPO_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}(/[A-Za-z0-9][A-Za-z0-9._-]{0,95})?$")
_REVISION = re.compile(r"^[0-9a-f]{40}$")
_MAX_FILES_PER_CALL: Final[int] = 200
_MAX_SEARCH_WINDOW: Final[int] = 500
_MAX_TREE_PAGES: Final[int] = 50
_NEXT_LINK = re.compile(r'<([^>]+)>\s*;\s*rel="next"')
_FILE_PATH = re.compile(r"[^\\\x00-\x1f?#]{1,500}")


class HuggingFaceProvider:
    provider_id = "huggingface"
    title = "Hugging Face Hub"
    key_needed_for: frozenset[str] = frozenset()

    def __init__(self, secrets: SecretStore, client: HttpClient | None = None) -> None:
        self._secrets = secrets
        self._client = client or HttpClient(["huggingface.co", "hf.co"])

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult:
        cleaned = validate_query(query, limit=limit, offset=offset)
        if offset + limit > _MAX_SEARCH_WINDOW:
            raise KODFCError(
                f"INVALID_OFFSET: Hugging Face 검색은 앞에서 {_MAX_SEARCH_WINDOW}건까지만 봅니다. "
                "검색어를 좁히세요."
            )
        # Hub 목록 API는 offset이 없어 앞에서부터 받아 잘라 낸다.
        url = f"{HUB_URL}/api/datasets"
        response = self._client.get(
            url,
            params={"search": cleaned, "limit": str(offset + limit + 1), "full": "true"},
            headers=self._headers(),
        )
        raise_for_status(response.status, url)
        rows = response.json()
        if not isinstance(rows, list):
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: Hugging Face 목록 응답 형식이 예상과 다릅니다."
            )
        page = [row for row in rows if isinstance(row, dict)][offset : offset + limit]
        return SearchResult(
            tuple(self._dataset(row) for row in page if row.get("id")),
            None,
            offset,
            limit,
            has_more=len(rows) > offset + limit,
            note="한국어 자료만 보려면 검색어에 korean 또는 한국어 낱말을 넣으세요.",
        )

    def get(self, dataset_id: str) -> ProviderDataset:
        return self._dataset(self._info(dataset_id))

    def list_files(self, dataset_id: str) -> list[ProviderFile]:
        return self._tree(dataset_id, _revision(self._info(dataset_id)))

    def _tree(self, dataset_id: str, revision: str) -> list[ProviderFile]:
        url: str | None = f"{HUB_URL}/api/datasets/{dataset_id}/tree/{revision}"
        params: dict[str, str] | None = {"recursive": "true"}
        entries: list[Any] = []
        # 파일이 많으면 Link 헤더(rel="next")로 다음 쪽을 준다.
        for _ in range(_MAX_TREE_PAGES):
            if url is None:
                break
            response = self._client.get(url, params=params, headers=self._headers())
            raise_for_status(response.status, url)
            page = response.json()
            if not isinstance(page, list):
                raise KODFCError(
                    "PROVIDER_RESPONSE_INVALID: Hugging Face 파일 목록 형식이 예상과 다릅니다."
                )
            entries.extend(page)
            match = _NEXT_LINK.search(response.headers.get("link", ""))
            url, params = (urljoin(url, match.group(1)) if match else None), None
        if url is not None:
            raise KODFCError(
                "PROVIDER_RESPONSE_TOO_LARGE: 파일이 너무 많아 목록을 끝까지 읽지 못했습니다. "
                "Hub 페이지에서 받을 파일 경로를 확인해 file_ids로 지정하세요."
            )
        files = []
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("type") != "file":
                continue
            path = text_or_none(entry.get("path"))
            if path is None:
                continue
            size = entry.get("size")
            extension = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else None
            files.append(
                ProviderFile(path, path, size if isinstance(size, int) else None, extension)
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
        revision = _revision(self._info(dataset_id))
        wanted = list(dict.fromkeys(file_ids))
        if wanted:
            # 파일을 지정하면 전체 목록을 읽지 않는다(파일이 매우 많은 저장소도 받을 수 있게).
            if len(wanted) > _MAX_FILES_PER_CALL:
                raise KODFCError(
                    f"FILE_SELECTION_REQUIRED: 한 번에 {_MAX_FILES_PER_CALL}개까지만 받습니다."
                )
            if not all(
                _FILE_PATH.fullmatch(path) and ".." not in path.split("/") for path in wanted
            ):
                raise KODFCError("INVALID_FILE_ID: 파일 경로 형식이 올바르지 않습니다.")
        else:
            wanted = sorted(item.file_id for item in self._tree(dataset_id, revision))
            if len(wanted) > _MAX_FILES_PER_CALL:
                raise KODFCError(
                    f"FILE_SELECTION_REQUIRED: 파일이 {len(wanted):,}개입니다. 한 번에 "
                    f"{_MAX_FILES_PER_CALL}개까지만 받으니 file_id를 골라 주세요."
                )
        saved: list[SavedFile] = []
        remaining = max_bytes
        for path in wanted:
            relative = safe_relative_path(path)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            url = f"{HUB_URL}/datasets/{dataset_id}/resolve/{revision}/{quote(path)}"
            try:
                result = self._client.download(
                    url, target, headers=self._headers(), max_bytes=remaining
                )
            except KODFCError as error:
                if error.code == "PROVIDER_NOT_FOUND":
                    raise KODFCError(
                        "INVALID_FILE_ID: 저장소에 없는 파일입니다. list_dataset_files가 돌려준 "
                        "file_id를 쓰세요."
                    ) from error
                raise
            remaining -= result.size_bytes
            saved.append(SavedFile(relative, result.size_bytes, result.sha256))
        return saved

    def _info(self, dataset_id: str) -> dict[str, Any]:
        if not _REPO_ID.match(dataset_id) or ".." in dataset_id:
            raise KODFCError(
                "INVALID_DATASET_ID: Hugging Face ID는 '소유자/이름' 형식입니다(예: klue/klue)."
            )
        url = f"{HUB_URL}/api/datasets/{dataset_id}"
        response = self._client.get(url, headers=self._headers())
        if response.status in {401, 403}:
            raise KODFCError(
                "PROVIDER_ACCESS_NOT_APPROVED: "
                "비공개이거나 접근 동의가 필요한(gated) 데이터셋입니다. "
                "Hub에서 접근 조건에 동의한 뒤 `kodfc auth set huggingface`로 토큰을 설정하세요."
            )
        raise_for_status(response.status, url)
        document = response.json()
        if not isinstance(document, dict) or not document.get("id"):
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: Hugging Face 상세 응답 형식이 예상과 다릅니다."
            )
        return document

    def _headers(self) -> dict[str, str]:
        token = self._secrets.get(self.provider_id)
        return {"Authorization": f"Bearer {token}"} if token else {}

    def _dataset(self, row: Mapping[str, Any]) -> ProviderDataset:
        dataset_id = str(row["id"])
        card = row.get("cardData")
        card = card if isinstance(card, dict) else {}
        tags = split_values(row.get("tags"))
        gated = row.get("gated")
        private = bool(row.get("private"))
        if private:
            access_type, note = "login", "비공개 저장소입니다. 권한이 있는 토큰이 필요합니다."
        elif gated not in (None, False, "false"):
            access_type, note = "gated", "Hub에서 접근 조건에 동의해야 받을 수 있습니다."
        else:
            access_type, note = "open", None
        license_text = text_or_none(card.get("license")) or _tag_value(tags, "license")
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=dataset_id,
            title=text_or_none(card.get("pretty_name")) or dataset_id,
            url=f"{HUB_URL}/datasets/{dataset_id}",
            description=text_or_none(row.get("description")),
            organization=text_or_none(row.get("author")) or dataset_id.split("/")[0],
            license_text=license_text,
            access_type=access_type,
            access_note=note,
            formats=_tag_values(tags, "format"),
            languages=split_values(card.get("language")) or _tag_values(tags, "language"),
            modalities=_tag_values(tags, "modality"),
            tasks=split_values(card.get("task_categories")) or _tag_values(tags, "task_categories"),
            keywords=tuple(tag for tag in tags if ":" not in tag)[:30],
            updated_at=text_or_none(row.get("lastModified")),
            provider_metadata={
                "sha": text_or_none(row.get("sha")),
                "downloads": row.get("downloads"),
                "likes": row.get("likes"),
                "size_categories": list(split_values(card.get("size_categories"))),
                "gated": gated,
            },
        )


def _revision(info: Mapping[str, Any]) -> str:
    sha = text_or_none(info.get("sha"))
    if sha is None or not _REVISION.match(sha):
        raise KODFCError("PROVIDER_RESPONSE_INVALID: Hugging Face가 커밋 식별자를 주지 않았습니다.")
    return sha


def _tag_values(tags: tuple[str, ...], prefix: str) -> tuple[str, ...]:
    marker = prefix + ":"
    return tuple(tag[len(marker) :] for tag in tags if tag.startswith(marker))


def _tag_value(tags: tuple[str, ...], prefix: str) -> str | None:
    values = _tag_values(tags, prefix)
    return values[0] if values else None
