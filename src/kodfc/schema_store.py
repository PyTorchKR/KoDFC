"""배포 패키지와 소스 트리에서 JSON Schema를 읽는다."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from typing import Any, Final, cast

from kodfc.errors import KODFCError

SCHEMA_FILES: Final[dict[str, str]] = {
    "catalog": "dataset-catalog.schema.json",
    "fitness-card": "fitness-card.schema.json",
    "profile-report": "profile-report.schema.json",
    "local-input": "local-input.schema.json",
    "cpu-baseline": "cpu-baseline.schema.json",
    "pytorch-run-report": "pytorch-run-report.schema.json",
    "acceptance-record": "acceptance-record.schema.json",
    "adapter-approval-record": "adapter-approval-record.schema.json",
    "external-user-session": "external-user-session.schema.json",
    "monthly-gate-manifest": "monthly-gate-manifest.schema.json",
    "release-publication-record": "release-publication-record.schema.json",
    "remote-ci-matrix-record": "remote-ci-matrix-record.schema.json",
    "analysis-candidate-record": "analysis-candidate-record.schema.json",
}


def available_schemas() -> tuple[str, ...]:
    """사용할 수 있는 스키마 이름을 반환한다."""

    return tuple(SCHEMA_FILES)


def _source_schema_path(filename: str) -> Path:
    return Path(__file__).resolve().parents[2] / "schemas" / filename


def schema_text(name: str) -> str:
    """이름으로 스키마 원문을 읽는다."""

    try:
        filename = SCHEMA_FILES[name]
    except KeyError as error:
        choices = ", ".join(available_schemas())
        raise KODFCError(f"알 수 없는 스키마입니다: {name!r}. 사용 가능: {choices}") from error

    packaged = files("kodfc").joinpath("schemas", filename)
    if packaged.is_file():
        return packaged.read_text(encoding="utf-8")

    source_path = _source_schema_path(filename)
    if source_path.is_file():
        return source_path.read_text(encoding="utf-8")

    raise KODFCError(f"스키마 파일을 찾을 수 없습니다: {filename}")


def load_schema(name: str) -> dict[str, Any]:
    """이름으로 JSON Schema를 파싱한다."""

    raw = json.loads(schema_text(name))
    if not isinstance(raw, dict):
        raise KODFCError(f"{name!r} 스키마의 최상위 값은 객체여야 합니다.")
    return cast(dict[str, Any], raw)
