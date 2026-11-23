"""제공처 테스트용 가짜 HTTP opener. 모든 응답은 합성 자료다."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping
from typing import Any

from kodfc.http import HttpRequest


class FakeResponse:
    def __init__(
        self, status: int = 200, body: bytes = b"", headers: Mapping[str, str] | None = None
    ):
        self.status = status
        self.headers: Mapping[str, str] = dict(headers or {})
        self._stream = io.BytesIO(body)
        self.closed = False

    def read(self, size: int = -1, /) -> bytes:
        return self._stream.read(size)

    def close(self) -> None:
        self.closed = True


def json_response(document: Any, status: int = 200) -> FakeResponse:
    return FakeResponse(status, json.dumps(document, ensure_ascii=False).encode("utf-8"))


class FakeOpener:
    """요청을 기록하고 ``handler(request)``가 만든 응답을 돌려준다."""

    def __init__(self, handler: Callable[[HttpRequest], FakeResponse]) -> None:
        self._handler = handler
        self.requests: list[HttpRequest] = []

    def __call__(self, request: HttpRequest) -> FakeResponse:
        self.requests.append(request)
        return self._handler(request)
