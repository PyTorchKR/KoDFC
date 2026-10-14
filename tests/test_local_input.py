"""로컬 입력 계약의 권한·출처·파일 경계와 프로파일링 중 교체를 검증한다."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kodfc.errors import KODFCError
from kodfc.local_input import (
    LocalInputContract,
    load_input_contract,
    profile_authorized_input,
    read_authorized_input,
)
from kodfc.profilers import ProfileConfig

FIXTURES = Path(__file__).parent / "fixtures/local-input"


def sample(tmp_path: Path) -> tuple[LocalInputContract, dict[str, Any]]:
    data = (FIXTURES / "input.synthetic.csv").read_bytes()
    (tmp_path / "input.synthetic.csv").write_bytes(data)
    contract = load_input_contract(FIXTURES / "contract.synthetic.json")
    return contract, {"dataset_id": contract.dataset_id, "source": contract.to_document()["source"]}


def test_fixture_contract_and_private_profile(tmp_path: Path) -> None:
    contract, entry = sample(tmp_path)
    raw = read_authorized_input(
        contract, allowed_root=tmp_path, catalog_entry=entry, action="profile", authorized=True
    )
    assert hashlib.sha256(raw).hexdigest() == contract.sha256
    report = profile_authorized_input(
        contract,
        config=ProfileConfig(allowed_root=tmp_path, label_column="label"),
        catalog_entry=entry,
        authorized=True,
    )
    assert report["record_count"] == 3
    assert report["dataset_id"] == contract.dataset_id
    assert report["label_value_mode"] == "sha256"
    assert "비공개라벨" not in json.dumps(report, ensure_ascii=False)
    assert report["reproduction_command"].startswith("kodfc profile")


@pytest.mark.parametrize("authorized", [False, 1, "true"])
def test_permission_is_separate_from_contract(tmp_path: Path, authorized: Any) -> None:
    contract, entry = sample(tmp_path)
    with pytest.raises(KODFCError, match="NOT_AUTHORIZED"):
        read_authorized_input(
            contract,
            allowed_root=tmp_path,
            catalog_entry=entry,
            action="profile",
            authorized=authorized,
        )
    with pytest.raises(KODFCError, match="NOT_AUTHORIZED"):
        read_authorized_input(
            contract,
            allowed_root=tmp_path,
            catalog_entry=entry,
            action="cpu_baseline",
            authorized=True,
        )


@pytest.mark.parametrize("field", ["id", "source_dataset_id", "dataset_url"])
def test_source_identity_must_match(tmp_path: Path, field: str) -> None:
    contract, entry = sample(tmp_path)
    entry["source"][field] = "different"
    with pytest.raises(KODFCError, match="SOURCE_MISMATCH"):
        read_authorized_input(
            contract, allowed_root=tmp_path, catalog_entry=entry, action="profile", authorized=True
        )


@pytest.mark.parametrize(
    "path", ["../input.csv", "/tmp/input.csv", "x/../input.csv", "x//y.csv", ".", "x\\y", "x\ny"]
)
def test_unsafe_paths_are_rejected(tmp_path: Path, path: str) -> None:
    contract, entry = sample(tmp_path)
    with pytest.raises(KODFCError, match="INVALID"):
        read_authorized_input(
            replace(contract, relative_path=path),
            allowed_root=tmp_path,
            catalog_entry=entry,
            action="profile",
            authorized=True,
        )


@pytest.mark.parametrize("mode", ["symlink", "hardlink", "parent_symlink", "changed", "missing"])
def test_file_identity_and_links(tmp_path: Path, mode: str) -> None:
    contract, entry = sample(tmp_path)
    path = tmp_path / contract.relative_path
    if mode == "symlink":
        path.rename(tmp_path / "original")
        path.symlink_to(tmp_path / "original")
    elif mode == "hardlink":
        (tmp_path / "alias").hardlink_to(path)
    elif mode == "parent_symlink":
        (tmp_path / "alias").symlink_to(tmp_path, target_is_directory=True)
        contract = replace(contract, relative_path="alias/" + contract.relative_path)
    elif mode == "changed":
        path.write_text("changed")
    else:
        path.unlink()
    with pytest.raises(KODFCError, match=r"UNREADABLE|CHANGED"):
        read_authorized_input(
            contract, allowed_root=tmp_path, catalog_entry=entry, action="profile", authorized=True
        )


def test_profile_checks_the_actual_read_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import kodfc.local_input as module

    contract, entry = sample(tmp_path)
    original = module.profile_path

    def swapped(*args: Any, **kwargs: Any) -> Any:
        path = tmp_path / contract.relative_path
        data = path.read_bytes()
        path.write_text("text,label\nchanged,secret\n")
        result = original(*args, **kwargs)
        path.write_bytes(data)
        return result

    monkeypatch.setattr(module, "profile_path", swapped)
    with pytest.raises(KODFCError, match="LOCAL_INPUT_CHANGED"):
        profile_authorized_input(
            contract,
            config=ProfileConfig(allowed_root=tmp_path),
            catalog_entry=entry,
            authorized=True,
        )


def test_contract_rejects_duplicate_keys_unknown_fields_and_private_urls(tmp_path: Path) -> None:
    path = tmp_path / "contract.json"
    path.write_text('{"schema_version":"0.1.0","schema_version":"0.1.0"}')
    with pytest.raises(KODFCError, match="INVALID"):
        load_input_contract(path)
    contract, _ = sample(tmp_path)
    document = contract.to_document()
    document["authorize"] = True
    with pytest.raises(KODFCError, match="INVALID"):
        LocalInputContract.from_document(document)
    for url in ("http://localhost/data", "https://example.com/data?api_key=secret"):
        with pytest.raises(KODFCError, match="INVALID"):
            LocalInputContract.from_document(
                {**contract.to_document(), "rights_evidence_urls": [url]}
            )
