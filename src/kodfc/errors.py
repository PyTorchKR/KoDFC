"""KODFC 예외 정의."""


class KODFCError(Exception):
    """사용자에게 설명할 수 있는 KODFC 기본 예외."""


class UnsafeURLError(ValueError):
    """공개 URL로 기록할 수 없는 값(인증정보, 비 HTTP(S), 잘못된 형식 등)을 거부할 때 발생한다."""
