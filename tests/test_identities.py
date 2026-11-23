from __future__ import annotations

import pytest

from kodfc.identities import is_human_identity, looks_automated_identity, normalized_identity
from kodfc.program.acceptance import looks_automated_reviewer


@pytest.mark.parametrize(
    "identity",
    [
        "codex-assisted-draft",
        "claude",
        "ChatGPT",
        "github-copilot",
        "dependabot[bot]",
        "github-actions-ci",
        "github-actions",
        "ci",
        "CI Runner",
        "release-agent",
        "assistant",
        "release-bot",
        "ai-assisted reviewer",
        "\uff43\uff4c\uff41\uff55\uff44\uff45",  # 전각 "claude"
    ],
)
def test_automation_identities_are_rejected_by_every_entry_point(identity: str) -> None:
    assert looks_automated_identity(identity)
    assert looks_automated_reviewer(identity)
    assert not is_human_identity(identity)


@pytest.mark.parametrize(
    "identity",
    ["mindongjun", "Kim Reviewer", "홍길동", "lucia-park", "ci-park", "lee.agent", "Ci Yun"],
)
def test_plain_person_identities_are_accepted(identity: str) -> None:
    assert not looks_automated_identity(identity)
    assert is_human_identity(identity)


@pytest.mark.parametrize("identity", ["", " padded", "padded ", None, 7])
def test_empty_padded_or_non_string_identities_are_not_human(identity: object) -> None:
    assert not is_human_identity(identity)


def test_normalized_identity_folds_case_width_and_whitespace() -> None:
    assert normalized_identity("Kim  A") == normalized_identity("kim a")
    assert normalized_identity("\uff2b\uff49\uff4d A") == normalized_identity("Kim A")
    assert normalized_identity("   ") is None
    assert normalized_identity(None) is None
