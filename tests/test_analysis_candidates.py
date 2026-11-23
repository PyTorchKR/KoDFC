from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from kodfc.cli import main
from kodfc.program.analysis_candidates import (
    ANALYSIS_CANDIDATE_PATH,
    AnalysisCandidateReport,
    validate_analysis_candidates,
)
from kodfc.schema_store import available_schemas

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRIMARY_ID = "example-approval-text"
FALLBACK_ID = "example-korean-text"


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=KODFC Test",
            "-c",
            "user.email=kodfc-test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            *arguments,
        ],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


@pytest.fixture
def candidate_root(repository_root: Path) -> tuple[Path, str]:
    """승인형 분석 후보와 공개 대체 후보가 있는 임시 저장소와 그 catalog commit."""

    catalog = repository_root / "catalog" / "datasets.jsonl"
    fallback = json.loads(catalog.read_text(encoding="utf-8").splitlines()[0])
    primary = copy.deepcopy(fallback)
    primary["dataset_id"] = PRIMARY_ID
    primary["card_path"] = None
    primary["access"]["type"] = "approval_required"
    primary["access"]["sample_available"] = None
    primary["access"]["public_sample_url"] = None
    catalog.write_text(
        "".join(f"{json.dumps(entry, ensure_ascii=False)}\n" for entry in (fallback, primary)),
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "--quiet", str(repository_root)], check=True)
    _git(repository_root, "add", ".")
    _git(repository_root, "commit", "--quiet", "-m", "test: catalog source")
    return repository_root, _git(repository_root, "rev-parse", "HEAD")


def _record(commit_sha: str, **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": "0.1.0",
        "candidate_id": "candidate-2026-09-approval-text",
        "target_gate": "2026-09",
        "dataset_id": PRIMARY_ID,
        "fallback_dataset_id": FALLBACK_ID,
        "catalog_commit_sha": commit_sha,
        "access_review": {
            "checked_on": "2026-08-20",
            "access_type": "approval_required",
            "conditions_url": "https://data.kodfc-test.kr/datasets/approval-text/terms",
            "local_access": "application_submitted",
            "summary": "공식 상세 페이지의 신청·승인 절차를 확인했습니다.",
        },
        "fallback_review": {
            "checked_on": "2026-08-20",
            "access_type": "open",
            "conditions_url": "https://data.kodfc-test.kr/datasets/korean-text/terms",
            "summary": "로그인 없이 받을 수 있는 공개 데이터입니다.",
        },
        "review": {
            "reviewer": "kim-reviewer",
            "owner": "lee-owner",
            "reviewed_at": "2026-08-21T10:00:00+09:00",
            "pull_request_url": "https://github.com/pytorchkr/KoDFC/pull/12",
        },
    }
    for dotted, value in overrides.items():
        target = record
        *parents, leaf = dotted.split("__")
        for parent in parents:
            target = target[parent]
        target[leaf] = value
    return record


def _write(root: Path, records: list[dict[str, Any]]) -> None:
    target = root / ANALYSIS_CANDIDATE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(f"{json.dumps(record, ensure_ascii=False)}\n" for record in records),
        encoding="utf-8",
    )


def _messages(report: AnalysisCandidateReport) -> str:
    return " ".join(issue.message for issue in report.ledger.issues)


def test_schema_is_bundled() -> None:
    assert "analysis-candidate-record" in available_schemas()


def test_missing_ledger_is_valid_zero_and_not_ready(candidate_root: tuple[Path, str]) -> None:
    root, _ = candidate_root

    report = validate_analysis_candidates(root)

    assert report.is_valid
    assert not report.is_ready
    ledger = report.as_dict()["ledger"]
    assert isinstance(ledger, dict)
    assert ledger["present"] is False
    assert report.as_dict()["remaining_count"] == 2


def test_real_repository_ledger_is_valid() -> None:
    report = validate_analysis_candidates(PROJECT_ROOT)

    assert report.is_valid
    assert len(report.accepted_dataset_ids) == report.as_dict()["accepted_count"]


def test_valid_record_is_accepted_but_one_candidate_is_not_ready(
    candidate_root: tuple[Path, str],
) -> None:
    root, commit_sha = candidate_root
    _write(root, [_record(commit_sha)])

    report = validate_analysis_candidates(root)

    assert report.is_valid, _messages(report)
    assert report.accepted_candidate_ids == ("candidate-2026-09-approval-text",)
    assert report.accepted_dataset_ids == (PRIMARY_ID,)
    assert not report.is_ready


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"dataset_id": "not-in-catalog"}, "현재 카탈로그에 없는"),
        ({"fallback_dataset_id": PRIMARY_ID}, "다른 데이터셋"),
        ({"access_review__access_type": "open"}, "access.type과 일치하지"),
        ({"target_gate": "2027-01"}, "월별 gate"),
        ({"catalog_commit_sha": "f" * 40}, "로컬 Git commit"),
        ({"review__reviewer": "codex-assisted-draft"}, "자동화 식별자"),
        ({"review__owner": "github-actions"}, "자동화 식별자"),
        (
            {"review__pull_request_url": "https://github.com/pytorchkr/KoDFC/issues/3"},
            "pull request",
        ),
        ({"review__reviewed_at": "2026-08-19T23:00:00+09:00"}, "checked_on보다 빠를 수"),
        (
            {"access_review__conditions_url": "https://user:secret@data.kodfc-test.kr/terms"},
            "URL",
        ),
    ],
)
def test_invalid_records_are_rejected_with_a_reason(
    candidate_root: tuple[Path, str],
    overrides: dict[str, Any],
    expected: str,
) -> None:
    root, commit_sha = candidate_root
    _write(root, [_record(commit_sha, **overrides)])

    report = validate_analysis_candidates(root)

    assert not report.is_valid
    assert expected in _messages(report)
    assert report.accepted_candidate_ids == ()


def test_fallback_must_be_obtainable_without_approval(candidate_root: tuple[Path, str]) -> None:
    root, commit_sha = candidate_root
    swapped = _record(
        commit_sha,
        dataset_id=FALLBACK_ID,
        fallback_dataset_id=PRIMARY_ID,
        access_review__access_type="open",
        fallback_review__access_type="approval_required",
    )
    _write(root, [swapped])

    report = validate_analysis_candidates(root)

    assert not report.is_valid
    assert "공개 대체 후보" in _messages(report)


def test_same_dataset_and_gate_is_not_counted_twice(candidate_root: tuple[Path, str]) -> None:
    root, commit_sha = candidate_root
    _write(
        root,
        [_record(commit_sha), _record(commit_sha, candidate_id="candidate-2026-09-copy")],
    )

    report = validate_analysis_candidates(root)

    assert not report.is_valid
    assert report.accepted_dataset_ids == ()


def test_schema_rejects_unknown_fields(candidate_root: tuple[Path, str]) -> None:
    root, commit_sha = candidate_root
    _write(root, [_record(commit_sha, inferred_license="CC-BY")])

    assert not validate_analysis_candidates(root).is_valid


def test_cli_prints_report_and_uses_validity_as_exit_code(
    candidate_root: tuple[Path, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, commit_sha = candidate_root

    assert main(["evidence", "candidates", "--repository-root", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["accepted_count"] == 0

    _write(root, [_record(commit_sha, dataset_id="not-in-catalog")])
    assert main(["evidence", "candidates", "--repository-root", str(root)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["is_valid"] is False
    assert str(root) not in json.dumps(payload, ensure_ascii=False)
