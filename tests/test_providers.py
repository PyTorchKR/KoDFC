"""제공처 커넥터 테스트. 응답은 공식 문서의 형식을 따라 만든 합성 자료다."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from provider_fakes import FakeOpener, FakeResponse, json_response

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, HttpRequest
from kodfc.providers import PROVIDER_IDS, create_providers, split_ref
from kodfc.providers.aihub import AihubProvider, parse_dataset_list, parse_file_tree
from kodfc.providers.base import safe_relative_path, safe_segment, text_or_none
from kodfc.providers.data_go_kr import DataGoKrProvider
from kodfc.providers.huggingface import HuggingFaceProvider
from kodfc.providers.kosis import KosisProvider
from kodfc.secrets import SecretStore

SHA = "a" * 40


def _store(tmp_path: Path, **env: str) -> SecretStore:
    return SecretStore(env=env, config_dir=tmp_path / "config")


def _query(request: HttpRequest) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlsplit(request.url).query).items()}


def test_registry_and_ref_parsing(tmp_path: Path) -> None:
    providers = create_providers(_store(tmp_path))
    assert tuple(providers) == PROVIDER_IDS == ("data-go-kr", "aihub", "kosis", "huggingface")
    assert split_ref("kosis:101:DT_1B040A3") == ("kosis", "101:DT_1B040A3")
    for bad in ("kosis", "unknown:1", "aihub:"):
        with pytest.raises(KODFCError, match="INVALID_DATASET_REF"):
            split_ref(bad)


def test_safe_names_cannot_escape() -> None:
    assert safe_segment("../../etc/passwd") == "etc_passwd"
    assert safe_relative_path("../a/./b\\..\\c.csv") == "a/b/c.csv"
    with pytest.raises(KODFCError):
        safe_relative_path("../..")


# --- KOSIS -----------------------------------------------------------------


def _kosis_handler(request: HttpRequest) -> FakeResponse:
    query = _query(request)
    assert query["apiKey"] == "KOSIS-KEY" and query["format"] == "json"
    path = urlsplit(request.url).path
    if path.endswith("statisticsSearch.do"):
        return json_response(
            [
                {
                    "ORG_ID": "101",
                    "ORG_NM": "통계청",
                    "TBL_ID": "DT_SYN_001",
                    "TBL_NM": "합성 지역별 인구",
                    "STAT_NM": "합성조사",
                    "STRT_PRD_DE": "2020",
                    "END_PRD_DE": "2025",
                }
            ]
        )
    if path.endswith("statisticsData.do"):
        if query["type"] == "TBL":
            return json_response([{"TBL_NM": "합성 지역별 인구"}])
        if query["type"] == "PRD":
            return json_response([{"PRD_SE": "Y", "PRD_DE": "2025"}])
        return json_response(
            [{"OBJ_ID": "ITEM", "ITM_ID": "T1"}, {"OBJ_ID": "A", "ITM_ID": "00"}, {"OBJ_ID": "B"}]
        )
    assert (query["objL1"], query["objL2"], query["prdSe"]) == ("ALL", "ALL", "Y")
    assert "objL3" not in query and query["newEstPrdCnt"] == "3"
    return json_response(
        [
            {"PRD_DE": "2024", "C1_NM": "서울", "ITM_NM": "인구", "DT": "10", "UNIT_NM": "명"},
            {"PRD_DE": "2025", "C1_NM": "서울", "ITM_NM": "인구", "DT": "11", "UNIT_NM": "명"},
        ]
    )


def test_kosis_search_get_and_download_csv(tmp_path: Path) -> None:
    opener = FakeOpener(_kosis_handler)
    provider = KosisProvider(
        _store(tmp_path, KOSIS_API_KEY="KOSIS-KEY"), HttpClient(["kosis.kr"], opener=opener)
    )
    result = provider.search("인구", limit=10, offset=0)
    assert [item.dataset_id for item in result.items] == ["101:DT_SYN_001"]
    assert result.items[0].to_dict(summary=True)["ref"] == "kosis:101:DT_SYN_001"
    assert provider.get("101:DT_SYN_001").title == "합성 지역별 인구"

    saved = provider.download(
        "101:DT_SYN_001", ["data"], tmp_path, max_bytes=10_000, options={"periods": "3"}
    )
    text = (tmp_path / saved[0].path).read_text(encoding="utf-8")
    assert text.splitlines()[0] == "PRD_DE,C1_NM,ITM_NM,UNIT_NM,DT"
    assert text.splitlines()[2] == "2025,서울,인구,명,11"


def test_kosis_rejects_unsafe_period_type_and_does_not_declare_a_license(tmp_path: Path) -> None:
    provider = KosisProvider(
        _store(tmp_path, KOSIS_API_KEY="KOSIS-KEY"),
        HttpClient(["kosis.kr"], opener=FakeOpener(_kosis_handler)),
    )
    with pytest.raises(KODFCError, match="INVALID_OPTION"):
        provider.download(
            "101:DT_SYN_001", [], tmp_path, max_bytes=10_000, options={"prd_se": "x/../../y"}
        )
    assert list(tmp_path.glob("*.csv")) == []
    detail = provider.get("101:DT_SYN_001")
    assert detail.license_text is None and detail.license_url is not None
    assert detail.to_dict()["license_basis"] == "unknown"


def test_aihub_file_tree_ignores_malformed_sizes() -> None:
    assert parse_file_tree("a.zip | 1.2.3 MB | 10\nb.zip | . GB | 11\nc.zip | 3 KB | 12") == [
        parse_file_tree("c.zip | 3 KB | 12")[0]
    ]


def test_kosis_errors_are_mapped_without_leaking_key(tmp_path: Path) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        return json_response({"err": "31", "errMsg": "조회결과 초과"})

    provider = KosisProvider(
        _store(tmp_path, KOSIS_API_KEY="KOSIS-KEY"),
        HttpClient(["kosis.kr"], opener=FakeOpener(handler)),
    )
    with pytest.raises(KODFCError) as raised:
        provider.search("인구", limit=10, offset=0)
    assert raised.value.code == "DOWNLOAD_TOO_LARGE" and "KOSIS-KEY" not in str(raised.value)
    with pytest.raises(KODFCError, match="INVALID_DATASET_ID"):
        provider.get("../x")
    with pytest.raises(KODFCError, match="PROVIDER_AUTH_REQUIRED"):
        KosisProvider(_store(tmp_path)).search("인구", limit=10, offset=0)


# --- 공공데이터포털 ----------------------------------------------------------


PORTAL_PATH = "/15000001/v1/uddi:11111111-2222-3333-4444-555555555555"


def _portal_handler(request: HttpRequest) -> FakeResponse:
    parts = urlsplit(request.url)
    query = _query(request)
    if parts.hostname == "api.odcloud.kr" and parts.path == "/api/15077093/v1/dataset":
        assert request.headers["Authorization"] == "Infuser PORTAL-KEY"
        assert query["cond[title::LIKE]"] == "교통"
        return json_response(
            {
                "page": 1,
                "perPage": 2,
                "matchCount": 5,
                "data": [
                    {
                        "id": "uddi:internal-id",
                        "title": "합성 교통량",
                        "desc": "합성 설명",
                        "org_nm": "합성기관",
                        "ext": "CSV",
                        "keywords": "교통,합성",
                        "list_type": "FILE",
                        "updated_at": "2026-01-02",
                        "page_url": "https://www.data.go.kr/data/15000001/fileData.do",
                        "providing_scope": "합성 범위",
                    },
                    {"title": "ID 없는 행"},
                ],
            }
        )
    if parts.hostname == "api.odcloud.kr" and parts.path == "/api" + PORTAL_PATH:
        assert request.headers["Authorization"] == "Infuser PORTAL-KEY"
        rows = [{"지점": f"P{index}", "교통량": index} for index in range(1500)]
        page = int(query["page"])
        chunk = rows[(page - 1) * 1000 : page * 1000]
        return json_response({"page": page, "totalCount": 1500, "data": chunk})
    if parts.hostname == "infuser.odcloud.kr":
        if query["namespace"] != "15000001/v1":
            return FakeResponse(404)
        return json_response(
            {
                "swagger": "2.0",
                "paths": {
                    PORTAL_PATH: {"get": {"summary": "합성 교통량_20260102"}},
                    "/99999999/v1/other": {"get": {"summary": "다른 데이터"}},
                },
            }
        )
    if parts.path == "/catalog/15000001/fileData.json":
        return json_response(
            {
                "name": "합성 교통량",
                "description": "합성 설명",
                "url": "https://www.data.go.kr/data/15000001/fileData.do",
                "license": "이용허락범위 제한 없음",
                "keywords": "교통,합성",
                "creator": {"name": "합성기관"},
                "dateModified": "2026-01-02",
                "encodingFormat": "CSV",
                "additionalType": "교통물류 - 도로",
            }
        )
    return FakeResponse(404)


def _portal(tmp_path: Path, **env: str) -> DataGoKrProvider:
    return DataGoKrProvider(
        _store(tmp_path, **env),
        HttpClient(["odcloud.kr", "data.go.kr"], opener=FakeOpener(_portal_handler)),
    )


def test_data_go_kr_search_detail_files_download(tmp_path: Path) -> None:
    provider = _portal(tmp_path, DATA_GO_KR_KEY="PORTAL-KEY")
    result = provider.search("교통", limit=2, offset=0)
    assert (len(result.items), result.total, result.has_more) == (1, 5, True)
    first = result.items[0]
    assert (first.dataset_id, first.formats, first.license_text) == ("15000001", ("csv",), None)
    assert first.provider_metadata["kind"] == "fileData"

    detail = provider.get("15000001")
    assert detail.license_text == "이용허락범위 제한 없음" and detail.access_type == "unknown"
    assert detail.keywords == ("교통", "합성") and detail.formats == ("csv",)
    files = provider.list_files("15000001")
    assert [(f.file_id, f.name) for f in files] == [(PORTAL_PATH, "합성 교통량_20260102")]
    assert "/99999999/v1/other" not in {f.file_id for f in files}

    saved = provider.download("15000001", [], tmp_path, max_bytes=1_000_000, options={})
    lines = (tmp_path / saved[0].path).read_text(encoding="utf-8").splitlines()
    assert lines[0] == "지점,교통량" and len(lines) == 1501 and lines[-1] == "P1499,1499"
    assert saved[0].note is None
    assert saved[0].path.endswith("-uddi_11111111-2222-3333-4444-555555555555.csv")

    capped = tmp_path / "capped"
    capped.mkdir()
    limited = provider.download(
        "15000001", [PORTAL_PATH], capped, max_bytes=1_000_000, options={"max_rows": "10"}
    )
    assert len((capped / limited[0].path).read_text(encoding="utf-8").splitlines()) == 11
    assert limited[0].note is not None and "1,500행 중 10행" in limited[0].note
    with pytest.raises(KODFCError, match="INVALID_FILE_ID"):
        provider.download("15000001", ["/99999999/v1/other"], tmp_path, max_bytes=1000, options={})
    with pytest.raises(KODFCError, match="PROVIDER_NOT_FOUND"):
        provider.get("15999999")


@pytest.mark.parametrize(
    ("license_value", "expected"),
    [
        # 실제 상세 JSON은 schema.org CreativeWork 객체로 준다(값은 합성).
        (
            {"@type": "CreativeWork", "name": "합성 이용허락", "url": "https://www.data.go.kr/p"},
            ("합성 이용허락", "https://www.data.go.kr/p"),
        ),
        (
            {"@type": "CreativeWork", "url": "https://www.data.go.kr/p"},
            (None, "https://www.data.go.kr/p"),
        ),
        ({"name": "합성 이용허락", "url": "javascript:alert(1)"}, ("합성 이용허락", None)),
        ("합성 이용허락", ("합성 이용허락", None)),
        ("https://www.data.go.kr/p", (None, "https://www.data.go.kr/p")),
        (["합성 이용허락", {"nested": "x"}], ("합성 이용허락", None)),
        (None, (None, None)),
    ],
)
def test_data_go_kr_license_shapes_never_leak_python_repr(
    tmp_path: Path, license_value: object, expected: tuple[str | None, str | None]
) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        if urlsplit(request.url).path == "/catalog/15000009/fileData.json":
            return json_response({"name": "합성 자료", "license": license_value})
        return FakeResponse(404)

    provider = DataGoKrProvider(
        _store(tmp_path), HttpClient(["data.go.kr"], opener=FakeOpener(handler))
    )
    detail = provider.get("15000009")
    assert (detail.license_text, detail.license_url) == expected


def test_text_or_none_keeps_objects_out_of_text() -> None:
    assert text_or_none({"name": "x"}) is None
    assert text_or_none([" a ", 1, None, {"b": 2}, ["c"]]) == "a, 1"
    assert text_or_none([]) is None and text_or_none("  ") is None
    assert text_or_none(3) == "3"


def test_data_go_kr_without_auto_api_or_approval(tmp_path: Path) -> None:
    provider = _portal(tmp_path, DATA_GO_KR_KEY="PORTAL-KEY")
    assert provider.list_files("15000002") == []
    with pytest.raises(KODFCError, match="NO_DOWNLOADABLE_FILES"):
        provider.download("15000002", [], tmp_path, max_bytes=1000, options={})

    def denied(request: HttpRequest) -> FakeResponse:
        if urlsplit(request.url).hostname == "infuser.odcloud.kr":
            return json_response({"paths": {PORTAL_PATH: {"get": {"summary": "x"}}}})
        return FakeResponse(401, b"{}")

    refused = DataGoKrProvider(
        _store(tmp_path, DATA_GO_KR_KEY="PORTAL-KEY"),
        HttpClient(["odcloud.kr"], opener=FakeOpener(denied)),
    )
    with pytest.raises(KODFCError) as raised:
        refused.download("15000001", [], tmp_path, max_bytes=1000, options={})
    assert raised.value.code == "PROVIDER_ACCESS_NOT_APPROVED"
    assert "PORTAL-KEY" not in str(raised.value)
    assert list(tmp_path.glob("*.csv")) == []


# --- AI Hub -----------------------------------------------------------------

AIHUB_LIST = """안내: 합성 목록입니다.
=========== 조회 결과 ===========
569, 합성 행정 문서 데이터
71565, 합성 표 질의응답 데이터
"""
AIHUB_TREE = """The contents are encoded in UTF-8.
=================공지사항===================
    └─합성 데이터
        ├─Training
        │  ├─원천데이터
        │  │  └─TL1.zip | 2 MB | 51937
        │  └─라벨링데이터
        │      └─TL1.zip | 1 MB | 51939
        └─Validation
           └─VL1.zip | 512 KB | 51938
