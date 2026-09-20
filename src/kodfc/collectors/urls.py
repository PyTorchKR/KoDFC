"""수집기용 공개 URL 검사. 공통 규칙은 ``kodfc.urls``에 있고 여기서는 오류 계약만 맞춘다.

수집 pipeline은 레코드별 실패를 ``NormalizationError``로 모으므로 공통 모듈의
``UnsafeURLError``를 같은 메시지의 ``NormalizationError``로 바꿔 전달한다.
"""

from __future__ import annotations

from kodfc import urls as _urls
from kodfc.collectors.models import NormalizationError
from kodfc.errors import UnsafeURLError


def validate_public_url(value: str, *, field: str) -> str:
    """인증정보가 없는 공개 HTTP(S) URL인지 확인한다."""

    try:
        return _urls.validate_public_url(value, field=field)
    except UnsafeURLError as error:
        raise NormalizationError(str(error)) from None


def canonical_public_url(value: str, *, field: str) -> str:
    """ID 생성용으로 정규화한 공개 URL을 돌려준다."""

    try:
        return _urls.canonical_public_url(value, field=field)
    except UnsafeURLError as error:
        raise NormalizationError(str(error)) from None


public_url_slug_identity = _urls.public_url_slug_identity
