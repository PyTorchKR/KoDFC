"""사람 reviewer·owner 식별자를 판정하는 공통 규칙.

acceptance record, program evidence, 원격 CI matrix와 release ledger가 같은 규칙을 써야
한 ledger에서 거부되는 자동화 식별자가 다른 ledger에서 사람으로 통과하지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

# 어디에 나오든 자동화를 뜻하는 토큰이다. 사람 ID에 우연히 들어갈 가능성이 낮다.
AUTOMATION_IDENTITY_TOKENS: Final = frozenset(
    {
        "automated",
        "automation",
        "bot",
        "chatgpt",
        "claude",
        "codex",
        "copilot",
        "dependabot",
        "gemini",
        "gpt",
        "llm",
        "renovate",
    }
)
# ``ci-park``이나 ``lee.agent``처럼 사람 ID의 일부일 수 있는 짧은 토큰이다. 식별자 전체가 이런
# 토큰과 일반 서비스 단어로만 이루어진 경우(``ci``, ``github-actions``, ``release-agent``)에만
# 자동화로 본다.
AMBIGUOUS_AUTOMATION_TOKENS: Final = frozenset(
    {"actions", "agent", "assistant", "ci", "pipeline", "runner", "workflow"}
)
GENERIC_SERVICE_TOKENS: Final = frozenset(
    {"app", "auto", "build", "deploy", "github", "gitlab", "release", "service", "system"}
)
AUTOMATION_IDENTITY_PHRASES: Final = (
    "ai-assisted",
    "ai_assisted",
    "machine-generated",
)

_TOKEN = re.compile(r"[a-z0-9]+")


def normalized_identity(value: object) -> str | None:
    """동일인 비교용 표준형을 돌려준다. 문자열이 아니거나 비어 있으면 ``None``이다.

    NFKC 정규화, casefold와 공백 축약을 적용하므로 전각 문자나 연속 공백만 다른 두 식별자를
    서로 다른 사람으로 취급하지 않는다.
    """

    if not isinstance(value, str):
        return None
    normalized = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    return normalized or None


def looks_automated_identity(value: str) -> bool:
    """자동화 도구·봇으로 보이는 식별자인지 보수적으로 판정한다."""

    normalized = unicodedata.normalize("NFKC", value).casefold()
    tokens = set(_TOKEN.findall(normalized))
    if tokens & AUTOMATION_IDENTITY_TOKENS or any(
        phrase in normalized for phrase in AUTOMATION_IDENTITY_PHRASES
    ):
        return True
    # 한글 이름처럼 ASCII 토큰이 없는 식별자는 아래 조건에 걸리지 않는다.
    return bool(tokens & AMBIGUOUS_AUTOMATION_TOKENS) and tokens <= (
        AMBIGUOUS_AUTOMATION_TOKENS | GENERIC_SERVICE_TOKENS
    )


def is_human_identity(value: object) -> bool:
    """앞뒤 공백이 없는 비어 있지 않은 문자열이고 자동화 식별자가 아닌지 확인한다."""

    return (
        isinstance(value, str)
        and bool(value)
        and value == value.strip()
        and not looks_automated_identity(value)
    )
