"""한국어 우선 명령줄 인수 오류 처리."""

from __future__ import annotations

import argparse
import sys
from typing import Never

_REQUIRED_PREFIX = "the following arguments are required: "
_ARGUMENT_PREFIX = "argument "
_SAFE_DIRECT_ERRORS = frozenset(
    {"--repository-root 또는 KODFC_REPOSITORY_ROOT 환경 변수를 지정해야 합니다."}
)
_SAFE_ARGUMENT_DETAILS = frozenset(
    {
        "날짜는 YYYY-MM-DD 형식이어야 합니다.",
        "1 이상의 정수가 필요합니다.",
    }
)


class KoreanArgumentParser(argparse.ArgumentParser):
    """argparse 사용법 오류를 원래 입력값 없이 한국어로 출력한다."""

    def format_usage(self) -> str:
        """기본 사용법 머리말을 한국어로 반환한다."""

        usage = super().format_usage()
        if usage.startswith("usage: "):
            return f"사용법: {usage.removeprefix('usage: ')}"
        return usage

    def error(self, message: str) -> Never:
        """안전하게 지역화한 오류를 출력하고 종료 코드 2로 끝낸다."""

        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: 오류: {_localized_error(message)}\n")


def _localized_error(message: str) -> str:
    if message.startswith(_REQUIRED_PREFIX):
        argument_names = message.removeprefix(_REQUIRED_PREFIX)
        return f"필수 인수가 누락되었습니다: {argument_names}"

    if message.startswith("one of the arguments ") and message.endswith(" is required"):
        return "상호 배타적인 인수 중 하나가 필요합니다."

    if message.startswith("unrecognized arguments:"):
        return "인식할 수 없는 인수가 있습니다."

    if message.startswith("ambiguous option:"):
        return "어느 옵션인지 구분할 수 없는 인수가 있습니다."

    if message.startswith(_ARGUMENT_PREFIX):
        argument_name, separator, detail = message.removeprefix(_ARGUMENT_PREFIX).partition(": ")
        if not separator:
            return "명령줄 인수가 올바르지 않습니다."
        return f"인수 {argument_name}: {_localized_argument_detail(detail)}"

    if message in _SAFE_DIRECT_ERRORS:
        return message

    return "명령줄 인수가 올바르지 않습니다."


def _localized_argument_detail(detail: str) -> str:
    if detail.startswith("invalid choice:"):
        return "허용되지 않은 값입니다. 사용법에 표시된 값 중 하나를 선택하세요."
    if detail.startswith("invalid int value:"):
        return "정수가 필요합니다."
    if detail == "expected one argument":
        return "값 하나가 필요합니다."
    if detail == "expected at least one argument":
        return "값이 하나 이상 필요합니다."
    if detail.startswith("expected ") and detail.endswith(" arguments"):
        return "필요한 개수의 값을 지정해야 합니다."
    if detail.startswith("not allowed with argument"):
        return "함께 사용할 수 없는 인수가 지정되었습니다."
    if detail in _SAFE_ARGUMENT_DETAILS:
        return detail
    return "값이 올바르지 않습니다."
