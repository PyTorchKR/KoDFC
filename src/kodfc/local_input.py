"""사용자가 확보한 단일 로컬 파일의 출처·허용 작업·지문 계약.

다운로드나 권리 승인을 수행하지 않는다. MCP 응답으로 원천 바이트를 내보내지 않으며
호출자는 로컬 처리 권한을 별도로 확인해야 한다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path, PurePosixPath
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

from kodfc.errors import KODFCError
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object
from kodfc.profile_output import build_profile_document
from kodfc.profilers import ProfileConfig, profile_path
from kodfc.schema_store import load_schema
from kodfc.secure_io import read_repository_file
from kodfc.urls import validate_public_url

type LocalAction = Literal["profile", "cpu_baseline"]
MAX_INPUT_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class LocalInputContract:
    """출처와 버전은 사용자 선언이며 파일 내용의 동일성과 별도로 취급한다."""

    dataset_id: str
    source_id: str
    source_dataset_id: str
    source_url: str
    version: str
    relative_path: str
    sha256: str
    size_bytes: int
    permitted_actions: tuple[LocalAction, ...]
    rights_evidence_urls: tuple[str, ...]

    @classmethod
    def from_document(cls, document: object) -> LocalInputContract:
        """알 수 없는 필드와 인증정보를 포함한 URL을 거부한다."""
        validator = Draft202012Validator(load_schema("local-input"), format_checker=FormatChecker())
        if next(validator.iter_errors(document), None) is not None:
            raise KODFCError("LOCAL_INPUT_INVALID: 로컬 입력 계약의 구조가 올바르지 않습니다.")
        value = cast(dict[str, Any], document)
        source, item = value["source"], value["input"]
        path = PurePosixPath(item["path"])
        if (
            not path.parts
            or path.is_absolute()
            or str(path) != item["path"]
            or any(part in {".", ".."} for part in path.parts)
            or "\\" in item["path"]
            or any(ord(char) < 32 for char in item["path"])
        ):
            raise KODFCError("LOCAL_INPUT_INVALID: 입력은 안전한 상대경로여야 합니다.")
        try:
            _validate_evidence_url(source["dataset_url"])
            for url in value["rights_evidence_urls"]:
                _validate_evidence_url(url)
        except (KODFCError, ValueError):
            raise KODFCError("LOCAL_INPUT_INVALID: 공개 근거 URL이 올바르지 않습니다.") from None
        return cls(
            dataset_id=value["dataset_id"],
            source_id=source["id"],
            source_dataset_id=source["source_dataset_id"],
            source_url=source["dataset_url"],
            version=value["version"],
            relative_path=item["path"],
            sha256=item["sha256"],
            size_bytes=item["size_bytes"],
            permitted_actions=tuple(value["permitted_actions"]),
            rights_evidence_urls=tuple(value["rights_evidence_urls"]),
        )

    def to_document(self) -> dict[str, Any]:
        """로컬 저장용 계약을 반환한다. 경로·권리 근거의 자동 공개 허가는 아니다."""
        return {
            "schema_version": "0.1.0",
            "dataset_id": self.dataset_id,
            "source": {
                "id": self.source_id,
                "source_dataset_id": self.source_dataset_id,
                "dataset_url": self.source_url,
            },
            "version": self.version,
            "input": {
                "path": self.relative_path,
                "sha256": self.sha256,
                "size_bytes": self.size_bytes,
            },
            "permitted_actions": list(self.permitted_actions),
            "rights_evidence_urls": list(self.rights_evidence_urls),
        }


def _validate_evidence_url(url: str) -> None:
    if validate_public_url(url, field="evidence_url") != url:
        raise KODFCError("근거 URL의 앞뒤 공백은 허용하지 않습니다.")
    hostname = urlsplit(url).hostname or ""
    if hostname == "localhost" or hostname.endswith((".localhost", ".local")):
        raise KODFCError("로컬 주소는 공개 근거 URL로 사용할 수 없습니다.")
    try:
        address = ip_address(hostname)
    except ValueError:
        return
    if not address.is_global:
        raise KODFCError("비공개 IP는 공개 근거 URL로 사용할 수 없습니다.")


def load_input_contract(path: Path) -> LocalInputContract:
    """상한이 있는 로컬 JSON 계약만 읽는다. 네트워크는 사용하지 않는다."""
    _, raw, error = read_repository_file(path.parent, (path.name,), max_bytes=64 * 1024)
    if error or raw is None:
        raise KODFCError("LOCAL_INPUT_INVALID: 로컬 입력 계약을 안전하게 읽을 수 없습니다.")
    try:
        document = loads_finite_json(raw, object_pairs_hook=unique_json_object)
        ensure_document_depth(document, max_depth=12)
    except (ValueError, RecursionError):
        raise KODFCError("LOCAL_INPUT_INVALID: 로컬 입력 계약 JSON이 올바르지 않습니다.") from None
    return LocalInputContract.from_document(document)


def read_authorized_input(
    contract: LocalInputContract,
    *,
    allowed_root: Path,
    catalog_entry: Mapping[str, Any],
    action: LocalAction,
    authorized: bool,
) -> bytes:
    """고정 출처와 승인한 SHA-256에 대응하는 파일을 안전하게 읽는다.

    반환 바이트는 같은 로컬 프로세스의 recipe 전용이다. MCP·로그·공개 보고서에
    포함하지 않는다. 계약의 permitted_actions만으로 실행 권한을 부여하지 않는다.
    """
    # 직접 생성한 dataclass도 파일에서 읽은 계약과 같은 경계 검사를 받는다.
    LocalInputContract.from_document(contract.to_document())
    if authorized is not True or action not in contract.permitted_actions:
        raise KODFCError("LOCAL_INPUT_NOT_AUTHORIZED: 로컬 작업의 명시적 허용이 필요합니다.")
    source = catalog_entry.get("source", {})
    if (
        not isinstance(source, Mapping)
        or catalog_entry.get("dataset_id") != contract.dataset_id
        or source.get("id") != contract.source_id
        or source.get("source_dataset_id") != contract.source_dataset_id
        or source.get("dataset_url") != contract.source_url
    ):
        raise KODFCError("LOCAL_INPUT_SOURCE_MISMATCH: 카탈로그와 입력의 출처 식별자가 다릅니다.")
    _, raw, error = read_repository_file(
        allowed_root, PurePosixPath(contract.relative_path).parts, max_bytes=MAX_INPUT_BYTES
    )
    if error or raw is None:
        raise KODFCError("LOCAL_INPUT_UNREADABLE: 허용 루트의 단일 파일을 읽을 수 없습니다.")
    if len(raw) != contract.size_bytes or hashlib.sha256(raw).hexdigest() != contract.sha256:
        raise KODFCError("LOCAL_INPUT_CHANGED: 파일 크기 또는 SHA-256이 계약과 다릅니다.")
    return raw


def profile_authorized_input(
    contract: LocalInputContract,
    *,
    config: ProfileConfig,
    catalog_entry: Mapping[str, Any],
    authorized: bool,
) -> dict[str, Any]:
    """검증한 입력 버전만 기존 프로파일러로 분석하고 v0.1 보고서를 반환한다."""
    read_authorized_input(
        contract,
        allowed_root=config.allowed_root,
        catalog_entry=catalog_entry,
        action="profile",
        authorized=authorized,
    )
    report = profile_path(
        Path(contract.relative_path), config=config, dataset_id=contract.dataset_id
    )
    # 프로파일러가 실제 읽은 snapshot도 승인한 파일과 같아야 한다. 앞선 파일 검사와
    # 프로파일링 사이의 교체를 사후 재읽기만으로 검사하면 교체 후 복원에 취약하다.
    digest = hashlib.sha256(b"kodfc-profile-input-v1\0")
    path_bytes = contract.relative_path.encode("utf-8")
    file_digest = bytes.fromhex(contract.sha256)
    for part in (path_bytes, file_digest):
        digest.update(len(part).to_bytes(8, byteorder="big"))
        digest.update(part)
    if report.input_fingerprint != "sha256:" + digest.hexdigest():
        raise KODFCError("LOCAL_INPUT_CHANGED: 프로파일링한 파일이 승인한 버전과 다릅니다.")
    return build_profile_document(report, config=config)
