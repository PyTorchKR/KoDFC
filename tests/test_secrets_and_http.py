from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from provider_fakes import FakeOpener, FakeResponse

from kodfc.errors import KODFCError
from kodfc.http import HttpClient, HttpRequest
from kodfc.secrets import SecretStore


def test_env_wins_over_file_and_status_hides_values(tmp_path: Path) -> None:
    store = SecretStore(env={}, config_dir=tmp_path)
    store.set("kosis", "file-key\n")
    assert store.get("kosis") == "file-key"
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600

    with_env = SecretStore(env={"KOSIS_API_KEY": " env-key "}, config_dir=tmp_path)
    assert with_env.get("kosis") == "env-key"
    statuses = {item.provider: item.to_dict() for item in with_env.status()}
    assert statuses["kosis"]["source"] == "env"
    assert statuses["aihub"] == {
        "provider": "aihub",
        "configured": False,
        "source": None,
        "env_names": ["KODFC_AIHUB_KEY", "AIHUB_APIKEY", "AIHUB_API_KEY"],
        "issue_url": statuses["aihub"]["issue_url"],
    }
    assert "env-key" not in repr(statuses) and "file-key" not in repr(statuses)


def test_set_remove_roundtrip_with_special_characters(tmp_path: Path) -> None:
    store = SecretStore(env={}, config_dir=tmp_path)
    value = 'a"b\\c=d+/한글%2B'
    store.set("data-go-kr", value)
    store.set("huggingface", "hf_x")
    assert SecretStore(env={}, config_dir=tmp_path).get("data-go-kr") == value
    assert store.remove("data-go-kr") is True
    assert store.remove("data-go-kr") is False
    assert store.get("huggingface") == "hf_x"


def test_missing_key_error_names_no_secret_and_tells_next_step(tmp_path: Path) -> None:
    store = SecretStore(env={}, config_dir=tmp_path)
    with pytest.raises(KODFCError) as raised:
        store.require("aihub")
    assert raised.value.code == "PROVIDER_AUTH_REQUIRED"
    assert "kodfc auth set aihub" in str(raised.value)


@pytest.mark.parametrize("value", ["", "  ", "a\nb", "x" * 5000])
def test_invalid_secret_rejected(tmp_path: Path, value: str) -> None:
    with pytest.raises(KODFCError, match="INVALID_SECRET"):
        SecretStore(env={}, config_dir=tmp_path).set("kosis", value)


def test_unknown_provider_and_world_readable_file_rejected(tmp_path: Path) -> None:
    store = SecretStore(env={}, config_dir=tmp_path)
    with pytest.raises(KODFCError, match="UNKNOWN_PROVIDER"):
        store.get("nope")
    store.set("kosis", "k")
    if os.name == "posix":
        store.path.chmod(0o644)
        with pytest.raises(KODFCError, match="SECRETS_FILE_UNSAFE"):
            store.get("kosis")


def test_get_blocks_other_hosts_and_plain_http() -> None:
    opener = FakeOpener(lambda request: FakeResponse(200, b"ok"))
    client = HttpClient(["example.kr"], opener=opener)
    assert client.get("https://api.example.kr/x").body == b"ok"
    for url in ("http://example.kr/x", "https://evil.test/x", "https://example.kr.evil.test/x"):
        with pytest.raises(KODFCError, match="PROVIDER_URL_NOT_ALLOWED"):
            client.get(url)
    assert len(opener.requests) == 1


def test_redirect_to_other_host_drops_auth_and_checks_allowlist() -> None:
    def handler(request: HttpRequest) -> FakeResponse:
        if request.url.startswith("https://a.example.kr/"):
            return FakeResponse(302, headers={"location": "https://cdn.example.kr/file"})
        return FakeResponse(200, b"data")

    opener = FakeOpener(handler)
    client = HttpClient(["example.kr"], opener=opener)
    assert (
        client.get("https://a.example.kr/x", headers={"Authorization": "Bearer t"}).body == b"data"
    )
    assert "Authorization" in opener.requests[0].headers
    assert "Authorization" not in opener.requests[1].headers

    # 이름이 다른 인증 헤더도 다른 호스트로는 넘기지 않는다.
    custom = FakeOpener(handler)
    HttpClient(["example.kr"], opener=custom).get(
        "https://a.example.kr/x", headers={"X-API-KEY": "k", "apikey": "k", "Accept": "a/b"}
    )
    assert set(custom.requests[1].headers) == {"User-Agent", "Accept"}

    outside = FakeOpener(lambda r: FakeResponse(302, headers={"location": "https://evil.test/"}))
    with pytest.raises(KODFCError, match="PROVIDER_URL_NOT_ALLOWED"):
        HttpClient(["example.kr"], opener=outside).get("https://a.example.kr/x")


def test_errors_never_include_query_or_key() -> None:
    def failing(request: HttpRequest) -> FakeResponse:
        raise OSError("connect failed https://example.kr/x?apiKey=SECRET")

    client = HttpClient(["example.kr"], opener=FakeOpener(failing))
    with pytest.raises(KODFCError) as raised:
        client.get("https://example.kr/x", params={"apiKey": "SECRET"})
    assert raised.value.code == "PROVIDER_UNAVAILABLE"
    assert "SECRET" not in str(raised.value) and "apiKey" not in str(raised.value)


def test_response_and_download_size_limits(tmp_path: Path) -> None:
    client = HttpClient(["example.kr"], opener=FakeOpener(lambda r: FakeResponse(200, b"x" * 100)))
    with pytest.raises(KODFCError, match="PROVIDER_RESPONSE_TOO_LARGE"):
        client.get("https://example.kr/x", max_bytes=10)
    target = tmp_path / "big.bin"
    with pytest.raises(KODFCError, match="DOWNLOAD_TOO_LARGE"):
        client.download("https://example.kr/x", target, max_bytes=10)
    assert not target.exists()

    result = client.download("https://example.kr/x", target, max_bytes=1000)
    assert (result.size_bytes, target.read_bytes()) == (100, b"x" * 100)
    with pytest.raises(KODFCError, match="DOWNLOAD_TARGET_EXISTS"):
        client.download("https://example.kr/x", target, max_bytes=1000)


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "PROVIDER_AUTH_FAILED"),
        (404, "PROVIDER_NOT_FOUND"),
        (429, "PROVIDER_RATE_LIMITED"),
        (500, "PROVIDER_UNAVAILABLE"),
    ],
)
def test_download_maps_http_status(tmp_path: Path, status: int, code: str) -> None:
    client = HttpClient(["example.kr"], opener=FakeOpener(lambda r: FakeResponse(status, b"no")))
    with pytest.raises(KODFCError) as raised:
        client.download("https://example.kr/x", tmp_path / "f", max_bytes=10)
    assert raised.value.code == code
    assert not (tmp_path / "f").exists()
