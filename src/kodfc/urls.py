"""공개 URL의 안전성 검사와 ID용 정규화.

수집기뿐 아니라 검증기와 증거 ledger도 쓰는 공통 규칙이므로 ``kodfc.collectors`` 밖에 둔다.
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import SplitResult, parse_qsl, urlencode, urlsplit, urlunsplit

from kodfc.errors import UnsafeURLError

_ALLOWED_SCHEMES: Final = frozenset({"http", "https"})
_MAX_QUERY_FIELDS = 1_000
_SENSITIVE_QUERY_PARTS: Final = frozenset(
    {
        "credential",
        "credentials",
        "key",
        "password",
        "passwd",
        "secret",
        "sig",
        "signature",
        "token",
    }
)
_SENSITIVE_COMPACT_NAMES: Final = frozenset(
    {
        "accesstoken",
        "accesskey",
        "auth",
        "authentication",
        "apikey",
        "authorization",
        "awsaccesskeyid",
        "clientsecret",
        "credential",
        "credentials",
        "password",
        "secret",
        "secretkey",
        "servicekey",
        "sig",
        "signature",
        "token",
        "xamzcredential",
        "xamzsecuritytoken",
        "xamzsignature",
    }
)


def validate_public_url(value: str, *, field: str) -> str:
    """공개용 HTTP(S) URL인지 검사하고 공백을 제거한 값을 반환한다."""

    stripped, _, _, _ = _parse_public_url(value, field=field)
    return stripped


def canonical_public_url(value: str, *, field: str) -> str:
    """안정적인 ID 계산을 위한 공개 URL 정규형을 반환한다."""

    _, parsed, port, query_pairs = _parse_public_url(value, field=field)
    scheme = parsed.scheme.casefold()
    hostname = parsed.hostname
    if hostname is None:  # _parse_public_url에서 검사하지만 타입을 좁힌다.
        raise _invalid_url(field)

    try:
        normalized_hostname = (
            hostname.casefold()
            if ":" in hostname
            else hostname.encode("idna").decode("ascii").casefold()
        )
    except UnicodeError:
        raise _invalid_url(field) from None
    host = f"[{normalized_hostname}]" if ":" in normalized_hostname else normalized_hostname
    is_default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if port is None or is_default_port else f"{host}:{port}"
    canonical = SplitResult(
        scheme=scheme,
        netloc=netloc,
        path=parsed.path or "/",
        query=urlencode(sorted(query_pairs)),
        fragment="",
    )
    return urlunsplit(canonical)


def public_url_slug_identity(canonical_url: str) -> str:
    """정규 URL에서 query를 제외한 비밀 비노출 slug 입력을 반환한다."""

    parsed = urlsplit(canonical_url)
    return urlunsplit(
        SplitResult(
            scheme=parsed.scheme,
            netloc=parsed.netloc,
            path=parsed.path,
            query="",
            fragment="",
        )
    )


def _parse_public_url(
    value: str,
    *,
    field: str,
) -> tuple[str, SplitResult, int | None, list[tuple[str, str]]]:
    stripped = value.strip()
    if not stripped:
        raise _invalid_url(field)

    try:
        parsed = urlsplit(stripped)
        hostname = parsed.hostname
        port = parsed.port
        query_pairs = parse_qsl(
            parsed.query,
            keep_blank_values=True,
            max_num_fields=_MAX_QUERY_FIELDS,
        )
    except (UnicodeError, ValueError):
        raise _invalid_url(field) from None

    if (
        parsed.scheme.casefold() not in _ALLOWED_SCHEMES
        or hostname is None
        or not hostname.strip()
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise _invalid_url(field)
    if any(_is_sensitive_query_key(key) for key, _ in query_pairs):
        raise UnsafeURLError(f"{field}에는 인증정보가 포함된 query parameter를 사용할 수 없습니다.")
    return stripped, parsed, port, query_pairs


def _is_sensitive_query_key(value: str) -> bool:
    parts = tuple(part for part in re.split(r"[^a-z0-9]+", value.casefold()) if part)
    compact = "".join(parts)
    return (
        any(part in _SENSITIVE_QUERY_PARTS for part in parts)
        or compact in _SENSITIVE_COMPACT_NAMES
        or any(
            compact.endswith(suffix)
            for suffix in (
                "accesstoken",
                "apikey",
                "clientsecret",
                "credential",
                "password",
                "signature",
            )
        )
    )


def _invalid_url(field: str) -> UnsafeURLError:
    return UnsafeURLError(f"{field}은 hostname을 포함한 공개 HTTP(S) URL이어야 합니다.")
