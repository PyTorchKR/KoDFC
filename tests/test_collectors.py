from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from kodfc.collectors import (
    CatalogDefaults,
    CatalogFieldMapping,
    CollectionErrorCode,
    CsvSourceAdapter,
    JsonSourceAdapter,
    MappingNormalizer,
    NormalizationError,
    SourceAdapter,
    collect_catalog_entries,
    duplicate_dataset_ids,
    stable_dataset_id,
)
from kodfc.urls import canonical_public_url, validate_public_url


@pytest.fixture
def json_payload() -> str:
    return json.dumps(
        {
            "response": {
                "datasets": [
                    {
                        "id": 101,
                        "title": {"ko": "한국어 질의응답"},
                        "summary": "공개 문서 기반 질의응답 메타데이터",
                        "url": "https://data.example.kr/datasets/101",
                        "provider": "예시 공공기관",
                        "domain": ["korean_language", "education"],
                        "modality": ["text"],
                        "task": ["question_answering", "retrieval"],
                        "language": ["ko"],
                        "access": {
                            "type": "open",
                            "sample": True,
                            "sample_url": "https://data.example.kr/datasets/101/sample",
                        },
                        "license": {
                            "name": "CC-BY-4.0",
                            "redistribution": "allowed",
                            "commercial": "allowed",
                            "attribution": True,
                        },
                        "metadata": {
                            "year": 2025,
                            "count": 1200,
                            "formats": ["jsonl", "json"],
                        },
                    }
                ]
            }
        },
        ensure_ascii=False,
    )


@pytest.fixture
def normalizer() -> MappingNormalizer:
    return MappingNormalizer(
        source_id="community",
        source_name="커뮤니티 예시",
        fields=CatalogFieldMapping(
            dataset_url="url",
            source_dataset_id="id",
            name_ko="title.ko",
            description_ko="summary",
            provider="provider",
            domains="domain",
            modalities="modality",
            tasks="task",
            languages="language",
            access_type="access.type",
            sample_available="access.sample",
            public_sample_url="access.sample_url",
            license_name="license.name",
            redistribution="license.redistribution",
            commercial_use="license.commercial",
            attribution_required="license.attribution",
            published_year="metadata.year",
            sample_count="metadata.count",
            file_formats="metadata.formats",
        ),
    )


def test_mapping_normalizer_preserves_legacy_positional_field_order() -> None:
    fields = CatalogFieldMapping(
        dataset_url="url",
        source_dataset_id="id",
        name_ko="name",
    )
    normalizer = MappingNormalizer(
        "community",
        "커뮤니티 예시",
        fields,
        CatalogDefaults(),
        "|",
        True,
        ("data.example.kr",),
        "datasetId",
    )

    assert normalizer.dataset_url_id_query_key == "datasetId"
    assert normalizer.allowed_dataset_paths == ()


def test_json_adapter_normalizes_schema_ready_entry(
    json_payload: str,
    normalizer: MappingNormalizer,
) -> None:
    adapter = JsonSourceAdapter(
        source_id="community",
        payload=json_payload,
        records_path="response.datasets",
    )

    result = collect_catalog_entries(
        adapter,
        normalizer,
        collected_at=date(2026, 8, 1),
    )

    assert isinstance(adapter, SourceAdapter)
    assert result.is_success
    assert result.accepted_count == 1
    assert result.rejected_count == 0
    entry = result.entries[0]
    assert entry["dataset_id"] == "community-101"
    assert entry["source"]["source_dataset_id"] == "101"
    assert entry["name"] == {"ko": "한국어 질의응답"}
    assert entry["access"]["sample_available"] is True
    assert entry["metadata"] == {
        "published_year": 2025,
        "sample_count": 1200,
        "file_formats": ["jsonl", "json"],
    }
    assert entry["status"] == "draft"
    assert entry["provenance"]["collected_at"] == "2026-08-01"
    assert "last_verified_at" not in entry["provenance"]


