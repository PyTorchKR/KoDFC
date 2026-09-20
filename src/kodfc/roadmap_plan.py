"""v0.1 지원기간 로드맵의 월·누적 최소 수량·최종 목표를 한 곳에 모은 데이터 모듈.

CLI 선택지, monthly manifest 검증, 실행 증거 교집합과 readiness 판정이 모두 이 값을 읽는다.
일정이나 목표가 바뀌면 이 파일과 ``docs/roadmap.md``만 함께 고치면 된다. 무거운 import가
없어야 CLI 시작 시 불러올 수 있다.
"""

from __future__ import annotations

from typing import Final

ROADMAP_MONTHS: Final = (
    "2026-07",
    "2026-08",
    "2026-09",
    "2026-10",
    "2026-11",
)
FINAL_MONTH: Final = ROADMAP_MONTHS[-1]

PROFILE_TARGET_COUNT: Final = 3
LARGE_PROFILE_TARGET_COUNT: Final = 1
PYTORCH_TARGET_COUNT: Final = 2

# 월별 수량은 누적 최소값이다. remote matrix는 모든 gate의 공통 선행 조건이고,
# release record는 11월에만 추가로 요구한다.
MONTHLY_MINIMUMS: Final[dict[str, dict[str, int]]] = {
    "2026-07": {},
    "2026-08": {
        "catalogs": 30,
        "fitness_cards": 5,
        "official_provider_adapters": 1,
    },
    "2026-09": {
        "catalogs": 75,
        "fitness_cards": 10,
        "local_profiles": 2,
        "pytorch_examples": 1,
        "official_provider_adapters": 1,
    },
    "2026-10": {
        "catalogs": 90,
        "fitness_cards": 12,
        "local_profiles": 3,
        "pytorch_examples": 2,
        "official_provider_adapters": 1,
        "external_user_sessions": 1,
        "large_profiles": 1,
    },
    "2026-11": {
        "catalogs": 100,
        "fitness_cards": 12,
        "local_profiles": 3,
        "pytorch_examples": 2,
        "official_provider_adapters": 1,
        "external_user_sessions": 2,
        "large_profiles": 1,
    },
}

FINAL_TARGETS: Final[dict[str, int]] = {
    "catalogs": 100,
    "published_cards": 12,
    "final_profile_intersections": PROFILE_TARGET_COUNT,
    "cpu_execution_intersections": PYTORCH_TARGET_COUNT,
    "adapter_approvals": 1,
    "external_user_sessions": 2,
    "large_profile_executions": LARGE_PROFILE_TARGET_COUNT,
    "remote_ci_matrices": 1,
    "release_records": 1,
}
