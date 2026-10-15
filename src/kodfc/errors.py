"""KODFC 예외 정의."""

import re

_CODE_PREFIX = re.compile(r"([A-Z][A-Z0-9_]{2,63}):\s*")


class KODFCError(Exception):
    """사용자에게 설명할 수 있는 KODFC 기본 예외.

    메시지는 ``"CODE: 설명"`` 형식을 따른다. ``code``와 ``detail``은 이 형식을 나눠 돌려주며,
    코드가 없는 기존 메시지에서는 ``code``가 ``None``이다.
    """

    @property
    def code(self) -> str | None:
        match = _CODE_PREFIX.match(str(self))
        return match.group(1) if match else None

    @property
    def detail(self) -> str:
        message = str(self)
        match = _CODE_PREFIX.match(message)
        return message[match.end() :] if match else message


class UnsafeURLError(ValueError):
    """공개 URL로 기록할 수 없는 값(인증정보, 비 HTTP(S), 잘못된 형식 등)을 거부할 때 발생한다."""