def test_csv_adapter_uses_same_mapping_pipeline() -> None:
    payload = (
        "dataset_no,title,url,domains,modalities,tasks,languages,sample,count,formats\n"
        "A-7,한국 문화 이미지,https://data.example.kr/a-7,"
        "culture|education,image,classification|captioning,ko,yes,42,jpg|json\n"
    )
    adapter = CsvSourceAdapter(source_id="community", payload=payload)
    normalizer = MappingNormalizer(
        source_id="community",
        source_name="커뮤니티 예시",
        fields=CatalogFieldMapping(
            dataset_url="url",
            source_dataset_id="dataset_no",
            name_ko="title",
            domains="domains",
            modalities="modalities",
            tasks="tasks",
            languages="languages",
            sample_available="sample",
            sample_count="count",
            file_formats="formats",
        ),
    )

    result = collect_catalog_entries(
        adapter,
        normalizer,
        collected_at=date(2026, 8, 2),
    )

    assert result.is_success
    entry = result.entries[0]
    assert entry["domains"] == ["culture", "education"]
    assert entry["tasks"] == ["classification", "captioning"]
    assert entry["access"] == {"type": "unknown", "sample_available": True}
    assert entry["license"]["redistribution"] == "unknown"
    assert entry["metadata"]["sample_count"] == 42


def test_stable_dataset_id_uses_provider_id_and_is_bounded() -> None:
    first = stable_dataset_id(
        "aihub",
        source_dataset_id="한글 식별자 / 2026",
        dataset_url="https://example.com/old-url",
    )
    moved = stable_dataset_id(
        "aihub",
        source_dataset_id="한글 식별자 / 2026",
        dataset_url="https://example.com/new-url",
    )
    other_source = stable_dataset_id(
        "community",
        source_dataset_id="한글 식별자 / 2026",
    )

    assert first == moved
    assert first != other_source
    assert len(first) <= 128


def test_safe_provider_id_matches_curated_catalog_convention() -> None:
    assert (
        stable_dataset_id(
            "aihub",
            source_dataset_id="71565",
            dataset_url="https://www.aihub.or.kr/example",
        )
        == "aihub-71565"
    )


def test_url_fallback_ignores_fragment_for_stable_id() -> None:
    first = stable_dataset_id("community", dataset_url="HTTPS://Example.COM/data#one")
    second = stable_dataset_id("community", dataset_url="https://example.com/data#two")

    assert first == second


def test_url_fallback_normalizes_default_port_and_query_order() -> None:
    first = stable_dataset_id(
        "community",
        dataset_url="HTTPS://Example.COM:443/data?b=2&a=1#section",
    )
    second = stable_dataset_id(
        "community",
        dataset_url="https://example.com/data?a=1&b=2",
    )
    non_default_port = stable_dataset_id(
        "community",
        dataset_url="https://example.com:8443/data?a=1&b=2",
    )

    assert first == second
    assert first != non_default_port


def test_url_fallback_keeps_query_values_out_of_slug_but_in_digest() -> None:
    marker = "VISIBLE-QUERY-MARKER"
    first = stable_dataset_id(
        "community",
        dataset_url=f"https://example.com/data?version={marker}",
    )
    second = stable_dataset_id(
        "community",
        dataset_url="https://example.com/data?version=OTHER",
    )

    assert marker.casefold() not in first
    assert "version" not in first
    assert first != second