"""


def _tar_bytes(members: dict[str, bytes], *, link: bool = False) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as bundle:
        for name, payload in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            bundle.addfile(info, io.BytesIO(payload))
        if link:
            info = tarfile.TarInfo("evil-link")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            bundle.addfile(info)
    return buffer.getvalue()


def test_aihub_parsers() -> None:
    assert parse_dataset_list(AIHUB_LIST) == {
        "569": "합성 행정 문서 데이터",
        "71565": "합성 표 질의응답 데이터",
    }
    files = parse_file_tree(AIHUB_TREE)
    # 폴더만 다르고 이름이 같은 파일(원천·라벨)이 상위 폴더 경로로 구분된다.
    assert [(f.file_id, f.name, f.size_bytes) for f in files] == [
        ("51937", "합성 데이터/Training/원천데이터/TL1.zip", 2 * 1024**2),
        ("51939", "합성 데이터/Training/라벨링데이터/TL1.zip", 1024**2),
        ("51938", "합성 데이터/Validation/VL1.zip", 512 * 1024),
    ]
    # ASCII 트리와 폴더 없는 목록도 읽는다.
    ascii_tree = (
        "+-- 합성\n"
        "|   +-- a\n"
        "|   |   `-- x.csv | 3 KB | 1\n"
        "|   `-- b\n"
        "|       `-- x.csv | 3 KB | 2\n"
    )
    assert [f.name for f in parse_file_tree(ascii_tree)] == ["합성/a/x.csv", "합성/b/x.csv"]
    assert [f.name for f in parse_file_tree("x.csv | 3 KB | 1")] == ["x.csv"]


def test_aihub_search_download_extracts_and_merges_parts(tmp_path: Path) -> None:
    archive = _tar_bytes(
        {
            "합성/TL1.zip.part0": b"AAA",
            "합성/TL1.zip.part1": b"BBB",
            "../outside.txt": b"x",
        },
        link=True,
    )

    def handler(request: HttpRequest) -> FakeResponse:
        path = urlsplit(request.url).path
        if path.startswith("/mcp/"):
            return FakeResponse(500)
        if path == "/info/dataset.do":
            return FakeResponse(200, AIHUB_LIST.encode())
        if path == "/info/569.do":
            return FakeResponse(200, AIHUB_TREE.encode())
        assert path == "/down/0.6/569.do" and _query(request)["fileSn"] == "51937"
        assert request.headers["apikey"] == "AIHUB-KEY"
        return FakeResponse(200, archive)

    opener = FakeOpener(handler)
    provider = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"), HttpClient(["aihub.or.kr"], opener=opener)
    )
    result = provider.search("행정 문서", limit=10, offset=0)
    assert [item.dataset_id for item in result.items] == ["569"]
    assert result.items[0].access_type == "approval_required"
    assert result.items[0].license_text is None
    assert len(provider.list_files("569")) == 3

    target = tmp_path / "out"
    target.mkdir()
    saved = provider.download("569", ["51937"], target, max_bytes=100_000, options={})
    assert sorted(item.path for item in saved) == ["outside.txt", "합성/TL1.zip"]
    assert (target / "합성" / "TL1.zip").read_bytes() == b"AAABBB"
    assert not (tmp_path / "outside.txt").exists()
    assert sorted(p.name for p in target.rglob("*") if p.is_file()) == ["TL1.zip", "outside.txt"]


def test_aihub_metadata_api_is_used_when_a_key_is_set(tmp_path: Path) -> None:
    def wrap(value: object) -> dict[str, object]:
        return {"value": value, "label": "라벨", "description": "설명"}

    def handler(request: HttpRequest) -> FakeResponse:
        parts = urlsplit(request.url)
        assert parts.hostname == "aihub.or.kr"
        assert request.headers["X-API-KEY"] == "AIHUB-KEY"
        if parts.path == "/mcp/dataSetList.do":
            assert request.headers["X-MCP-Tool"] == "searchDataSets"
            assert _query(request) == {
                "searchKeyword": "감성",
                "firstIndex": "0",
                "recordCountPerPage": "5",
            }
            rows = [
                {
                    "dataSetSn": wrap("71349"),
                    "dataNm": wrap("합성 감성 음성"),
                    "dataRealmNm": wrap("음성"),
                    "aiLrnDataMainKwrds": wrap("감성,음성합성"),
                }
            ]
            return json_response(
                {"result": "SUCCESS", "data": {"list": wrap(rows)}, "totalCount": {"총 개수": 12}}
            )
        assert request.headers["X-MCP-Tool"] == "getDataSet"
        return json_response(
            {
                "result": "SUCCESS",
                "data": {
                    "주요 정보": {"dataNm": wrap("합성 감성 음성"), "dataTys": wrap("오디오")},
                    "데이터 개요": {"dataIntrcn": wrap("&lt;p&gt;합성&nbsp;<b>소개</b>&lt;/p&gt;")},
                },
            }
        )

    provider = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"),
        HttpClient(["aihub.or.kr"], opener=FakeOpener(handler)),
    )
    result = provider.search("감성", limit=5, offset=0)
    assert (result.total, result.has_more, result.note) == (12, True, None)
    assert result.items[0].dataset_id == "71349"
    assert result.items[0].keywords == ("감성", "음성합성")
    detail = provider.get("71349")
    assert detail.description == "합성 소개" and detail.license_text is None
    assert detail.provider_metadata["detail_sections"] == ["데이터 개요", "주요 정보"]
    assert detail.access_type == "approval_required"


def test_aihub_falls_back_to_name_list_and_accepts_proxy_status_with_body(
    tmp_path: Path,
) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        parts = urlsplit(request.url)
        if parts.path.startswith("/mcp/"):
            return json_response({"result": "FAIL", "message": "잘못된 접근입니다."})
        if parts.path == "/info/dataset.do":
            return FakeResponse(502, AIHUB_LIST.encode())
        return FakeResponse(503, b"<html>Bad Gateway</html>")

    provider = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"),
        HttpClient(["aihub.or.kr"], opener=FakeOpener(handler)),
    )
    result = provider.search("행정", limit=5, offset=0)
    assert [item.dataset_id for item in result.items] == ["569"] and result.note
    assert provider.get("569").title == "합성 행정 문서 데이터"
    assert "PROVIDER_UNAVAILABLE" in (result.note or "")
    with pytest.raises(KODFCError) as unavailable:
        provider.list_files("569")
    assert unavailable.value.code == "PROVIDER_UNAVAILABLE"

    def keyword(request: HttpRequest) -> FakeResponse:
        if urlsplit(request.url).path.startswith("/mcp/"):
            return json_response({"result": "FAIL", "message": "검색 키워드를 입력하세요."})
        return FakeResponse(200, AIHUB_LIST.encode())

    not_auth = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"),
        HttpClient(["aihub.or.kr"], opener=FakeOpener(keyword)),
    )
    assert [item.dataset_id for item in not_auth.search("행정", limit=5, offset=0).items] == ["569"]

    def rejected(request: HttpRequest) -> FakeResponse:
        return json_response({"result": "FAIL", "message": "API KEY가 올바르지 않습니다."})

    bad_key = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"),
        HttpClient(["aihub.or.kr"], opener=FakeOpener(rejected)),
    )
    with pytest.raises(KODFCError, match="PROVIDER_AUTH_FAILED"):
        bad_key.search("행정", limit=5, offset=0)


def test_aihub_denied_download_explains_approval(tmp_path: Path) -> None:
    provider = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"),
        HttpClient(["api.aihub.or.kr"], opener=FakeOpener(lambda r: FakeResponse(403, b"no"))),
    )
    with pytest.raises(KODFCError) as raised:
        provider.download("569", ["1"], tmp_path, max_bytes=100, options={})
    assert raised.value.code == "PROVIDER_ACCESS_NOT_APPROVED"
    assert "AIHUB-KEY" not in str(raised.value)
    assert list(tmp_path.glob("*.tar")) == []
    with pytest.raises(KODFCError, match="FILE_SELECTION_REQUIRED"):
        provider.download("569", [], tmp_path, max_bytes=100, options={})


# --- Hugging Face -----------------------------------------------------------


def _hf_handler(request: HttpRequest) -> FakeResponse:
    path = urlsplit(request.url).path
    info = {
        "id": "synthetic/korean-qa",
        "sha": SHA,
        "author": "synthetic",
        "private": False,
        "gated": False,
        "lastModified": "2026-03-01T00:00:00.000Z",
        "tags": ["license:cc-by-4.0", "language:ko", "format:parquet", "korean"],
        "cardData": {"license": "cc-by-4.0", "language": ["ko"], "task_categories": ["qa"]},
    }
    if path == "/api/datasets":
        return json_response([info, {**info, "id": "synthetic/second"}])
    if path == "/api/datasets/synthetic/korean-qa":
        return json_response(info)
    if path == f"/api/datasets/synthetic/korean-qa/tree/{SHA}":
        return json_response(
            [
                {"type": "directory", "path": "data"},
                {"type": "file", "path": "data/train.jsonl", "size": 12},
                {"type": "file", "path": "README.md", "size": 5},
            ]
        )
    if path == f"/datasets/synthetic/korean-qa/resolve/{SHA}/data/train.jsonl":
        return FakeResponse(302, headers={"location": "https://cdn-lfs.hf.co/blob"})
    if path == "/blob":
        assert "Authorization" not in request.headers
        return FakeResponse(200, b'{"q": "a"}\n')
    return FakeResponse(404)


def test_huggingface_search_detail_and_pinned_download(tmp_path: Path) -> None:
    opener = FakeOpener(_hf_handler)
    provider = HuggingFaceProvider(
        _store(tmp_path, HF_TOKEN="hf_TOKEN"),
        HttpClient(["huggingface.co", "hf.co"], opener=opener),
    )
    result = provider.search("korean qa", limit=1, offset=0)
    assert (len(result.items), result.has_more) == (1, True)
    detail = provider.get("synthetic/korean-qa")
    assert (detail.license_text, detail.languages, detail.access_type) == (
        "cc-by-4.0",
        ("ko",),
        "open",
    )
    assert detail.formats == ("parquet",) and detail.keywords == ("korean",)
    assert [f.file_id for f in provider.list_files("synthetic/korean-qa")] == [
        "data/train.jsonl",
        "README.md",
    ]
    saved = provider.download(
        "synthetic/korean-qa", ["data/train.jsonl"], tmp_path, max_bytes=100, options={}
    )
    assert saved[0].path == "data/train.jsonl"
    assert (tmp_path / "data" / "train.jsonl").read_bytes() == b'{"q": "a"}\n'
    assert all("hf_TOKEN" not in request.url for request in opener.requests)
    with pytest.raises(KODFCError, match="INVALID_FILE_ID"):
        provider.download("synthetic/korean-qa", ["nope"], tmp_path, max_bytes=100, options={})
    with pytest.raises(KODFCError, match="INVALID_DATASET_ID"):
        provider.get("../../etc")


def test_huggingface_file_list_follows_next_links(tmp_path: Path) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        parts = urlsplit(request.url)
        if parts.path == "/api/datasets/synthetic/big":
            return json_response({"id": "synthetic/big", "sha": SHA})
        if "cursor=2" in parts.query:
            return json_response([{"type": "file", "path": "b.csv", "size": 2}])
        link = (
            f'<https://huggingface.co/api/datasets/synthetic/big/tree/{SHA}?cursor=2>; rel="next"'
        )
        return FakeResponse(
            200, b'[{"type": "file", "path": "a.csv", "size": 1}]', headers={"link": link}
        )

    provider = HuggingFaceProvider(
        _store(tmp_path), HttpClient(["huggingface.co"], opener=FakeOpener(handler))
    )
    assert [f.file_id for f in provider.list_files("synthetic/big")] == ["a.csv", "b.csv"]


def test_huggingface_gated_dataset_tells_user_to_accept_terms(tmp_path: Path) -> None:
    provider = HuggingFaceProvider(
        _store(tmp_path),
        HttpClient(["huggingface.co"], opener=FakeOpener(lambda r: FakeResponse(401))),
    )
    with pytest.raises(KODFCError) as raised:
        provider.get("synthetic/gated")
    assert raised.value.code == "PROVIDER_ACCESS_NOT_APPROVED"


def test_data_go_kr_ignores_swagger_paths_with_queries_or_traversal(tmp_path: Path) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        return json_response(
            {
                "paths": {
                    "/15000001/v1/uddi:ok": {"get": {"summary": "정상"}},
                    "/15000001/v1/x?serviceKey=leak": {"get": {}},
                    "/15000001/v1/../../15077093/v1/dataset": {"get": {}},
                    "/15000001/v1/%2e%2e": {"get": {}},
                }
            }
        )

    provider = DataGoKrProvider(
        _store(tmp_path), HttpClient(["odcloud.kr"], opener=FakeOpener(handler))
    )
    assert [f.file_id for f in provider.list_files("15000001")] == ["/15000001/v1/uddi:ok"]


def test_huggingface_refuses_a_file_list_that_never_ends(tmp_path: Path) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        if urlsplit(request.url).path == "/api/datasets/synthetic/endless":
            return json_response({"id": "synthetic/endless", "sha": SHA})
        return FakeResponse(200, b"[]", headers={"link": '</api/datasets/x?c=1>; rel="next"'})

    opener = FakeOpener(handler)
    provider = HuggingFaceProvider(_store(tmp_path), HttpClient(["huggingface.co"], opener=opener))
    with pytest.raises(KODFCError, match="PROVIDER_RESPONSE_TOO_LARGE"):
        provider.list_files("synthetic/endless")
    assert len(opener.requests) == 51


@pytest.mark.parametrize(
    ("page_size", "reported_total", "expected_rows", "has_note"),
    [
        (100, 250, 250, False),  # 서버가 한 쪽을 100행으로 줄여도 끝까지 받는다
        (1000, 0, 250, False),  # 전체 건수가 0으로 와도 빈 쪽이 올 때까지 받는다
        (1000, 100, 250, False),  # 전체 건수가 실제보다 작아도 받은 행은 모두 저장한다
        (100, None, 250, False),
    ],
)
def test_data_go_kr_paging_follows_rows_not_page_numbers(
    tmp_path: Path, page_size: int, reported_total: int | None, expected_rows: int, has_note: bool
) -> None:
    path = "/15000001/v1/uddi:abc"

    def handler(request: HttpRequest) -> FakeResponse:
        parts = urlsplit(request.url)
        if parts.hostname == "infuser.odcloud.kr":
            return json_response({"paths": {path: {"get": {"summary": "s"}}}})
        page = int(_query(request)["page"])
        rows = [{"n": index} for index in range(250)][(page - 1) * page_size : page * page_size]
        document: dict[str, object] = {"data": rows}
        if reported_total is not None:
            document["totalCount"] = reported_total
        return json_response(document)

    provider = DataGoKrProvider(
        _store(tmp_path, DATA_GO_KR_KEY="K"), HttpClient(["odcloud.kr"], opener=FakeOpener(handler))
    )
    saved = provider.download("15000001", [], tmp_path, max_bytes=10**6, options={})
    lines = (tmp_path / saved[0].path).read_text("utf-8").splitlines()
    assert len(lines) - 1 == expected_rows and (saved[0].note is not None) is has_note
    assert len(saved[0].path.encode("utf-8")) <= 255

    capped = tmp_path / "capped"
    capped.mkdir()
    limited = provider.download(
        "15000001", [], capped, max_bytes=10**6, options={"max_rows": "150"}
    )
    assert len((capped / limited[0].path).read_text("utf-8").splitlines()) - 1 == 150
    assert limited[0].note is not None and "max_rows" in limited[0].note


def test_huggingface_named_files_skip_the_full_listing(tmp_path: Path) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        path = urlsplit(request.url).path
        if path == "/api/datasets/synthetic/huge":
            return json_response({"id": "synthetic/huge", "sha": SHA})
        if "/tree/" in path:
            raise AssertionError("파일을 지정했는데 전체 목록을 읽었습니다")
        if path.endswith("/data/part-0001.jsonl"):
            return FakeResponse(200, b"{}\n")
        return FakeResponse(404)

    provider = HuggingFaceProvider(
        _store(tmp_path), HttpClient(["huggingface.co"], opener=FakeOpener(handler))
    )
    saved = provider.download(
        "synthetic/huge", ["data/part-0001.jsonl"], tmp_path, max_bytes=100, options={}
    )
    assert saved[0].path == "data/part-0001.jsonl"
    for bad in (["../x"], ["a?b=1"], ["missing.csv"]):
        with pytest.raises(KODFCError, match="INVALID_FILE_ID"):
            provider.download("synthetic/huge", bad, tmp_path, max_bytes=100, options={})


def test_aihub_proxy_page_is_judged_by_the_expected_parser(tmp_path: Path) -> None:
    # 파일 구조를 요청했는데 목록처럼 보이는 줄만 있는 502 본문은 받아들이지 않는다.
    provider = AihubProvider(
        _store(tmp_path),
        HttpClient(
            ["aihub.or.kr"],
            opener=FakeOpener(lambda r: FakeResponse(502, b"502, Bad Gateway\n")),
        ),
    )
    with pytest.raises(KODFCError) as raised:
        provider.list_files("569")
    assert raised.value.code == "PROVIDER_UNAVAILABLE"
