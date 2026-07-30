from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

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