@pytest.mark.parametrize(
    "query_key",
    [
        "token",
        "ACCESS_TOKEN",
        "accessToken",
        "api_key",
        "api-key",
        "apiKey",
        "key",
        "sig",
        "Signature",
        "X-Amz-Credential",
        "secret",
        "clientSecret",
        "password",
        "serviceKey",
    ],
)
def test_sensitive_query_keys_are_rejected_without_secret(query_key: str) -> None:
    secret = "SECRET-VALUE-MUST-NOT-APPEAR"

    with pytest.raises(NormalizationError) as captured:
        stable_dataset_id(
            "community",
            source_dataset_id="safe-id",
            dataset_url=f"https://example.com/data?{query_key}={secret}",
        )

    assert secret not in str(captured.value)
    assert query_key not in str(captured.value)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=32",
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=32&idx=48546",
        "https://www.ktdb.go.kr:443/www/selectTrnsportTreeView.do?idx=48546&key=32",
    ],
)
def test_ktdb_public_menu_selector_is_preserved(url: str) -> None:
    assert validate_public_url(url, field="dataset_url") == url
    canonical = canonical_public_url(url, field="dataset_url")
    assert stable_dataset_id("ktdb", dataset_url=url) == stable_dataset_id(
        "ktdb", dataset_url=canonical
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/www/selectTrnsportTreeView.do?key=32",
        "https://www.ktdb.go.kr.example.com/www/selectTrnsportTreeView.do?key=32",
        "http://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=32",
        "https://www.ktdb.go.kr:8443/www/selectTrnsportTreeView.do?key=32",
        "https://www.ktdb.go.kr/api?key=32",
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=33",
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?apiKey=32",
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=32&token=SECRET",
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=32&key=SECRET",
        "https://www.ktdb.go.kr/www/selectTrnsportTreeView.do?key=32&%6Bey=SECRET",
    ],
)
def test_ktdb_menu_exception_does_not_allow_credentials_or_other_routes(url: str) -> None:
    with pytest.raises(NormalizationError) as captured:
        stable_dataset_id("ktdb", source_dataset_id="48546", dataset_url=url)
    assert url not in str(captured.value)
    assert "SECRET" not in str(captured.value)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.anyang.go.kr/main/selectBbsNttList.do?bbsNo=1824&key=4347",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?key=4347&bbsNo=1824&nttNo=373582",
        "https://www.anyang.go.kr:443/main/selectBbsNttView.do?bbsNo=1824&nttNo=373582&key=4347",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1407&bbsNo=182",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?key=1407&bbsNo=182&nttNo=418236",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1406&bbsNo=181",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1408&bbsNo=183",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1409&bbsNo=184",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1410&bbsNo=185",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1411&bbsNo=186",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1412&bbsNo=187",
        "https://www.chungbuk.go.kr/stat/selectBbsNttList.do?key=1413&bbsNo=188",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?key=1406&bbsNo=181&nttNo=442216",
        "https://www.chungbuk.go.kr:443/stat/selectBbsNttView.do?bbsNo=188&key=1413&nttNo=1",
    ],
)
def test_public_board_menu_selector_is_preserved(url: str) -> None:
    assert validate_public_url(url, field="dataset_url") == url
    canonical = canonical_public_url(url, field="dataset_url")
    assert stable_dataset_id("public-board", dataset_url=url) == stable_dataset_id(
        "public-board", dataset_url=canonical
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/main/selectBbsNttView.do?bbsNo=1824&key=4347",
        "https://www.anyang.go.kr.example.com/main/selectBbsNttView.do?bbsNo=1824&key=4347",
        "http://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1824&key=4347",
        "https://www.anyang.go.kr:8443/main/selectBbsNttView.do?bbsNo=1824&key=4347",
        "https://www.anyang.go.kr/api?bbsNo=1824&key=4347",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1824&key=4348",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?key=4347",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1825&key=4347",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1824&bbsNo=1825&key=4347",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1824&apiKey=4347",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1824&key=4347&token=SECRET",
        "https://www.anyang.go.kr/main/selectBbsNttView.do?bbsNo=1824&key=4347&%6Bey=SECRET",
        "https://example.com/stat/selectBbsNttView.do?bbsNo=182&key=1407",
        "https://www.chungbuk.go.kr.example.com/stat/selectBbsNttView.do?bbsNo=182&key=1407",
        "http://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&key=1407",
        "https://www.chungbuk.go.kr:8443/stat/selectBbsNttView.do?bbsNo=182&key=1407",
        "https://www.chungbuk.go.kr/api?bbsNo=182&key=1407",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&key=1408",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?key=1407",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=183&key=1407",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&bbsNo=183&key=1407",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&apiKey=1407",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&key=1407&token=SECRET",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&key=1407&key=SECRET",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=182&key=1407&%6Bey=SECRET",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=181&key=1413",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=188&key=1406",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=189&key=1414",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=181&bbsNo=181&key=1406",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=181&key=1406&token=SECRET",
        "https://www.chungbuk.go.kr/stat/selectBbsNttView.do?bbsNo=188&key=1413&key=SECRET",
    ],
)
def test_public_board_exception_does_not_allow_credentials_or_other_routes(url: str) -> None:
    with pytest.raises(NormalizationError) as captured:
        stable_dataset_id("public-board", source_dataset_id="entry-1", dataset_url=url)
    assert url not in str(captured.value)
    assert "SECRET" not in str(captured.value)


