"""저장된 AIHub 메타데이터 snapshot을 읽는 오프라인 어댑터."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from kodfc.collectors.adapters import (
    DEFAULT_MAX_PAYLOAD_BYTES,
    CsvSourceAdapter,
    JsonSourceAdapter,
)
from kodfc.collectors.models import RawRecord
from kodfc.collectors.normalize import CatalogFieldMapping, MappingNormalizer

AIHUB_SOURCE_ID = "aihub"
AIHUB_SOURCE_NAME = "AIHub"
AIHUB_DATASET_HOSTS = ("aihub.or.kr", "www.aihub.or.kr")

type AIHubSnapshotFormat = Literal["json", "csv"]


@dataclass(frozen=True, slots=True)
class AIHubOfflineAdapter:
    """사용자가 확보한 AIHub JSON·CSV snapshot만 읽는다.

    JSON 입력은 최상위 ``datasets`` 배열을, CSV 입력은 첫 행의 헤더를 사용한다.
    네트워크 요청, 로그인, API 키 처리나 데이터셋 다운로드 기능은 포함하지 않는다.
    """

    payload: str
    input_format: AIHubSnapshotFormat
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES
    source_id: str = field(init=False, default=AIHUB_SOURCE_ID)

    def __post_init__(self) -> None:
        if self.input_format not in {"json", "csv"}:
            raise ValueError("AIHub snapshot format은 json 또는 csv여야 합니다.")
        if self.max_payload_bytes < 1:
            raise ValueError("max_payload_bytes는 1 이상이어야 합니다.")

    def records(self) -> tuple[RawRecord, ...]:
        """고정된 AIHub snapshot 컨테이너에서 원시 레코드를 반환한다."""

        if self.input_format == "json":
            return JsonSourceAdapter(
                source_id=self.source_id,
                payload=self.payload,
                records_path="datasets",
                max_payload_bytes=self.max_payload_bytes,
            ).records()
        return CsvSourceAdapter(
            source_id=self.source_id,
            payload=self.payload,
            max_payload_bytes=self.max_payload_bytes,
        ).records()


def create_aihub_normalizer() -> MappingNormalizer:
    """AIHub offline snapshot v0.1 고정 필드를 KODFC 필드에 연결한다."""

    return MappingNormalizer(
        source_id=AIHUB_SOURCE_ID,
        source_name=AIHUB_SOURCE_NAME,
        fields=CatalogFieldMapping(
            dataset_url="dataSetUrl",
            source_dataset_id="dataSetSn",
            name_ko="dataSetNm",
            description_ko="dataSetDc",
            provider="provider",
            domains="domains",
            modalities="modalities",
            tasks="tasks",
            languages="languages",
            access_type="accessType",
            sample_available="sampleAvailable",
            public_sample_url="sampleUrl",
            instructions_url="instructionsUrl",
            access_notes="accessNotes",
            license_name="licenseName",
            license_url="licenseUrl",
            redistribution="redistribution",
            commercial_use="commercialUse",
            attribution_required="attributionRequired",
            license_notes="licenseNotes",
            published_year="publishedYear",
            updated_at="updatedAt",
            sample_count="sampleCount",
            size_bytes="sizeBytes",
            file_formats="fileFormats",
        ),
        required_source_dataset_id=True,
        allowed_dataset_hosts=AIHUB_DATASET_HOSTS,
        dataset_url_id_query_key="dataSetSn",
    )
