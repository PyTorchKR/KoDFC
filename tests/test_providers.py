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
from kodfc.providers.base import safe_relative_path, safe_segment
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


def _portal_handler(request: HttpRequest) -> FakeResponse:
    parts = urlsplit(request.url)
    if parts.hostname == "api.odcloud.kr":
        assert request.headers["Authorization"] == "Infuser PORTAL-KEY"
        assert _query(request)["cond[title::LIKE]"] == "교통"
        return json_response(
            {
                "page": 1,
                "perPage": 2,
                "matchCount": 5,
                "data": [
                    {
                        "list_id": 15000001,
                        "title": "합성 교통량",
                        "org_nm": "합성기관",
                        "ext": "CSV",
                    },
                    {"title": "ID 없는 행"},
                ],
            }
        )
    if parts.path == "/catalog/15000001/fileData.json":
        return json_response(
            {
                "name": "합성 교통량",
                "description": "합성 설명",
                "url": "https://www.data.go.kr/data/15000001/fileData.do",
                "license": "https://data.go.kr/ugs/selectPortalPolicyView.do",
                "keywords": ["교통,합성"],
                "creator": {"name": "합성기관"},
                "dateModified": "2026-01-02",
                "distribution": [
                    {
                        "contentUrl": "https://www.data.go.kr/cmm/fileDownload.do?id=1",
                        "encodingFormat": "CSV",
                    }
                ],
            }
        )
    if parts.path == "/cmm/fileDownload.do":
        return FakeResponse(200, "지점,교통량\nA,1\n".encode())
    return FakeResponse(404)


def test_data_go_kr_search_detail_files_download(tmp_path: Path) -> None:
    opener = FakeOpener(_portal_handler)
    provider = DataGoKrProvider(
        _store(tmp_path, DATA_GO_KR_KEY="PORTAL-KEY"),
        HttpClient(["api.odcloud.kr", "data.go.kr"], opener=opener),
    )
    result = provider.search("교통", limit=2, offset=0)
    assert (len(result.items), result.total, result.has_more) == (1, 5, True)
    assert result.items[0].dataset_id == "15000001" and result.items[0].formats == ("CSV",)

    detail = provider.get("15000001")
    assert detail.access_type == "open" and detail.keywords == ("교통", "합성")
    assert detail.to_dict()["license_basis"] == "provider_declared"
    files = provider.list_files("15000001")
    assert [(f.file_id, f.name, f.format) for f in files] == [("1", "합성 교통량.csv", "csv")]

    saved = provider.download("15000001", [], tmp_path, max_bytes=1000, options={})
    assert (tmp_path / saved[0].path).read_text(encoding="utf-8").startswith("지점,교통량")
    with pytest.raises(KODFCError, match="INVALID_FILE_ID"):
        provider.download("15000001", ["9"], tmp_path, max_bytes=1000, options={})
    with pytest.raises(KODFCError, match="PROVIDER_NOT_FOUND"):
        provider.get("15999999")


def test_data_go_kr_refuses_download_url_on_other_host(tmp_path: Path) -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        return json_response(
            {"name": "x", "distribution": [{"contentUrl": "https://evil.test/a.csv"}]}
        )

    provider = DataGoKrProvider(
        _store(tmp_path), HttpClient(["data.go.kr"], opener=FakeOpener(handler))
    )
    with pytest.raises(KODFCError, match="PROVIDER_URL_NOT_ALLOWED"):
        provider.download("15000001", [], tmp_path, max_bytes=1000, options={})


# --- AI Hub -----------------------------------------------------------------

AIHUB_LIST = """안내: 합성 목록입니다.
=========== 조회 결과 ===========
569, 합성 행정 문서 데이터
71565, 합성 표 질의응답 데이터
"""
AIHUB_TREE = """The contents are encoded in UTF-8.
    └─합성 데이터
        ├─Training
        │  └─TL1.zip | 2 MB | 51937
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
    assert [(f.file_id, f.name, f.size_bytes) for f in files] == [
        ("51937", "TL1.zip", 2 * 1024**2),
        ("51938", "VL1.zip", 512 * 1024),
    ]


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
        if path == "/info/dataset.do":
            return FakeResponse(200, AIHUB_LIST.encode())
        if path == "/info/569.do":
            return FakeResponse(200, AIHUB_TREE.encode())
        assert path == "/down/0.6/569.do" and _query(request)["fileSn"] == "51937"
        assert request.headers["apikey"] == "AIHUB-KEY"
        return FakeResponse(200, archive)

    opener = FakeOpener(handler)
    provider = AihubProvider(
        _store(tmp_path, AIHUB_APIKEY="AIHUB-KEY"), HttpClient(["api.aihub.or.kr"], opener=opener)
    )
    result = provider.search("행정 문서", limit=10, offset=0)
    assert [item.dataset_id for item in result.items] == ["569"]
    assert result.items[0].access_type == "approval_required"
    assert result.items[0].license_text is None
    assert len(provider.list_files("569")) == 2

    target = tmp_path / "out"
    target.mkdir()
    saved = provider.download("569", ["51937"], target, max_bytes=100_000, options={})
    assert sorted(item.path for item in saved) == ["outside.txt", "합성/TL1.zip"]
    assert (target / "합성" / "TL1.zip").read_bytes() == b"AAABBB"
    assert not (tmp_path / "outside.txt").exists()
    assert sorted(p.name for p in target.rglob("*") if p.is_file()) == ["TL1.zip", "outside.txt"]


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


def test_huggingface_gated_dataset_tells_user_to_accept_terms(tmp_path: Path) -> None:
    provider = HuggingFaceProvider(
        _store(tmp_path),
        HttpClient(["huggingface.co"], opener=FakeOpener(lambda r: FakeResponse(401))),
    )
    with pytest.raises(KODFCError) as raised:
        provider.get("synthetic/gated")
    assert raised.value.code == "PROVIDER_ACCESS_NOT_APPROVED"
