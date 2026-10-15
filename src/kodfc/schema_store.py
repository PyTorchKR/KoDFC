"""배포 패키지와 소스 트리에서 버전별 JSON Schema를 읽는다.

버전 정책(docs/schema-versioning.md):

- 스키마마다 독립적인 ``schema_version``(semver)을 갖고, 버전마다 별도 파일과 ``$id``를 쓴다.
- 배포한 버전 파일은 바꾸지 않는다. 호환되지 않는 변경은 새 버전 파일로만 추가한다.
- 문서는 자신의 ``schema_version``에 맞는 스키마로 검증한다. 이름만 주면 최신 버전이다.
"""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from typing import Any, Final, cast

from kodfc.errors import KODFCError

SCHEMA_VERSIONS: Final[dict[str, dict[str, str]]] = {
    "catalog": {
        "0.1.0": "dataset-catalog.schema.json",
        "0.2.0": "dataset-catalog-0.2.schema.json",
    },
    "fitness-card": {
        "0.1.0": "fitness-card.schema.json",
        "0.2.0": "fitness-card-0.2.schema.json",
    },
    "profile-report": {"0.1.0": "profile-report.schema.json"},
    "local-input": {"0.1.0": "local-input.schema.json"},
    "cpu-baseline": {"0.1.0": "cpu-baseline.schema.json"},
    "pytorch-run-report": {"0.1.0": "pytorch-run-report.schema.json"},
    "acceptance-record": {"0.1.0": "acceptance-record.schema.json"},
    "adapter-approval-record": {"0.1.0": "adapter-approval-record.schema.json"},
    "external-user-session": {"0.1.0": "external-user-session.schema.json"},
    "monthly-gate-manifest": {"0.1.0": "monthly-gate-manifest.schema.json"},
    "release-publication-record": {"0.1.0": "release-publication-record.schema.json"},
    "remote-ci-matrix-record": {"0.1.0": "remote-ci-matrix-record.schema.json"},
    "analysis-candidate-record": {"0.1.0": "analysis-candidate-record.schema.json"},
}


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def schema_versions(name: str) -> tuple[str, ...]:
    """이름의 지원 버전을 오래된 순서로 반환한다."""

    try:
        versions = SCHEMA_VERSIONS[name]
    except KeyError as error:
        choices = ", ".join(available_schemas())
        raise KODFCError(
            f"SCHEMA_NOT_FOUND: 알 수 없는 스키마입니다: {name!r}. 사용 가능: {choices}"
        ) from error
    return tuple(sorted(versions, key=_version_key))


def latest_schema_version(name: str) -> str:
    """이름의 최신 지원 버전."""

    return schema_versions(name)[-1]


# 이름별 최신 버전 파일. 이전 코드와 문서가 참조하는 등록부 이름을 유지한다.
SCHEMA_FILES: Final[dict[str, str]] = {
    name: versions[max(versions, key=_version_key)] for name, versions in SCHEMA_VERSIONS.items()
}


def available_schemas() -> tuple[str, ...]:
    """사용할 수 있는 스키마 이름을 반환한다."""

    return tuple(SCHEMA_VERSIONS)


def _source_schema_path(filename: str) -> Path:
    return Path(__file__).resolve().parents[2] / "schemas" / filename


def schema_text(name: str, version: str | None = None) -> str:
    """이름과 버전으로 스키마 원문을 읽는다. 버전을 생략하면 최신 버전이다."""

    supported = schema_versions(name)
    resolved = version or supported[-1]
    if resolved not in supported:
        raise KODFCError(
            f"SCHEMA_VERSION_UNSUPPORTED: {name} 스키마는 {', '.join(supported)} 버전만 "
            f"지원합니다: {resolved!r}"
        )
    filename = SCHEMA_VERSIONS[name][resolved]

    packaged = files("kodfc").joinpath("schemas", filename)
    if packaged.is_file():
        return packaged.read_text(encoding="utf-8")

    source_path = _source_schema_path(filename)
    if source_path.is_file():
        return source_path.read_text(encoding="utf-8")

    raise KODFCError(f"스키마 파일을 찾을 수 없습니다: {filename}")


def load_schema(name: str, version: str | None = None) -> dict[str, Any]:
    """이름과 버전으로 JSON Schema를 파싱한다. 버전을 생략하면 최신 버전이다."""

    raw = json.loads(schema_text(name, version))
    if not isinstance(raw, dict):
        raise KODFCError(f"{name!r} 스키마의 최상위 값은 객체여야 합니다.")
    return cast(dict[str, Any], raw)


def document_schema_version(name: str, document: object) -> str | None:
    """문서가 선언한 지원 버전. 선언이 없거나 지원하지 않으면 ``None``."""

    if not isinstance(document, dict):
        return None
    declared = document.get("schema_version")
    return declared if isinstance(declared, str) and declared in schema_versions(name) else None
