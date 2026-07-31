from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kodfc.acceptance import AcceptanceDecision
from kodfc.cli import main
from kodfc.repository import DatasetCatalogService, RepositoryConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _service(repository_root: Path) -> DatasetCatalogService:
    return DatasetCatalogService(RepositoryConfig(repository_root=repository_root))


def test_repository_audit_separates_structure_and_acceptance(
    repository_root: Path,
) -> None:
    catalog_path = repository_root / "catalog" / "datasets.jsonl"
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    before = (catalog_path.read_bytes(), card_path.read_bytes())
    service = _service(repository_root)

    first = service.audit_repository().as_dict()
    second = service.audit_repository().as_dict()

    assert first == second
    assert first["read_only"] is True
    assert first["structural_status"] == {
        "dataset_count": 1,
        "linked_card_count": 1,
        "valid_card_count": 1,
        "issue_count": 0,
        "is_valid": True,
        "issues": [],
    }
    catalog = first["acceptance"]["catalog"]
    cards = first["acceptance"]["fitness_cards"]
    assert catalog["accepted_count"] == 0
    assert catalog["excluded_ids"] == ["example-korean-text"]
    assert cards["accepted_count"] == 0
    assert cards["excluded_ids"] == ["example-korean-text"]

    catalog_reasons = {reason["code"] for reason in catalog["excluded"][0]["reasons"]}
    card_reasons = {reason["code"] for reason in cards["excluded"][0]["reasons"]}
    assert catalog_reasons == {
        "CATALOG_RELEASE_STATUS",
        "CATALOG_OFFICIAL_SOURCE_REVIEW",
        "CATALOG_OWNER_APPROVAL",
    }
    assert card_reasons == {
        "CARD_REVIEW_STATUS",
        "CARD_HUMAN_REVIEW",
        "CARD_REVIEW_OWNER_APPROVAL",
    }
    assert before == (catalog_path.read_bytes(), card_path.read_bytes())


def test_repository_audit_keeps_golden_drafts_out_of_goal_counts() -> None:
    report = _service(PROJECT_ROOT).audit_repository()

    assert report.structural_status.is_valid
    assert report.catalog.as_dict()["total_count"] == 3
    assert report.catalog.as_dict()["accepted_ids"] == []
    assert report.fitness_cards.as_dict()["total_count"] == 2
    assert report.fitness_cards.as_dict()["accepted_ids"] == []
    assert {decision.item_id for decision in report.catalog.excluded} == {
        "aihub-116",
        "aihub-569",
        "aihub-71565",
    }


def test_repository_audit_cli_emits_repeatable_json(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["repository", "audit", "--repository-root", str(repository_root)]) == 0
    first_output = capsys.readouterr().out
    assert main(["repository", "audit", "--repository-root", str(repository_root)]) == 0
    second_output = capsys.readouterr().out

    assert first_output == second_output
    result = json.loads(first_output)
    assert result["policy"]["unverifiable_evidence_is_excluded"] is True
    assert result["acceptance"]["catalog"]["accepted_ids"] == []


def test_repository_audit_rejects_card_symlink_without_exposing_target(
    repository_root: Path,
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    external = repository_root.parent / f"{repository_root.name}-restricted-card.yaml"
    secret = "AUDIT-MUST-NOT-READ-THIS-SECRET"
    external.write_text(secret, encoding="utf-8")
    card_path.unlink()
    card_path.symlink_to(external)

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.as_dict(), ensure_ascii=False, sort_keys=True)
    card_decision = report.fitness_cards.excluded[0]

    assert not report.is_structurally_valid
    assert _check_status(card_decision, "CARD_REPOSITORY_INTEGRITY") == "failed"
    assert secret not in rendered
    assert str(external) not in rendered


def test_repository_audit_cli_returns_one_for_structural_issue(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card_path.unlink()

    result = main(["repository", "audit", "--repository-root", str(repository_root)])
    output = capsys.readouterr()
    payload = json.loads(output.out)

    assert result == 1
    assert output.err == ""
    assert payload["structural_status"]["is_valid"] is False
    assert payload["acceptance"]["fitness_cards"]["accepted_count"] == 0


def test_repository_audit_reports_safe_checks_from_invalid_card(
    repository_root: Path,
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["review"]["evidence"] = []
    card_path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    report = _service(repository_root).audit_repository()
    decision = report.fitness_cards.excluded[0]

    assert not report.is_structurally_valid
    assert _check_status(decision, "CARD_REPOSITORY_INTEGRITY") == "failed"
    assert _check_status(decision, "CARD_REVIEW_EVIDENCE") == "failed"


def _check_status(decision: AcceptanceDecision, code: str) -> str:
    return next(check.status for check in decision.checks if check.code == code)
