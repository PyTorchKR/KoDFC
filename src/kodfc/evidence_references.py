"""사람 검토 PR과 CI 실행 근거 URL의 보수적인 의미 검증."""

from __future__ import annotations

import re
from urllib.parse import SplitResult, unquote, urlsplit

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
_RELEASE_PATHS = (
    re.compile(r"/releases/tag/[A-Za-z0-9][A-Za-z0-9._+-]*/?$"),
    re.compile(r"/-/releases/[A-Za-z0-9][A-Za-z0-9._+-]*/?$"),
)
_RESERVED_HOSTS = frozenset(
    {
        "example.com",
        "example.net",
        "example.org",
        "localhost",
    }
)
_GENERIC_REPOSITORY_PATHS = frozenset(
    {
        "/example",
        "/example-org",
        "/example-owner",
        "/owner/project",
        "/owner/repository",
    }
)
_NON_REPOSITORY_SEGMENTS = frozenset(
    {
        "actions",
        "builds",
        "ci",
        "jobs",
        "merge_requests",
        "pipelines",
        "pull",
        "pulls",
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


def is_repository_reference(value: object) -> bool:
    """실제 owner/repository를 나타내는 query 없는 HTTPS URL인지 판정한다."""

    return _validated_repository_reference(value) is not None


def reference_matches_repository(
    value: object,
    repository_url: object,
    *,
    kind: str,
) -> bool:
    """PR 또는 CI URL이 선언된 동일 repository 아래에 있는지 판정한다."""

    reference = _validated_https_reference(value)
    repository = _validated_repository_reference(repository_url)
    if reference is None or repository is None:
        return False
    if kind == "pull_request":
        if _PULL_REQUEST_PATH.search(reference.path) is None:
            return False
    elif kind == "ci_run":
        if not any(pattern.search(reference.path) for pattern in _CI_PATHS):
            return False
    elif kind == "release":
        if not any(pattern.search(reference.path) for pattern in _RELEASE_PATHS):
            return False
    else:
        raise ValueError(f"지원하지 않는 evidence reference kind입니다: {kind}")
    return _reference_authority(reference) == _reference_authority(
        repository
    ) and reference.path.startswith(f"{_repository_path(repository)}/")


def canonical_repository_reference(value: object) -> str | None:
    """비교 가능한 repository HTTPS URL을 반환하며 유효하지 않으면 ``None``이다."""

    parsed = _validated_repository_reference(value)
    if parsed is None:
        return None
    return f"https://{_reference_authority(parsed)}{_repository_path(parsed)}"


def _validated_https_reference(value: object) -> SplitResult | None:
    if not isinstance(value, str):
        return None
    try:
        normalized = validate_public_url(value, field="evidence reference")
    except NormalizationError:
        return None
    parsed = urlsplit(normalized)
    hostname = (parsed.hostname or "").casefold().rstrip(".")
    path_parts = tuple(part for part in parsed.path.split("/") if part)
    if (
        parsed.scheme != "https"
        or parsed.query
        or parsed.fragment
        or unquote(parsed.path) != parsed.path
        or "\\" in parsed.path
        or "//" in parsed.path
        or any(part in {".", ".."} for part in path_parts)
        or _is_generic_host(hostname)
        or _is_generic_path(parsed.path)
    ):
        return None
    return parsed


def _validated_repository_reference(value: object) -> SplitResult | None:
    parsed = _validated_https_reference(value)
    if parsed is None:
        return None
    repository_path = _repository_path(parsed)
    parts = tuple(part for part in repository_path.split("/") if part)
    if (
        len(parts) < 2
        or _is_generic_path(repository_path)
        or any(part.casefold() in _NON_REPOSITORY_SEGMENTS for part in parts)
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
    lowered = path.casefold().rstrip("/")
    return lowered in _GENERIC_REPOSITORY_PATHS or lowered.startswith(
        (
            "/example/",
            "/example-org/",
            "/example-owner/",
            "/owner/project/",
            "/owner/repository/",
        )
    )


def _repository_path(reference: SplitResult) -> str:
    path = reference.path.rstrip("/")
    return path[:-4] if path.casefold().endswith(".git") else path


def _reference_authority(reference: SplitResult) -> str:
    hostname = (reference.hostname or "").casefold().rstrip(".")
    try:
        port = reference.port
    except ValueError:
        return ""
    return hostname if port in {None, 443} else f"{hostname}:{port}"
