"""워크벤치가 내는 오류 코드마다 에이전트용 다음 행동이 있는지 확인한다."""

from __future__ import annotations

import re
from pathlib import Path

from kodfc.mcp_contract import _NEXT_ACTIONS, _RETRYABLE_CODES

SOURCE = Path(__file__).resolve().parents[1] / "src" / "kodfc"
WORKBENCH_MODULES = (
    "analysis.py",
    "fit.py",
    "http.py",
    "jobs.py",
    "publish.py",
    "secrets.py",
    "workbench.py",
    "workspace.py",
    "providers/base.py",
    "providers/__init__.py",
    "providers/aihub.py",
    "providers/data_go_kr.py",
    "providers/huggingface.py",
    "providers/kosis.py",
)
# 오류 문구 자체가 고칠 값을 알려 주거나 서버 시작 때만 나는 코드
SELF_EXPLANATORY = {
    "INVALID_CAPABILITY",
    "INVALID_DATA_ROOT",
    "INVALID_SECRET",
    "INVALID_WAIT",
    "INVALID_REPO_ID",
    "INVALID_LICENSE",
    "INVALID_CARD_FIELD",
    "INVALID_PROFILE_OPTION",
    "INVALID_REPORT_ID",
    "INVALID_PLAN_ID",
    "NOTHING_TO_PUBLISH",
    "PUBLICATION_TOO_LARGE",
    "PUBLICATION_VISIBILITY_MISMATCH",
    "PUBLISH_DEPENDENCY_MISSING",
    "SECRETS_FILE_UNREADABLE",
    "SECRETS_FILE_UNSAFE",
    "SECRETS_FILE_INVALID",
    "SECRETS_FILE_UNWRITABLE",
    "UNSUPPORTED_FORMAT",
}


def test_every_workbench_error_code_has_a_next_action() -> None:
    pattern = re.compile(r'KODFCError\(\s*f?["\']([A-Z][A-Z0-9_]{2,63}):', re.S)
    raised: set[str] = set()
    for name in WORKBENCH_MODULES:
        raised.update(pattern.findall((SOURCE / name).read_text(encoding="utf-8")))
    assert len(raised) > 30
    missing = sorted(raised - set(_NEXT_ACTIONS) - SELF_EXPLANATORY)
    assert missing == []
    assert {"JOB_LIMIT_REACHED", "PROVIDER_UNAVAILABLE"} <= _RETRYABLE_CODES
