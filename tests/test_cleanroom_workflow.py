from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml

from kodfc.catalog_links import link_card_in_catalog
from kodfc.cli import main
from kodfc.errors import KODFCError
from kodfc.validation import validate_card_file, validate_catalog_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_INPUT = PROJECT_ROOT / "examples" / "end-to-end" / "nia-aihub-catalog.synthetic.csv"
DATASET_ID = "aihub-999999930"
CARD_PATH = f"cards/aihub/{DATASET_ID}.yaml"
PROFILE_PATH = f"reports/profiles/{DATASET_ID}/profile.json"


def _prepare_clean_repository(root: Path) -> Path:
    input_root = root / "input"
    catalog_root = root / "catalog"
    (root / "cards" / "aihub").mkdir(parents=True)
    (root / "reports" / "profiles" / DATASET_ID).mkdir(parents=True)
    input_root.mkdir()
    catalog_root.mkdir()
    shutil.copyfile(SYNTHETIC_INPUT, input_root / SYNTHETIC_INPUT.name)
    shutil.copyfile(PROJECT_ROOT / "catalog" / "sources.yaml", catalog_root / "sources.yaml")
    shutil.copyfile(PROJECT_ROOT / "catalog" / "taxonomy.yaml", catalog_root / "taxonomy.yaml")
    return input_root


def test_documented_cleanroom_flow_connects_profile_and_card(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    input_root = _prepare_clean_repository(tmp_path)
    collected = tmp_path / "catalog" / "collected.jsonl"
    catalog = tmp_path / "catalog" / "datasets.jsonl"
    profile = tmp_path / PROFILE_PATH
    card = tmp_path / CARD_PATH

    assert (
        main(
            [
                "catalog",
                "collect-nia-aihub",
                str(input_root / SYNTHETIC_INPUT.name),
                "--collected-at",
                "2026-08-01",
                "--output",
                str(collected),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["catalog", "validate", str(collected)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "profile",
                SYNTHETIC_INPUT.name,
                "--allowed-root",
                str(input_root),
                "--dataset-id",
                DATASET_ID,
                "--sample-size",
                "10",
                "--output-format",
                "json",
                "--output",
                str(profile),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "catalog",
                "link-card",
                str(collected),
                "--dataset-id",
                DATASET_ID,
                "--card-path",
                CARD_PATH,
                "--output",
                str(catalog),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(
            [
                "card",
                "init",
                "--repository-root",
                str(tmp_path),
                "--dataset-id",
                DATASET_ID,
                "--reviewer",
                "external-cleanroom-user",
                "--reviewed-at",
                "2026-08-01",
                "--profile-report",
                PROFILE_PATH,
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["card", "validate", str(card)]) == 0
    capsys.readouterr()
    assert main(["repository", "status", "--repository-root", str(tmp_path)]) == 0
    status = json.loads(capsys.readouterr().out)

    card_document = yaml.safe_load(card.read_text(encoding="utf-8"))
    report_document = json.loads(profile.read_text(encoding="utf-8"))
    assert validate_catalog_file(catalog).is_valid
    assert validate_card_file(card).is_valid
    assert status["is_valid"] is True
    assert status["linked_card_count"] == 1
    assert card_document["review"]["status"] == "draft"
    assert card_document["review"]["level"] == "local_profile"
    assert card_document["data_profile"]["scope"] == "local_sample"
    linked_profile = next(
        item for item in card_document["review"]["evidence"] if item.get("uri") == PROFILE_PATH
    )
    assert linked_profile["sha256"] == hashlib.sha256(profile.read_bytes()).hexdigest()
    assert report_document["column_name_mode"] == "sha256"
    assert report_document["label_value_mode"] == "sha256"


def test_catalog_link_is_no_clobber_and_rejects_wrong_dataset_path(tmp_path: Path) -> None:
    input_root = _prepare_clean_repository(tmp_path)
    collected = tmp_path / "collected.jsonl"
    assert (
        main(
            [
                "catalog",
                "collect-nia-aihub",
                str(input_root / SYNTHETIC_INPUT.name),
                "--collected-at",
                "2026-08-01",
                "--output",
                str(collected),
            ]
        )
        == 0
    )
    output = tmp_path / "linked.jsonl"

    with pytest.raises(KODFCError, match="CATALOG_LINK_PATH_INVALID"):
        link_card_in_catalog(
            collected,
            output,
            dataset_id=DATASET_ID,
            card_path="cards/aihub/other.yaml",
        )

    link_card_in_catalog(
        collected,
        output,
        dataset_id=DATASET_ID,
        card_path=CARD_PATH,
    )
    with pytest.raises(KODFCError, match="COLLECTION_OUTPUT_EXISTS"):
        link_card_in_catalog(
            collected,
            output,
            dataset_id=DATASET_ID,
            card_path=CARD_PATH,
        )


def test_card_init_rejects_profile_symlink(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    input_root = _prepare_clean_repository(tmp_path)
    collected = tmp_path / "collected.jsonl"
    catalog = tmp_path / "catalog" / "datasets.jsonl"
    profile = tmp_path / PROFILE_PATH
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    profile.symlink_to(outside)
    assert (
        main(
            [
                "catalog",
                "collect-nia-aihub",
                str(input_root / SYNTHETIC_INPUT.name),
                "--collected-at",
                "2026-08-01",
                "--output",
                str(collected),
            ]
        )
        == 0
    )
    capsys.readouterr()
    link_card_in_catalog(
        collected,
        catalog,
        dataset_id=DATASET_ID,
        card_path=CARD_PATH,
    )

    result = main(
        [
            "card",
            "init",
            "--repository-root",
            str(tmp_path),
            "--dataset-id",
            DATASET_ID,
            "--reviewer",
            "external-cleanroom-user",
            "--profile-report",
            PROFILE_PATH,
        ]
    )

    output = capsys.readouterr()
    assert result == 2
    assert "CARD_PROFILE_INVALID" in output.err
    assert str(tmp_path) not in output.err