@pytest.mark.parametrize(
    "dataset_url",
    [
        "ftp://example.com/data",
        "file:///private/data.json",
        "https://user@example.com/data",
        "https://user:password@example.com/data",
        "https:///missing-host",
        "https://example.com:not-a-port/data",
        "/relative/data",
    ],
)
def test_non_public_dataset_urls_are_rejected_without_value(dataset_url: str) -> None:
    with pytest.raises(NormalizationError) as captured:
        stable_dataset_id(
            "community",
            source_dataset_id="safe-id",
            dataset_url=dataset_url,
        )

    assert dataset_url not in str(captured.value)


@pytest.mark.parametrize(
    "record_field",
    ["dataset_url", "public_sample_url", "instructions_url", "license_url"],
)
def test_normalizer_validates_every_catalog_url_without_exposing_secret(
    record_field: str,
) -> None:
    secret = "CATALOG-URL-SECRET"
    record = {
        "name": "URL 검사",
        "dataset_url": "https://example.com/dataset",
        "public_sample_url": "https://example.com/sample",
        "instructions_url": "https://example.com/instructions",
        "license_url": "https://example.com/license",
    }
    record[record_field] = f"https://example.com/path?access_token={secret}"
    normalizer = MappingNormalizer(
        source_id="community",
        source_name="커뮤니티 예시",
        fields=CatalogFieldMapping(
            dataset_url="dataset_url",
            name_ko="name",
            public_sample_url="public_sample_url",
            instructions_url="instructions_url",
            license_url="license_url",
        ),
    )

    with pytest.raises(NormalizationError) as captured:
        normalizer.normalize(record, collected_at=date(2026, 8, 1))

    assert secret not in str(captured.value)


@pytest.mark.parametrize("sample_available", [False, None])
def test_normalizer_requires_confirmed_sample_for_public_url(
    sample_available: bool | None,
) -> None:
    record = {
        "name": "공개 샘플 교차 검증",
        "dataset_url": "https://example.com/dataset",
        "sample_available": sample_available,
        "public_sample_url": "https://example.com/sample",
    }
    normalizer = MappingNormalizer(
        source_id="community",
        source_name="커뮤니티 예시",
        fields=CatalogFieldMapping(
            dataset_url="dataset_url",
            name_ko="name",
            sample_available="sample_available",
            public_sample_url="public_sample_url",
        ),
    )

    with pytest.raises(NormalizationError, match="sample_available"):
        normalizer.normalize(record, collected_at=date(2026, 8, 1))


def test_duplicate_records_and_existing_ids_are_rejected(
    json_payload: str,
    normalizer: MappingNormalizer,
) -> None:
    record = json.loads(json_payload)["response"]["datasets"][0]
    payload = json.dumps([record, record], ensure_ascii=False)
    adapter = JsonSourceAdapter(source_id="community", payload=payload)

    first_result = collect_catalog_entries(
        adapter,
        normalizer,
        collected_at=date(2026, 8, 1),
    )
    dataset_id = first_result.entries[0]["dataset_id"]
    existing_result = collect_catalog_entries(
        JsonSourceAdapter(source_id="community", payload=json.dumps([record])),
        normalizer,
        collected_at=date(2026, 8, 1),
        existing_dataset_ids=[dataset_id],
    )

    assert first_result.accepted_count == 1
    assert first_result.rejected_count == 1
    assert first_result.errors[0].code is CollectionErrorCode.DUPLICATE_DATASET_ID
    assert existing_result.accepted_count == 0
    assert existing_result.errors[0].dataset_id == dataset_id
    assert duplicate_dataset_ids([first_result.entries[0], first_result.entries[0]]) == (
        dataset_id,
    )


