from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import pytest

import kodfc.card_template as card_template_module
from kodfc.card_template import (
    create_card_draft,
    default_card_path,
    write_card_draft,
)
from kodfc.errors import KODFCError
from kodfc.validation import validate_card_file

FIXTURES = Path(__file__).parent / "fixtures"


def _entry() -> dict[str, object]:
    return json.loads((FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8"))


def test_generated_card_draft_is_valid(tmp_path: Path) -> None:
    draft = create_card_draft(
        _entry(),
        reviewer="contributor",
        reviewed_at=date(2026, 7, 30),
    )
    path = tmp_path / "draft.yaml"

    write_card_draft(path, draft)

    assert validate_card_file(path).is_valid
    assert draft["review"]["status"] == "draft"
    assert draft["review"]["level"] == "metadata"
    assert draft["data_profile"]["scope"] == "metadata_only"
    assert draft["pytorch"]["status"] == "not_assessed"


def test_generated_card_keeps_catalog_metadata_as_declared_observations() -> None:
    draft = create_card_draft(
        _entry(),
        reviewer="contributor",
        reviewed_at=date(2026, 7, 30),
    )

    observations = draft["data_profile"]["observations"]
    assert {item["name"] for item in observations} == {
        "declared_published_year",
        "declared_sample_count",
        "declared_size_bytes",
    }
    assert all(item["method"] == "카탈로그 메타데이터 기재값" for item in observations)


def test_default_card_path_uses_catalog_link(repository_root: Path) -> None:
    target = default_card_path(repository_root, _entry())

    assert (
        target == (repository_root / "cards" / "community" / "example-korean-text.yaml").resolve()
    )


def test_write_card_draft_refuses_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "existing.yaml"
    path.write_text("existing", encoding="utf-8")
    draft = create_card_draft(
        _entry(),
        reviewer="contributor",
        reviewed_at=date(2026, 7, 30),
    )

    with pytest.raises(KODFCError, match="CARD_EXISTS"):
        write_card_draft(path, draft)

    assert path.read_text(encoding="utf-8") == "existing"


def test_force_write_keeps_existing_card_when_draft_is_invalid(tmp_path: Path) -> None:
    path = tmp_path / "existing.yaml"
    path.write_text("existing", encoding="utf-8")
    draft = create_card_draft(
        _entry(),
        reviewer="contributor",
        reviewed_at=date(2026, 7, 30),
    )
    draft["schema_version"] = "invalid"

    with pytest.raises(KODFCError, match="CARD_DRAFT_INVALID"):
        write_card_draft(path, draft, force=True)

    assert path.read_text(encoding="utf-8") == "existing"


def test_default_card_path_rejects_traversal(repository_root: Path) -> None:
    entry = _entry()
    entry["card_path"] = "cards/../outside.yaml"

    with pytest.raises(KODFCError, match="CARD_PATH_INVALID"):
        default_card_path(repository_root, entry)


def test_default_card_path_rejects_missing_parent(repository_root: Path) -> None:
    entry = _entry()
    entry["card_path"] = "cards/not-created/example.yaml"

    with pytest.raises(KODFCError, match="CARD_PATH_INVALID"):
        default_card_path(repository_root, entry)


@pytest.mark.parametrize("unsafe_kind", ["fifo", "hardlink"])
def test_profile_reader_rejects_non_regular_or_multi_link_leaf_without_blocking(
    tmp_path: Path,
    unsafe_kind: str,
) -> None:
    relative = ("reports", "profiles", "example-korean-text", "profile.json")
    target = tmp_path.joinpath(*relative)
    target.parent.mkdir(parents=True)
    if unsafe_kind == "fifo":
        os.mkfifo(target)
    else:
        source = tmp_path / "source.json"
        source.write_text("{}", encoding="utf-8")
        os.link(source, target)

    with pytest.raises(KODFCError, match="CARD_PROFILE_INVALID"):
        card_template_module._read_repository_text(tmp_path, relative, max_bytes=1024)


@pytest.mark.parametrize("race_kind", ["leaf", "directory", "root"])
def test_profile_reader_rejects_path_replacement_races(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    race_kind: str,
) -> None:
    repository_root = tmp_path / "repository"
    relative = ("reports", "profiles", "example-korean-text", "profile.json")
    target = repository_root.joinpath(*relative)
    target.parent.mkdir(parents=True)
    target.write_text('{"stable":true}', encoding="utf-8")
    original_read = card_template_module.os.read
    swapped = False

    def replace_after_read(file_descriptor: int, count: int) -> bytes:
        nonlocal swapped
        payload = original_read(file_descriptor, count)
        if swapped:
            return payload
        swapped = True
        if race_kind == "leaf":
            moved = target.with_name("old-profile.json")
            target.rename(moved)
            target.write_text('{"replacement":true}', encoding="utf-8")
        elif race_kind == "directory":
            directory = target.parent
            moved = directory.with_name("old-example-korean-text")
            directory.rename(moved)
            directory.mkdir()
            (directory / target.name).write_text('{"replacement":true}', encoding="utf-8")
        else:
            moved = repository_root.with_name("old-repository")
            repository_root.rename(moved)
            replacement = repository_root.joinpath(*relative)
            replacement.parent.mkdir(parents=True)
            replacement.write_text('{"replacement":true}', encoding="utf-8")
        return payload

    monkeypatch.setattr(card_template_module.os, "read", replace_after_read)

    with pytest.raises(KODFCError, match="CARD_PROFILE_INVALID"):
        card_template_module._read_repository_text(repository_root, relative, max_bytes=1024)
