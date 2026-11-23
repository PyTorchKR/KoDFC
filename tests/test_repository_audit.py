from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from kodfc.catalog import load_catalog
from kodfc.cli import main
from kodfc.identities import looks_automated_identity
from kodfc.program.acceptance import AcceptanceDecision
from kodfc.repository import DatasetCatalogService, RepositoryConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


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
    assert first["acceptance_records"] == {
        "path": "acceptance/records.jsonl",
        "present": False,
        "checked_items": 0,
        "record_count": 0,
        "issue_count": 0,
        "is_valid": True,
        "issues": [],
    }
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


def test_repository_audit_accepts_only_matching_explicit_records(
    repository_root: Path,
) -> None:
    _promote_fixture(repository_root)
    acceptance_dir = repository_root / "acceptance"
    acceptance_dir.mkdir()
    shutil.copyfile(
        FIXTURES / "acceptance-records-valid.jsonl",
        acceptance_dir / "records.jsonl",
    )

    report = _service(repository_root).audit_repository()
    payload = report.as_dict()

    assert report.is_valid
    assert payload["acceptance_records"]["is_valid"] is True
    assert payload["acceptance_records"]["record_count"] == 2
    assert payload["acceptance"]["catalog"]["accepted_ids"] == ["example-korean-text"]
    assert payload["acceptance"]["fitness_cards"]["accepted_ids"] == ["example-korean-text"]


def test_repository_audit_does_not_accept_promoted_status_without_records(
    repository_root: Path,
) -> None:
    _promote_fixture(repository_root)

    report = _service(repository_root).audit_repository()
    catalog = report.catalog.excluded[0]
    card = report.fitness_cards.excluded[0]

    assert report.acceptance_records.is_valid
    assert report.catalog.as_dict()["accepted_ids"] == []
    assert report.fitness_cards.as_dict()["accepted_ids"] == []
    assert _check_status(catalog, "CATALOG_OFFICIAL_SOURCE_REVIEW") == "not_verifiable"
    assert _check_status(catalog, "CATALOG_OWNER_APPROVAL") == "not_verifiable"
    assert _check_status(card, "CARD_HUMAN_REVIEW") == "not_verifiable"
    assert _check_status(card, "CARD_REVIEW_OWNER_APPROVAL") == "not_verifiable"


@pytest.mark.parametrize(
    ("scope", "field", "value", "message"),
    [
        ("catalog", "status", "reviewed", "카탈로그 status"),
        ("catalog", "official_source_url", "https://example.com/other", "source.dataset_url"),
        ("catalog", "verified_at", "2026-07-24", "last_verified_at"),
        ("fitness_card", "status", "published", "review.status"),
        ("fitness_card", "reviewed_at", "2026-07-24", "review.reviewed_at"),
        ("fitness_card", "reviewer", "other-human", "review.reviewers"),
    ],
)
def test_repository_audit_rejects_record_value_mismatch(
    repository_root: Path,
    scope: str,
    field: str,
    value: str,
    message: str,
) -> None:
    _promote_fixture(repository_root)
    records = _load_record_fixture()
    record = next(item for item in records if item["scope"] == scope)
    record["assertions"][field] = value
    _write_records(repository_root, records)

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.acceptance_records.as_dict(), ensure_ascii=False)

    assert not report.is_valid
    assert message in rendered
    category = "catalog" if scope == "catalog" else "fitness_cards"
    assert report.as_dict()["acceptance"][category]["accepted_ids"] == []


@pytest.mark.parametrize("identity", ["codex", "review-bot", "automated-reviewer"])
def test_repository_audit_rejects_automation_as_human_evidence(
    repository_root: Path,
    identity: str,
) -> None:
    _promote_fixture(repository_root)
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["review"]["reviewers"] = [identity]
    card_path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")
    records = _load_record_fixture()
    card_record = next(item for item in records if item["scope"] == "fitness_card")
    card_record["assertions"]["reviewer"] = identity
    _write_records(repository_root, records)

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.acceptance_records.as_dict(), ensure_ascii=False)

    assert "자동화 reviewer 토큰" in rendered
    assert report.fitness_cards.as_dict()["accepted_ids"] == []