@pytest.mark.parametrize(
    ("payload", "records_path"),
    [
        ('[{"id": 1, "id": 2}]', None),
        ('{"items": {"id": 1}}', "items"),
        ("not-json", None),
    ],
)
def test_json_adapter_errors_are_isolated(
    payload: str,
    records_path: str | None,
    normalizer: MappingNormalizer,
) -> None:
    result = collect_catalog_entries(
        JsonSourceAdapter(
            source_id="community",
            payload=payload,
            records_path=records_path,
        ),
        normalizer,
        collected_at=date(2026, 8, 1),
    )

    assert not result.is_success
    assert result.processed_count == 0
    assert result.errors[0].code is CollectionErrorCode.ADAPTER_ERROR


def test_csv_duplicate_header_is_rejected(normalizer: MappingNormalizer) -> None:
    result = collect_catalog_entries(
        CsvSourceAdapter(
            source_id="community",
            payload="id,title,title,url\n1,첫째,둘째,https://example.com/1\n",
        ),
        normalizer,
        collected_at=date(2026, 8, 1),
    )

    assert result.errors[0].code is CollectionErrorCode.ADAPTER_ERROR
    assert "중복" in result.errors[0].message


def test_bad_record_does_not_stop_following_record(normalizer: MappingNormalizer) -> None:
    good: dict[str, Any] = {
        "id": "good",
        "title": {"ko": "정상 데이터셋"},
        "summary": "설명",
        "url": "https://example.com/good",
        "domain": ["general"],
        "modality": ["text"],
        "task": ["classification"],
        "language": ["ko"],
    }
    bad = {**good, "id": "bad", "title": {}, "url": "https://example.com/bad"}
    adapter = JsonSourceAdapter(
        source_id="community",
        payload=json.dumps([bad, good], ensure_ascii=False),
    )

    result = collect_catalog_entries(
        adapter,
        normalizer,
        collected_at=date(2026, 8, 1),
    )

    assert result.processed_count == 2
    assert result.accepted_count == 1
    assert result.errors[0].code is CollectionErrorCode.NORMALIZATION_ERROR


def test_schema_invalid_taxonomy_value_is_reported_without_raw_record() -> None:
    secret = "SECRET_SHOULD_NOT_APPEAR"
    adapter = JsonSourceAdapter(
        source_id="community",
        payload=json.dumps(
            [
                {
                    "title": "예시",
                    "url": "https://example.com/schema",
                    "secret": secret,
                }
            ],
            ensure_ascii=False,
        ),
    )
    normalizer = MappingNormalizer(
        source_id="community",
        source_name="커뮤니티 예시",
        fields=CatalogFieldMapping(dataset_url="url", name_ko="title"),
        defaults=CatalogDefaults(modalities=("unsupported-modality",)),
    )

    result = collect_catalog_entries(
        adapter,
        normalizer,
        collected_at=date(2026, 8, 1),
    )

    assert result.errors[0].code is CollectionErrorCode.SCHEMA_ERROR
    assert secret not in result.errors[0].message
    assert "modalities" in result.errors[0].message


def test_source_mismatch_stops_before_reading(
    json_payload: str,
    normalizer: MappingNormalizer,
) -> None:
    result = collect_catalog_entries(
        JsonSourceAdapter(source_id="aihub", payload=json_payload),
        normalizer,
        collected_at=date(2026, 8, 1),
    )

    assert result.processed_count == 0
    assert result.errors[0].code is CollectionErrorCode.SOURCE_MISMATCH
