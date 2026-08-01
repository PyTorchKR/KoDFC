"""NIA가 공개한 AIHub 데이터셋 정보 CSV의 오프라인 어댑터."""

from __future__ import annotations

from dataclasses import dataclass, field

from kodfc.collectors.adapters import DEFAULT_MAX_PAYLOAD_BYTES, CsvSourceAdapter
from kodfc.collectors.aihub import (
    AIHUB_DATASET_HOSTS,
    AIHUB_SOURCE_ID,
    AIHUB_SOURCE_NAME,
)
from kodfc.collectors.models import RawRecord
from kodfc.collectors.normalize import CatalogFieldMapping, MappingNormalizer

NIA_AIHUB_CATALOG_SOURCE_URL = "https://www.data.go.kr/data/15135578/fileData.do"
NIA_AIHUB_CATALOG_LICENSE_URL = "https://www.kogl.or.kr/info/license.do"
NIA_AIHUB_DATASET_PATHS = ("/aihubdata/data/view.do",)
NIA_AIHUB_CATALOG_HEADERS = (
    "구축년도",
    "데이터명",
    "분야",
    "유형",
    "소개",
    "링크",
)


@dataclass(frozen=True, slots=True)
class NIAAIHubCatalogCsvAdapter:
    """NIA 공공데이터포털의 AIHub 데이터셋 정보 CSV를 읽는다.

    공식 여섯 개 헤더와 순서가 달라지면 제공처 형식 변경으로 보고 거부한다.
    네트워크, 로그인, API 키 또는 AIHub 원본 다운로드 기능은 포함하지 않는다.
    """

    payload: str
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES
    source_id: str = field(init=False, default=AIHUB_SOURCE_ID)

    def __post_init__(self) -> None:
        if self.max_payload_bytes < 1:
            raise ValueError("max_payload_bytes는 1 이상이어야 합니다.")

    def records(self) -> tuple[RawRecord, ...]:
        """공식 CSV 헤더를 검증한 원시 레코드를 반환한다."""

        return CsvSourceAdapter(
            source_id=self.source_id,
            payload=self.payload,
            max_payload_bytes=self.max_payload_bytes,
            expected_headers=NIA_AIHUB_CATALOG_HEADERS,
        ).records()


def create_nia_aihub_catalog_normalizer() -> MappingNormalizer:
    """공식 NIA CSV 열을 보수적인 KODFC 카탈로그 초안으로 정규화한다."""

    return MappingNormalizer(
        source_id=AIHUB_SOURCE_ID,
        source_name=AIHUB_SOURCE_NAME,
        fields=CatalogFieldMapping(
            dataset_url="링크",
            name_ko="데이터명",
            description_ko="소개",
            published_year="구축년도",
        ),
        required_source_dataset_id=True,
        allowed_dataset_hosts=AIHUB_DATASET_HOSTS,
        allowed_dataset_paths=NIA_AIHUB_DATASET_PATHS,
        source_dataset_id_from_url_query_key="dataSetSn",
        provenance_source_urls=(NIA_AIHUB_CATALOG_SOURCE_URL,),
    )