def test_repository_audit_rejects_automation_owner_and_early_approval(
    repository_root: Path,
) -> None:
    _promote_fixture(repository_root)
    records = _load_record_fixture()
    records[0]["provenance"]["owner"] = "catalog-bot"
    records[1]["provenance"]["approved_at"] = "2026-07-24T10:00:00+09:00"
    _write_records(repository_root, records)

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.acceptance_records.as_dict(), ensure_ascii=False)

    assert "owner 승인 주체" in rendered
    assert "검토·확인 날짜보다 빠를 수 없습니다" in rendered
    assert report.catalog.as_dict()["accepted_ids"] == []
    assert report.fitness_cards.as_dict()["accepted_ids"] == []


def test_repository_audit_rejects_duplicate_and_unknown_records(
    repository_root: Path,
) -> None:
    _promote_fixture(repository_root)
    records = _load_record_fixture()
    duplicate = json.loads(json.dumps(records[0]))
    unknown = json.loads(json.dumps(records[1]))
    unknown["dataset_id"] = "unknown-dataset"
    _write_records(repository_root, [*records, duplicate, unknown])

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.acceptance_records.as_dict(), ensure_ascii=False)

    assert not report.acceptance_records.is_valid
    assert "조합이 중복" in rendered
    assert "존재하지 않는 dataset_id" in rendered
    assert report.catalog.as_dict()["accepted_ids"] == []
    assert report.fitness_cards.as_dict()["accepted_ids"] == []


def test_repository_audit_rejects_invalid_record_schema_and_returns_one(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _promote_fixture(repository_root)
    records = _load_record_fixture()
    records[0]["provenance"].pop("owner")
    _write_records(repository_root, records)

    result = main(["repository", "audit", "--repository-root", str(repository_root)])
    payload = json.loads(capsys.readouterr().out)

    assert result == 1
    assert payload["structural_status"]["is_valid"] is True
    assert payload["acceptance_records"]["is_valid"] is False
    assert "스키마와 일치하지 않습니다" in payload["acceptance_records"]["issues"][0]["message"]


def test_repository_audit_rejects_record_symlink_without_reading_target(
    repository_root: Path,
) -> None:
    acceptance_dir = repository_root / "acceptance"
    acceptance_dir.mkdir()
    external = repository_root.parent / f"{repository_root.name}-private-records.jsonl"
    secret = "ACCEPTANCE-RECORD-MUST-NOT-BE-READ"
    external.write_text(secret, encoding="utf-8")
    (acceptance_dir / "records.jsonl").symlink_to(external)

    report = _service(repository_root).audit_repository()
    rendered = json.dumps(report.as_dict(), ensure_ascii=False, sort_keys=True)

    assert not report.acceptance_records.is_valid
    assert secret not in rendered
    assert str(external) not in rendered


def test_repository_audit_rejects_acceptance_record_fifo_without_writer(
    repository_root: Path,
) -> None:
    acceptance_dir = repository_root / "acceptance"
    acceptance_dir.mkdir()
    os.mkfifo(acceptance_dir / "records.jsonl")
    program = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from kodfc.program.acceptance_records import load_acceptance_records\n"
        "registry = load_acceptance_records("
        "Path(sys.argv[1]), known_dataset_ids={'example-korean-text'})\n"
        "print(json.dumps(registry.report.as_dict(), ensure_ascii=False))\n"
    )

    completed = subprocess.run(
        [sys.executable, "-c", program, str(repository_root)],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )
    payload = json.loads(completed.stdout)

    assert payload["present"] is True
    assert payload["is_valid"] is False
    assert "일반 파일이어야 합니다" in payload["issues"][0]["message"]


