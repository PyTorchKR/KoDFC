"""Fitness Card가 참조하는 저장소 artifact 경로 규칙."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

MAX_ARTIFACT_PATH_LENGTH = 4_096
MAX_ARTIFACT_PATH_DEPTH = 16
PROFILE_SUFFIXES = frozenset({".json", ".yaml", ".yml"})
PYTORCH_SUFFIXES = {
    "dataset": frozenset({".py"}),
    "dataloader": frozenset({".py"}),
    "notebook": frozenset({".ipynb"}),
    "baseline": frozenset({".py", ".ipynb"}),
    "report": frozenset({".json", ".yaml", ".yml", ".md"}),
    "other": frozenset({".py", ".ipynb", ".json", ".yaml", ".yml", ".md", ".txt"}),
}
_PATH_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True, slots=True)
class ArtifactPathInspection:
    """파일을 열지 않고 판정한 저장소 상대경로의 의미 정보."""

    expected_root: bool
    supported_suffix: bool
    canonical_path: str | None
    parts: tuple[str, ...] | None


def inspect_artifact_path(
    value: object,
    *,
    expected_prefix: tuple[str, ...],
    supported_suffixes: frozenset[str],
) -> ArtifactPathInspection:
    """경로가 정규 POSIX 상대경로이고 지정된 dataset 하위인지 확인한다.

    이 함수는 파일 시스템을 열거나 경로를 해석하지 않는다. 따라서 카드 구조 검증과
    실제 artifact 감사가 동일한 lexical 경계를 사용할 수 있다.
    """

    if not isinstance(value, str) or not value or len(value) > MAX_ARTIFACT_PATH_LENGTH:
        return ArtifactPathInspection(False, False, None, None)
    if "\\" in value or "?" in value or "#" in value or any(ord(char) < 32 for char in value):
        return ArtifactPathInspection(False, False, None, None)

    candidate = PurePosixPath(value)
    parts = candidate.parts
    generic_safe = (
        not candidate.is_absolute()
        and candidate.as_posix() == value
        and 1 <= len(parts) <= MAX_ARTIFACT_PATH_DEPTH
        and all(part not in {"", ".", ".."} and _PATH_COMPONENT.fullmatch(part) for part in parts)
    )
    if not generic_safe:
        return ArtifactPathInspection(False, False, None, None)

    canonical_path = candidate.as_posix()
    expected_root = (
        len(parts) > len(expected_prefix) and parts[: len(expected_prefix)] == expected_prefix
    )
    return ArtifactPathInspection(
        expected_root=expected_root,
        supported_suffix=candidate.suffix.casefold() in supported_suffixes,
        canonical_path=canonical_path,
        parts=tuple(parts) if expected_root else None,
    )
