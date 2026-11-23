from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kodfc.program.acceptance import (
    AcceptanceCategoryReport,
    AcceptanceDecision,
    assess_catalog_entry,
    assess_fitness_card,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _check_statuses(decision: AcceptanceDecision) -> dict[str, str]:
    return {check.code: check.status for check in decision.checks}


def test_catalog_acceptance_requires_explicit_manual_evidence() -> None:
    entry = json.loads((FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8"))
    entry["status"] = "indexed"

    conservative = assess_catalog_entry(entry, repository_integrity=True)
    verified = assess_catalog_entry(
        entry,
        repository_integrity=True,
        official_source_verified=True,
        owner_approval_verified=True,
    )

    assert not conservative.accepted
    assert _check_statuses(conservative) == {
        "CATALOG_REPOSITORY_INTEGRITY": "passed",
        "CATALOG_RELEASE_STATUS": "passed",
        "CATALOG_VERIFICATION_DATE": "passed",
        "CATALOG_OFFICIAL_SOURCE_REVIEW": "not_verifiable",
        "CATALOG_OWNER_APPROVAL": "not_verifiable",
    }
    assert verified.accepted
    assert verified.reasons == ()


def test_catalog_acceptance_reports_all_machine_check_failures() -> None:
    entry = json.loads((FIXTURES / "catalog-valid.jsonl").read_text(encoding="utf-8"))
    entry["provenance"]["last_verified_at"] = None

    decision = assess_catalog_entry(entry, repository_integrity=False)

    assert _check_statuses(decision) == {
        "CATALOG_REPOSITORY_INTEGRITY": "failed",
        "CATALOG_RELEASE_STATUS": "failed",
        "CATALOG_VERIFICATION_DATE": "failed",
        "CATALOG_OFFICIAL_SOURCE_REVIEW": "not_verifiable",
        "CATALOG_OWNER_APPROVAL": "not_verifiable",
    }


def test_card_acceptance_requires_verified_human_and_owner() -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    card["review"]["status"] = "in_review"
    card["review"]["reviewers"] = ["robotics-reviewer"]

    conservative = assess_fitness_card(
        "example-korean-text",
        card,
        repository_integrity=True,
    )
    verified = assess_fitness_card(
        "example-korean-text",
        card,
        repository_integrity=True,
        human_review_verified=True,
        owner_approval_verified=True,
    )

    assert not conservative.accepted
    assert _check_statuses(conservative)["CARD_HUMAN_REVIEW"] == "not_verifiable"
    assert _check_statuses(conservative)["CARD_REVIEW_OWNER_APPROVAL"] == "not_verifiable"
    assert verified.accepted


def test_card_acceptance_rejects_automation_only_review_and_empty_limitations() -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    card["review"]["status"] = "published"
    card["review"]["reviewers"] = ["codex-assisted-draft"]
    card["review"]["evidence"] = []
    card["review"]["limitations"] = []

    decision = assess_fitness_card(
        "example-korean-text",
        card,
        repository_integrity=True,
        human_review_verified=True,
        owner_approval_verified=True,
    )

    statuses = _check_statuses(decision)
    assert statuses["CARD_REVIEW_STATUS"] == "passed"
    assert statuses["CARD_REVIEW_EVIDENCE"] == "failed"
    assert statuses["CARD_REVIEW_LIMITATIONS"] == "failed"
    assert statuses["CARD_HUMAN_REVIEW"] == "failed"
    assert "자동화 reviewer" in next(
        check.message for check in decision.checks if check.code == "CARD_HUMAN_REVIEW"
    )


def test_acceptance_category_is_sorted_and_rejects_duplicate_ids() -> None:
    first = assess_fitness_card("dataset-b", None, repository_integrity=False)
    second = assess_fitness_card("dataset-a", None, repository_integrity=False)

    report = AcceptanceCategoryReport.from_decisions([first, second])

    assert report.as_dict()["excluded_ids"] == ["dataset-a", "dataset-b"]

    with pytest.raises(ValueError, match="중복"):
        AcceptanceCategoryReport.from_decisions([first, first])
