"""제공처 호출용 HTTP 클라이언트.

표준 라이브러리만 쓴다. HTTPS와 허용 호스트만 호출하고, 리다이렉트를 직접 따라가며 호스트가
바뀌면 인증 헤더를 지운다. 오류 문구에는 호스트와 경로만 쓰고 쿼리(키가 들어갈 수 있음)는 뺀다.
테스트는 ``opener``에 가짜 함수를 넣어 네트워크 없이 실행한다.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Protocol
from urllib.parse import urlencode, urljoin, urlsplit

from kodfc.errors import KODFCError

DEFAULT_TIMEOUT_SECONDS: Final[float] = 30.0
DEFAULT_MAX_RESPONSE_BYTES: Final[int] = 8 * 1024 * 1024
MAX_REDIRECTS: Final[int] = 5
# 취소 확인이 조각마다 한 번이므로 느린 연결에서도 곧 멈추도록 조각을 작게 둔다.
_CHUNK_BYTES: Final[int] = 64 * 1024
# 다른 호스트로 리다이렉트될 때는 이 헤더만 남긴다. 인증 헤더 이름은 제공처마다 달라서
# 지울 목록이 아니라 남길 목록으로 관리한다.
_FORWARDABLE_HEADERS: Final[frozenset[str]] = frozenset({"user-agent", "accept"})
USER_AGENT: Final[str] = "kodfc (+https://github.com/PyTorchKR/KoDFC)"


class Activity:
    """진행 중인 작업의 취소 신호와 받은 바이트 수. 작업 스레드와 조회 스레드가 함께 본다."""

    def __init__(self) -> None:
        self._cancelled = threading.Event()
        self.bytes_received = 0

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def cancel(self) -> None:
        self._cancelled.set()

    def check(self) -> None:
        if self._cancelled.is_set():
            raise KODFCError("JOB_CANCELLED: 사용자의 요청으로 작업을 취소했습니다.")

    def add_bytes(self, count: int) -> None:
        self.bytes_received += count


_ACTIVITY: ContextVar[Activity | None] = ContextVar("kodfc_http_activity", default=None)


@contextmanager
def use_activity(activity: Activity) -> Iterator[None]:
    """이 스레드의 HTTP 호출이 ``activity``에 진행 상황을 알리고 취소를 확인하게 한다."""

    token = _ACTIVITY.set(activity)
    try:
        yield
    finally:
        _ACTIVITY.reset(token)


@dataclass(frozen=True, slots=True)
class HttpRequest:
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    timeout: float = DEFAULT_TIMEOUT_SECONDS


class RawResponse(Protocol):
    """``opener``가 돌려주는 응답. 본문은 ``read``로 나눠 읽는다."""

    status: int
    headers: Mapping[str, str]

    def read(self, size: int = -1, /) -> bytes: ...

    def close(self) -> None: ...


Opener = Callable[[HttpRequest], RawResponse]


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.body.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError, RecursionError) as error:
            raise KODFCError(
                "PROVIDER_RESPONSE_INVALID: 제공처 응답이 JSON 형식이 아닙니다."
            ) from error


@dataclass(frozen=True, slots=True)
class DownloadResult:
    path: Path
    size_bytes: int
    sha256: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class _UrllibResponse:
    def __init__(self, raw: Any) -> None:
        self._raw = raw
        self.status: int = int(getattr(raw, "status", None) or raw.getcode())
        self.headers: Mapping[str, str] = {k.lower(): v for k, v in raw.headers.items()}

    def read(self, size: int = -1, /) -> bytes:
        data: bytes = self._raw.read(size)
        return data

    def close(self) -> None:
        self._raw.close()


def urllib_opener(request: HttpRequest) -> RawResponse:
    """리다이렉트를 따라가지 않는 기본 opener. 오류 상태도 응답으로 돌려준다."""

    opener = urllib.request.build_opener(_NoRedirect)
    raw_request = urllib.request.Request(request.url, headers=dict(request.headers), method="GET")
    try:
        return _UrllibResponse(opener.open(raw_request, timeout=request.timeout))
    except urllib.error.HTTPError as error:
        return _UrllibResponse(error)


class HttpClient:
    """허용 호스트 안에서만 GET을 보내는 클라이언트."""

    def __init__(
        self,
        allowed_hosts: Sequence[str],
        *,
        opener: Opener | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._allowed = tuple(host.lower() for host in allowed_hosts)
        self._opener = opener or urllib_opener
        self._timeout = timeout

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ) -> HttpResponse:
        response = self._open(_with_params(url, params), headers or {})
        try:
            body = response.read(max_bytes + 1)
        except (OSError, http.client.HTTPException) as error:
            raise _unavailable(url) from error
        finally:
            response.close()
        activity = _ACTIVITY.get()
        if activity is not None:
            activity.add_bytes(len(body))
        if len(body) > max_bytes:
            raise KODFCError(
                f"PROVIDER_RESPONSE_TOO_LARGE: {_public_url(url)} 응답이 {max_bytes:,}바이트를 "
                "넘습니다. 검색 조건이나 범위를 좁히세요."
            )
        return HttpResponse(response.status, response.headers, body)

    def download(
        self,
        url: str,
        destination: Path,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        max_bytes: int,
    ) -> DownloadResult:
        """본문을 새 파일로 저장한다. 상한을 넘거나 실패하면 부분 파일을 지운다."""

        activity = _ACTIVITY.get()
        response = self._open(_with_params(url, params), headers or {})
        digest = hashlib.sha256()
        written = 0
        try:
            raise_for_status(response.status, url)
            declared_text = response.headers.get("content-length", "").strip()
            declared = int(declared_text) if declared_text.isdecimal() else None
            if declared is not None and declared > max_bytes:
                raise _too_large(max_bytes)
            try:
                descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError as error:
                raise KODFCError(
                    "DOWNLOAD_TARGET_EXISTS: 같은 이름의 파일이 이미 있습니다. 덮어쓰지 않습니다."
                ) from error
            except OSError as error:
                raise _local_write_failed() from error
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    while True:
                        try:
                            chunk = response.read(_CHUNK_BYTES)
                        except (OSError, http.client.HTTPException) as error:
                            raise _unavailable(url) from error
                        if not chunk:
                            break
                        if activity is not None:
                            activity.check()
                            activity.add_bytes(len(chunk))
                        written += len(chunk)
                        if written > max_bytes:
                            raise _too_large(max_bytes)
                        digest.update(chunk)
                        try:
                            handle.write(chunk)
                        except OSError as error:
                            raise _local_write_failed() from error
                # 서버가 알린 크기보다 적게 오면 연결이 끊긴 것이다. 잘린 파일을 완료로 두지 않는다.
                if declared is not None and written != declared:
                    raise KODFCError(
                        f"PROVIDER_UNAVAILABLE: {_public_url(url)} 내려받기가 중간에 끊겼습니다"
                        f"({written:,}/{declared:,}바이트). 다시 시도하세요."
                    )
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
        finally:
            response.close()
        return DownloadResult(destination, written, digest.hexdigest())

    def _open(self, url: str, headers: Mapping[str, str]) -> RawResponse:
        current = url
        current_headers = {"User-Agent": USER_AGENT, **headers}
        activity = _ACTIVITY.get()
        for _ in range(MAX_REDIRECTS + 1):
            if activity is not None:
                activity.check()
            self._check_url(current)
            try:
                response = self._opener(HttpRequest(current, current_headers, self._timeout))
            except (OSError, ValueError, http.client.HTTPException) as error:
                raise _unavailable(current) from error
            location = response.headers.get("location")
            if response.status not in {301, 302, 303, 307, 308} or not location:
                return response
            response.close()
            try:
                target = urljoin(current, location)
                same_origin = urlsplit(target).netloc.lower() == urlsplit(current).netloc.lower()
            except ValueError as error:
                raise _unavailable(current) from error
            # 호스트나 포트가 바뀌면 인증 헤더를 넘기지 않는다.
            if not same_origin:
                current_headers = {
                    key: value
                    for key, value in current_headers.items()
                    if key.lower() in _FORWARDABLE_HEADERS
                }
            current = target
        raise KODFCError(f"PROVIDER_UNAVAILABLE: {_public_url(url)} 리다이렉트가 너무 많습니다.")

    def _check_url(self, url: str) -> None:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        allowed = any(host == name or host.endswith("." + name) for name in self._allowed)
        if parts.scheme != "https" or not allowed or parts.username or parts.password:
            raise KODFCError(
                "PROVIDER_URL_NOT_ALLOWED: 허용된 "
                "제공처 주소(HTTPS)가 아니어서 호출하지 않았습니다."
            )


def raise_for_status(status: int, url: str) -> None:
    """HTTP 오류 상태를 에이전트가 다음 행동을 고를 수 있는 코드로 바꾼다."""

    if 200 <= status < 300:
        return
    where = _public_url(url)
    if status in {401, 403}:
        raise KODFCError(
            f"PROVIDER_AUTH_FAILED: {where} 호출이 거부됐습니다({status}). 인증키가 맞는지, "
            "해당 데이터의 이용 신청·승인이 끝났는지 제공처에서 확인하세요."
        )
    if status == 404:
        raise KODFCError(f"PROVIDER_NOT_FOUND: {where}에서 대상을 찾지 못했습니다(404).")
    if status == 429:
        raise KODFCError(
            f"PROVIDER_RATE_LIMITED: {where} 호출 한도를 넘었습니다(429). 잠시 뒤 다시 시도하세요."
        )
    raise KODFCError(f"PROVIDER_UNAVAILABLE: {where} 응답 오류({status})입니다.")


def _with_params(url: str, params: Mapping[str, str] | None) -> str:
    if not params:
        return url
    separator = "&" if urlsplit(url).query else "?"
    return url + separator + urlencode(params)


def _public_url(url: str) -> str:
    """쿼리와 인증정보를 뺀 주소. 오류 문구에는 이 값만 쓴다."""

    parts = urlsplit(url)
    return f"{parts.hostname or ''}{parts.path}"


def _unavailable(url: str) -> KODFCError:
    return KODFCError(
        f"PROVIDER_UNAVAILABLE: {_public_url(url)}에 연결하지 못했습니다. 네트워크와 제공처 상태를 "
        "확인한 뒤 다시 시도하세요."
    )


def _local_write_failed() -> KODFCError:
    return KODFCError(
        "WORKSPACE_UNAVAILABLE: 받은 자료를 저장하지 못했습니다. 디스크 공간과 폴더 권한을 "
        "확인하세요."
    )


def _too_large(max_bytes: int) -> KODFCError:
    return KODFCError(
        "DOWNLOAD_TOO_LARGE: 내려받을 크기가 상한 "
        f"{max_bytes:,}바이트를 넘습니다. 파일을 골라 받거나 "
        "서버 시작 인자 --max-download-bytes를 늘리세요."
    )