def test_repository_audit_card_replacement_invalidates_cli_and_fitness_acceptance(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _promote_fixture(repository_root)
    acceptance_dir = repository_root / "acceptance"
    acceptance_dir.mkdir()
    shutil.copyfile(
        FIXTURES / "acceptance-records-valid.jsonl",
        acceptance_dir / "records.jsonl",
    )
    card_parts = ("cards", "community", "example-korean-text.yaml")
    card_path = repository_root.joinpath(*card_parts)
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    original_inspector = DatasetCatalogService._inspect_audit_artifact
    replaced = False

    def replace_card_before_final_inspection(
        service: DatasetCatalogService,
        parts: tuple[str, ...],
    ) -> object:
        nonlocal replaced
        if parts == card_parts and not replaced:
            replaced = True
            replacement = dict(card)
            replacement["review"] = dict(card["review"])
            replacement["review"]["limitations"] = [
                *card["review"]["limitations"],
                "audit 도중 교체된 카드",
            ]
            replacement_path = card_path.with_suffix(".replacement.yaml")
            replacement_path.write_text(
                yaml.safe_dump(replacement, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            os.replace(replacement_path, card_path)
        return original_inspector(service, parts)

    monkeypatch.setattr(
        DatasetCatalogService,
        "_inspect_audit_artifact",
        replace_card_before_final_inspection,
    )

    result = main(["repository", "audit", "--repository-root", str(repository_root)])
    payload = json.loads(capsys.readouterr().out)

    assert replaced
    assert result == 1
    assert payload["structural_status"]["is_valid"] is True
    assert payload["acceptance_records"]["is_valid"] is True
    assert payload["artifact_snapshot_integrity"] == {
        "checked_card_count": 1,
        "issue_count": 1,
        "is_valid": False,
        "unstable_card_ids": ["example-korean-text"],
        "issues": [
            {
                "location": "example-korean-text.card_path",
                "message": "artifact 검사 중 카드 파일 스냅샷이 변경되었습니다.",
            }
        ],
    }
    fitness = payload["acceptance"]["fitness_cards"]
    assert fitness["accepted_ids"] == []
    checks = {item["code"]: item["status"] for item in fitness["excluded"][0]["checks"]}
    assert checks["CARD_REPOSITORY_INTEGRITY"] == "failed"
    assert checks["CARD_SNAPSHOT_STABILITY"] == "failed"
    assert payload["acceptance"]["profile_reports"]["total_count"] == 0
    assert payload["acceptance"]["pytorch_artifacts"]["total_count"] == 0


def test_repository_audit_keeps_golden_drafts_out_of_goal_counts() -> None:
    """실제 저장소의 현재 수량이 아니라 수량 인정 규칙 자체를 검사한다."""

    service = _service(PROJECT_ROOT)
    report = service.audit_repository()
    entries = {
        item["dataset_id"]: item
        for item in load_catalog(PROJECT_ROOT / "catalog" / "datasets.jsonl")
    }

    assert report.structural_status.is_valid
    for category in (report.catalog, report.fitness_cards):
        payload = category.as_dict()
        assert payload["accepted_count"] + payload["excluded_count"] == payload["total_count"]
        assert set(payload["accepted_ids"]).isdisjoint(payload["excluded_ids"])

    draft_ids = {dataset_id for dataset_id, item in entries.items() if item["status"] == "draft"}
    assert {"aihub-116", "aihub-569", "aihub-71565"} <= set(entries)
    assert draft_ids.isdisjoint(report.catalog.as_dict()["accepted_ids"])
    assert draft_ids <= {decision.item_id for decision in report.catalog.excluded}

    for dataset_id in report.fitness_cards.as_dict()["accepted_ids"]:
        reviewers = service.get_fitness_card(dataset_id)["review"]["reviewers"]
        assert not all(looks_automated_identity(reviewer) for reviewer in reviewers)

    for decision in report.artifacts.pytorch_artifacts.excluded:
        card = service.get_fitness_card(decision.item_id)
        if card["pytorch"]["status"] != "planned":
            continue
        checks = {check.code: check.status for check in decision.checks}
        assert checks["PYTORCH_VERIFIED_STATUS"] == "failed"
        assert checks["PYTORCH_ARTIFACT_PATH"] == "passed"
        assert checks["PYTORCH_ARTIFACT_FILE"] == "passed"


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
    assert result["policy"]["artifact_acceptance_is_final_goal_count"] is False
    assert result["artifact_snapshot_integrity"]["is_valid"] is True
    assert result["artifact_snapshot_integrity"]["unstable_card_ids"] == []
    assert result["acceptance"]["catalog"]["accepted_ids"] == []
    assert result["acceptance"]["profile_reports"]["accepted_ids"] == []
    assert result["acceptance"]["pytorch_artifacts"]["accepted_ids"] == []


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


def _promote_fixture(repository_root: Path) -> None:
    catalog_path = repository_root / "catalog" / "datasets.jsonl"
    entry = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry["status"] = "indexed"
    catalog_path.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")

    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["review"]["status"] = "in_review"
    card_path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")


def _load_record_fixture() -> list[dict[str, object]]:
    return [
        json.loads(line)
        for line in (FIXTURES / "acceptance-records-valid.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line
    ]


def _write_records(repository_root: Path, records: list[dict[str, object]]) -> None:
    acceptance_dir = repository_root / "acceptance"
    acceptance_dir.mkdir(exist_ok=True)
    content = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
    (acceptance_dir / "records.jsonl").write_text(content, encoding="utf-8")
