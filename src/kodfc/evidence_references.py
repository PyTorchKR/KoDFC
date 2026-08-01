"""사람 검토 PR과 CI 실행 근거 URL의 보수적인 의미 검증."""

from __future__ import annotations

import re
from urllib.parse import SplitResult, urlsplit

from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import validate_public_url

_PULL_REQUEST_PATH = re.compile(
    r"(?:"
    r"/(?:pull|pulls)/[1-9][0-9]*"
    r"|/-/merge_requests/[1-9][0-9]*"
    r"|/merge_requests/[1-9][0-9]*"
    r"|/pull-requests/[1-9][0-9]*"
    r")(?:/(?:files|commits|changes|diffs))?/?$"
)
_CI_PATHS = (
    re.compile(r"/actions/runs/[1-9][0-9]*(?:/job/[1-9][0-9]*)?/?$"),
    re.compile(r"/-/(?:pipelines|jobs)/[1-9][0-9]*/?$"),
    re.compile(r"/(?:pipelines|builds|jobs)/[A-Za-z0-9._-]+/?$"),
    re.compile(r"/job/[A-Za-z0-9._-]+/[1-9][0-9]*/?$"),
    re.compile(r"/ci/(?:runs|pipelines|builds|jobs)/[A-Za-z0-9._-]+/?$"),
)
_RESERVED_HOSTS = frozenset(
    {
        "example.com",
        "example.net",
        "example.org",
        "localhost",
    }
)


def is_pull_request_reference(value: object) -> bool:
    """민감 query가 없는 실제 pull/merge request 형태의 HTTPS URL인지 판정한다."""

    parsed = _validated_https_reference(value)
    return parsed is not None and _PULL_REQUEST_PATH.search(parsed.path) is not None


def is_ci_run_reference(value: object) -> bool:
    """run 식별자를 가진 CI-like HTTPS URL인지 판정한다."""

    parsed = _validated_https_reference(value)
    return parsed is not None and any(pattern.search(parsed.path) for pattern in _CI_PATHS)


def _validated_https_reference(value: object) -> SplitResult | None:
    if not isinstance(value, str):
        return None
    try:
        normalized = validate_public_url(value, field="evidence reference")
    except NormalizationError:
        return None
    parsed = urlsplit(normalized)
    hostname = (parsed.hostname or "").casefold().rstrip(".")
    if (
        parsed.scheme != "https"
        or parsed.query
        or parsed.fragment
        or _is_generic_host(hostname)
        or _is_generic_path(parsed.path)
    ):
        return None
    return parsed


def _is_generic_host(hostname: str) -> bool:
    return (
        hostname in _RESERVED_HOSTS
        or hostname.endswith((".example", ".invalid", ".localhost", ".test"))
        or hostname.startswith("example.")
    )


def _is_generic_path(path: str) -> bool:
    lowered = path.casefold()
    return lowered.startswith(
        (
            "/example/",
            "/example-org/",
            "/example-owner/",
            "/owner/project/",
            "/owner/repository/",
        )
    )
