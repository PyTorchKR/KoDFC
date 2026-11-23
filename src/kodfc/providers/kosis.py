"""KOSIS 국가통계포털 공유서비스(OpenAPI) 커넥터.

요청 형식 근거: https://kosis.kr/openapi/devGuide/devGuide_0701List.do (통합검색),
devGuide_0201List.do (통계자료, 통계표선택 방법),
devGuide_060101List.do (통계표설명 getMeta). 한 번에 40,000셀까지 받을 수 있다.
데이터셋 ID는 ``기관ID:통계표ID``(예: ``101:DT_1B040A3``)다.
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
    validate_query,
)
from kodfc.secrets import SecretStore

BASE_URL: Final[str] = "https://kosis.kr/openapi"
USE_GUIDE_URL: Final[str] = "https://stat.kosis.kr/nsistN/kosisUseGuide.do"
_ACCESS_NOTE: Final[str] = (
    "KOSIS 공유서비스 인증키로 통계표 수치를 조회합니다. 이용조건은 KOSIS 통계정보 이용지침과 "
    "통계표별 안내를 원문에서 확인하세요(이 도구는 조건을 판정하지 않습니다)."
)
_PERIOD_TYPE = re.compile(r"^[A-Z]{1,2}$")
_MAX_RESPONSE_BYTES: Final[int] = 64 * 1024 * 1024
_DEFAULT_PERIODS: Final[int] = 12
_MAX_PERIODS: Final[int] = 600
_COLUMN_ORDER: Final[tuple[str, ...]] = (
    "PRD_DE",
    "PRD_SE",
    "C1",
    "C1_NM",
    "C2",
    "C2_NM",
    "C3",
    "C3_NM",
    "ITM_ID",
    "ITM_NM",
    "UNIT_NM",
    "DT",
)


class KosisProvider:
    provider_id = "kosis"
    title = "KOSIS 국가통계포털"
    key_needed_for = frozenset({"search", "get", "list_files", "download"})

    def __init__(self, secrets: SecretStore, client: HttpClient | None = None) -> None:
        self._secrets = secrets
        self._client = client or HttpClient(["kosis.kr"])

    def search(self, query: str, *, limit: int, offset: int) -> SearchResult:
        cleaned = validate_query(query, limit=limit, offset=offset)
        if offset % limit:
            raise KODFCError("INVALID_OFFSET: KOSIS 검색의 offset은 limit의 배수여야 합니다.")
        rows = self._call(
            "/statisticsSearch.do",
            {
                "method": "getList",
                "searchNm": cleaned,
                "startCount": str(offset // limit + 1),
                "resultCount": str(limit),
            },
        )
        items = tuple(self._from_search_row(row) for row in rows if _table_ref(row))
        return SearchResult(items, None, offset, limit, has_more=len(rows) >= limit)

    def get(self, dataset_id: str) -> ProviderDataset:
        org_id, table_id = _split_id(dataset_id)
        params = {"method": "getMeta", "orgId": org_id, "tblId": table_id}
        table = self._call("/statisticsData.do", {**params, "type": "TBL"})
        periods = self._call("/statisticsData.do", {**params, "type": "PRD"}, allow_empty=True)
        title = first_text(table[0], "TBL_NM", "TBL_NM_ENG") if table else None
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=dataset_id,
            title=title or dataset_id,
            url=_table_url(org_id, table_id),
            license_url=USE_GUIDE_URL,
            access_type="api_key",
            access_note=_ACCESS_NOTE,
            formats=("csv",),
            languages=("ko",),
            modalities=("tabular",),
            provider_metadata={"table": table[:1], "periods": periods[:20]},
        )

    def list_files(self, dataset_id: str) -> list[ProviderFile]:
        _split_id(dataset_id)
        return [
            ProviderFile(
                file_id="data",
                name="data.csv",
                format="csv",
                note=(
                    "전체 분류·항목의 최근 시점을 CSV로 받습니다. options.periods(기본 12)와 "
                    "options.prd_se(수록주기, 예: "
                    "M·Q·Y)를 줄 수 있고 요청당 40,000셀 제한이 있습니다."
                ),
            )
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
        org_id, table_id = _split_id(dataset_id)
        if file_ids not in ([], ["data"]):
            raise KODFCError("INVALID_FILE_ID: KOSIS는 file_id로 data만 받습니다.")
        periods = _periods(options.get("periods"))
        meta = {"method": "getMeta", "orgId": org_id, "tblId": table_id}
        period_type = options.get("prd_se") or self._default_period_type(meta)
        if not _PERIOD_TYPE.match(period_type):
            raise KODFCError("INVALID_OPTION: prd_se는 영문 대문자 1~2자입니다(예: M, Q, Y).")
        levels = self._classification_levels(meta)
        params = {
            "method": "getList",
            "orgId": org_id,
            "tblId": table_id,
            "itmId": "ALL",
            "prdSe": period_type,
            "newEstPrdCnt": str(periods),
            "jsonVD": "Y",
        }
        params.update({f"objL{index}": "ALL" for index in range(1, levels + 1)})
        rows = self._call(
            "/Param/statisticsParameterData.do",
            params,
            max_bytes=min(max_bytes, _MAX_RESPONSE_BYTES),
        )
        payload = _rows_to_csv(rows)
        if len(payload) > max_bytes:
            raise KODFCError("DOWNLOAD_TOO_LARGE: KOSIS 결과가 내려받기 상한을 넘습니다.")
        name = safe_segment(f"{table_id}-{period_type}-latest{periods}.csv")
        target = destination / name
        try:
            with target.open("xb") as handle:
                handle.write(payload)
        except FileExistsError as error:
            raise KODFCError(
                "DOWNLOAD_TARGET_EXISTS: 같은 조건으로 받은 파일이 이미 있습니다."
            ) from error
        except OSError as error:
            raise KODFCError("WORKSPACE_UNAVAILABLE: 받은 자료를 저장할 수 없습니다.") from error
        return [SavedFile(name, len(payload), hashlib.sha256(payload).hexdigest())]

    def _default_period_type(self, meta: Mapping[str, str]) -> str:
        rows = self._call("/statisticsData.do", {**meta, "type": "PRD"}, allow_empty=True)
        for row in rows:
            value = first_text(row, "PRD_SE")
            if value:
                return value
        raise KODFCError(
            "PROVIDER_RESPONSE_INVALID: 수록주기를 찾지 못했습니다. options.prd_se를 지정하세요."
        )

    def _classification_levels(self, meta: Mapping[str, str]) -> int:
        rows = self._call("/statisticsData.do", {**meta, "type": "ITM"}, allow_empty=True)
        objects = {
            first_text(row, "OBJ_ID")
            for row in rows
            if first_text(row, "OBJ_ID") not in {None, "ITEM"}
        }
        return min(max(len(objects), 1), 8)

    def _call(
        self,
        path: str,
        params: Mapping[str, str],
        *,
        allow_empty: bool = False,
        max_bytes: int | None = None,
    ) -> list[dict[str, Any]]:
        query = {**params, "apiKey": self._secrets.require(self.provider_id), "format": "json"}
        url = BASE_URL + path
        response = (
            self._client.get(url, params=query, max_bytes=max_bytes)
            if max_bytes is not None
            else self._client.get(url, params=query)
        )
        raise_for_status(response.status, url)
        document = response.json()
        if isinstance(document, dict) and ("err" in document or "errMsg" in document):
            code = str(document.get("err", ""))
            message = str(document.get("errMsg", ""))[:200]
            if code == "30" and allow_empty:
                return []
            if code in {"10", "11", "12"}:
                raise KODFCError(f"PROVIDER_AUTH_FAILED: KOSIS 인증키 오류({code}). {message}")
            if code == "30":
                raise KODFCError(f"PROVIDER_NOT_FOUND: KOSIS에 해당 자료가 없습니다. {message}")
            if code == "31":
                raise KODFCError(
                    "DOWNLOAD_TOO_LARGE: KOSIS 요청당 40,000셀 제한을 넘었습니다. "
                    "options.periods를 줄이세요."
                )
            if code in {"40", "41", "42"}:
                raise KODFCError(f"PROVIDER_RATE_LIMITED: KOSIS 호출 제한({code}). {message}")
            raise KODFCError(f"PROVIDER_UNAVAILABLE: KOSIS 오류({code}). {message}")
        if not isinstance(document, list):
            raise KODFCError("PROVIDER_RESPONSE_INVALID: KOSIS 응답 형식이 예상과 다릅니다.")
        return [row for row in document if isinstance(row, dict)]

    def _from_search_row(self, row: Mapping[str, Any]) -> ProviderDataset:
        org_id = str(row["ORG_ID"]).strip()
        table_id = str(row["TBL_ID"]).strip()
        start = first_text(row, "STRT_PRD_DE")
        end = first_text(row, "END_PRD_DE")
        return ProviderDataset(
            provider=self.provider_id,
            dataset_id=f"{org_id}:{table_id}",
            title=first_text(row, "TBL_NM") or table_id,
            url=first_text(row, "LINK_URL", "TBL_VIEW_URL") or _table_url(org_id, table_id),
            description=first_text(row, "CONTENTS", "STAT_NM"),
            organization=first_text(row, "ORG_NM"),
            license_url=USE_GUIDE_URL,
            access_type="api_key",
            access_note=_ACCESS_NOTE,
            formats=("csv",),
            languages=("ko",),
            modalities=("tabular",),
            updated_at=end,
            provider_metadata={
                "stat_name": first_text(row, "STAT_NM"),
                "path": first_text(row, "MT_ATITLE"),
                "period_start": start,
                "period_end": end,
            },
        )


def _table_ref(row: Mapping[str, Any]) -> bool:
    return bool(first_text(row, "ORG_ID") and first_text(row, "TBL_ID"))


def _split_id(dataset_id: str) -> tuple[str, str]:
    org_id, separator, table_id = dataset_id.partition(":")
    valid = separator and org_id.isalnum() and table_id.replace("_", "").isalnum()
    if not valid or len(dataset_id) > 80:
        raise KODFCError(
            "INVALID_DATASET_ID: KOSIS ID는 '기관ID:통계표ID' 형식입니다(예: 101:DT_1B040A3)."
        )
    return org_id, table_id


def _table_url(org_id: str, table_id: str) -> str:
    return f"https://kosis.kr/statHtml/statHtml.do?orgId={org_id}&tblId={table_id}"


def _periods(value: str | None) -> int:
    if value is None:
        return _DEFAULT_PERIODS
    if not value.isdigit() or not 1 <= int(value) <= _MAX_PERIODS:
        raise KODFCError(f"INVALID_OPTION: periods는 1 이상 {_MAX_PERIODS} 이하 정수여야 합니다.")
    return int(value)


def _rows_to_csv(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        raise KODFCError("PROVIDER_NOT_FOUND: KOSIS가 해당 조건의 수치를 돌려주지 않았습니다.")
    seen = {key for row in rows for key in row}
    columns = [name for name in _COLUMN_ORDER if name in seen]
    columns.extend(sorted(seen - set(columns)))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: "" if row.get(key) is None else str(row[key]) for key in columns})
    return buffer.getvalue().encode("utf-8")
