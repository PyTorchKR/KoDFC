from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

import kodfc.program_evidence as evidence_module
from kodfc.program_evidence import (
    ADAPTER_APPROVAL_PATH,
    EXTERNAL_SESSION_PATH,
    MAX_EVIDENCE_FILE_BYTES,
    MONTHLY_GATE_PATH,
    validate_program_evidence,
)


def _write_jsonl(root: Path, relative_path: str, records: list[dict[str, Any]]) -> Path:
    target = root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(f"{json.dumps(record, ensure_ascii=False)}\n" for record in records),
        encoding="utf-8",
    )
    return target


def _prepare_adapter_artifacts(root: Path) -> tuple[str, str, str, str]:
    fixture_path = "tests/fixtures/provider/catalog.synthetic.csv"
    implementation_path = "src/kodfc/collectors/provider_adapter.py"
    fixture = root / fixture_path
    implementation = root / implementation_path
    fixture.parent.mkdir(parents=True)
    implementation.parent.mkdir(parents=True)
    fixture.write_text("id,name\nsynthetic-1,합성 데이터\n", encoding="utf-8")
    implementation.write_text("def normalize() -> None:\n    return None\n", encoding="utf-8")
    return (
        fixture_path,
        hashlib.sha256(fixture.read_bytes()).hexdigest(),
        implementation_path,
        hashlib.sha256(implementation.read_bytes()).hexdigest(),
    )


def _adapter_record(root: Path) -> dict[str, Any]:
    fixture_path, fixture_sha, implementation_path, implementation_sha = _prepare_adapter_artifacts(
        root
    )
    return {
        "$schema": "../../../schemas/adapter-approval-record.schema.json",
        "schema_version": "0.1.0",
        "adapter_id": "nia-provider-catalog",
        "provider": {"id": "nia", "name": "합성 제공처"},
        "official_source_url": "https://data.example.org/catalog",
        "snapshot": {"name": "synthetic-snapshot-20260731", "date": "2026-07-31"},
        "fixture": {"path": fixture_path, "sha256": fixture_sha},
        "implementation": {"path": implementation_path, "sha256": implementation_sha},
        "verified_at": "2026-08-01T09:00:00+09:00",
        "review": {
            "reviewer": "reviewer-alice",
            "owner": "owner-bob",
            "pull_request_url": "https://github.com/example/kodfc/pull/101",
        },
    }


def _session_record(root: Path) -> dict[str, Any]:
    tutorial = root / "docs" / "end-to-end-tutorial.md"
    fixture = root / "examples" / "end-to-end" / "catalog.synthetic.csv"
    tutorial.parent.mkdir(parents=True, exist_ok=True)
    fixture.parent.mkdir(parents=True, exist_ok=True)
    tutorial.write_text("# 클린룸 튜토리얼\n", encoding="utf-8")
    fixture.write_text("구축년도,데이터명\n2026,합성 예제\n", encoding="utf-8")
    return {
        "$schema": "../../../schemas/external-user-session.schema.json",
        "schema_version": "0.1.0",
        "session_id": "external-session-001",
        "session_date": "2026-08-01",
        "commit_sha": "a" * 40,
        "participant": {
            "identity": "external-carol",
            "role": "ML engineer",
            "relationship": "external_to_maintainers",
        },
        "scenario": {
            "kind": "clean_room",
            "description": "빈 환경에서 설치와 조회 흐름을 검증",
            "tasks": ["wheel 설치", "카탈로그 조회"],
        },
        "workflow": {
            "tutorial": {
                "path": "docs/end-to-end-tutorial.md",
                "sha256": hashlib.sha256(tutorial.read_bytes()).hexdigest(),
            },
            "dataset_id": "aihub-999999930",
            "input": {
                "path": "examples/end-to-end/catalog.synthetic.csv",
                "sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
                "classification": "synthetic_public_fixture",
            },
            "outputs": {
                "catalog": {
                    "path": "catalog/datasets.jsonl",
                    "sha256": "b" * 64,
                },
                "profile_report": {
                    "path": "reports/profiles/aihub-999999930/profile.json",
                    "sha256": "c" * 64,
                },
                "fitness_card": {
                    "path": "cards/aihub/aihub-999999930.yaml",
                    "sha256": "d" * 64,
                },
            },
        },
        "environment": {
            "operating_system": "Ubuntu 24.04",
            "architecture": "x86_64",
            "python_version": "3.12.4",
            "install_method": "새 가상환경에 wheel 설치",
            "clean_checkout": True,
        },
        "commands": [
            {
                "operation": "catalog_collect",
                "command": (
                    "kodfc catalog collect-nia-aihub input.csv --collected-at 2026-08-01 "
                    "--output collected.jsonl"
                ),
                "status": "passed",
                "exit_code": 0,
                "summary": "합성 공식 형식 메타데이터 수집",
            },
            {
                "operation": "catalog_validate",
                "command": "kodfc catalog validate collected.jsonl",
                "status": "passed",
                "exit_code": 0,
                "summary": "수집 카탈로그 검증",
            },
            {
                "operation": "profile",
                "command": (
                    "kodfc profile input.csv --allowed-root inputs --dataset-id aihub-999999930 "
                    "--output-format json --output "
                    "reports/profiles/aihub-999999930/profile.json"
                ),
                "status": "passed",
                "exit_code": 0,
                "summary": "비공개 기본값 profile 생성",
            },
            {
                "operation": "catalog_link_card",
                "command": (
                    "kodfc catalog link-card collected.jsonl --dataset-id aihub-999999930 "
                    "--card-path cards/aihub/aihub-999999930.yaml --output catalog.jsonl"
                ),
                "status": "passed",
                "exit_code": 0,
                "summary": "카탈로그에 카드 경로 연결",
            },
            {
                "operation": "card_init",
                "command": (
                    "kodfc card init --repository-root cleanroom --dataset-id aihub-999999930 "
                    "--reviewer external-carol "
                    "--profile-report reports/profiles/aihub-999999930/profile.json"
                ),
                "status": "passed",
                "exit_code": 0,
                "summary": "profile을 연결한 카드 초안 생성",
            },
            {
                "operation": "card_validate",
                "command": "kodfc card validate cards/aihub/aihub-999999930.yaml",
                "status": "passed",
                "exit_code": 0,
                "summary": "연결 카드 검증",
            },
        ],
        "findings": [
            {
                "id": "finding-doc-001",
                "summary": "설치 설명 확인",
                "disposition": "resolved",
                "disposition_notes": "검토 PR에서 설명 보완",
                "evidence_url": "https://github.com/example/kodfc/issues/7",
            }
        ],
        "review": {
            "reviewer": "reviewer-alice",
            "owner": "owner-bob",
            "reviewed_at": "2026-08-01T18:00:00+09:00",
            "evidence_url": "https://github.com/example/kodfc/pull/102",
        },
    }


def _gate_record(month: str = "2026-08") -> dict[str, Any]:
    return {
        "$schema": "../../../schemas/monthly-gate-manifest.schema.json",
        "schema_version": "0.1.0",
        "month": month,
        "commit_sha": "b" * 40,
        "repository_state": "clean",
        "owners": {
            "catalog": "catalog-alice",
            "fitness_cards": "cards-bob",
            "local_profiles": "profiles-carol",
            "pytorch": "pytorch-dan",
            "provider_adapters": "adapters-eun",
            "external_validation": "validation-frank",
            "release": "release-grace",
        },
        "commands": [
            {
                "command": "uv run pytest",
                "status": "passed",
                "exit_code": 0,
                "summary": "전체 테스트 통과",
                "evidence_url": "https://github.com/example/kodfc/actions/runs/1",
            }
        ],
        "evidence_urls": {
            "ci": "https://github.com/example/kodfc/actions/runs/1",
            "release": "https://github.com/example/kodfc/releases/tag/v0.1.0-rc1",
            "review": "https://github.com/example/kodfc/pull/103",
        },
        "accepted_counts": {
            "catalogs": 30,
            "fitness_cards": 5,
            "local_profiles": 0,
            "pytorch_examples": 0,
            "official_provider_adapters": 1,
            "external_user_sessions": 1,
        },
        "omissions": [],
        "follow_ups": [
            {
                "owner_role": "local_profiles",
                "action": "승인된 로컬 데이터로 프로파일 증거 생성",
                "due_date": "2026-08-31",
            }
        ],
    }


@pytest.fixture
def complete_evidence_root(tmp_path: Path) -> Iterator[Path]:
    adapter = _adapter_record(tmp_path)
    session = _session_record(tmp_path)
    july = _gate_record("2026-07")
    july["accepted_counts"]["catalogs"] = 3
    july["accepted_counts"]["fitness_cards"] = 2
    august = _gate_record("2026-08")
    _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [adapter])
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session])
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [august, july])
    yield tmp_path


def test_missing_fixed_evidence_files_are_valid_zero_counts(tmp_path: Path) -> None:
    report = validate_program_evidence(tmp_path)

    assert report.is_valid
    assert report.latest_gate_month is None
    assert report.as_dict()["accepted_counts"] == {
        "official_provider_adapters": 0,
        "external_user_sessions": 0,
        "monthly_gates": 0,
        "published_releases": 0,
    }
    assert not report.release_publications.is_ready


def test_complete_records_validate_artifact_hashes_and_counts(
    complete_evidence_root: Path,
) -> None:
    report = validate_program_evidence(complete_evidence_root)

    assert report.is_valid
    assert report.latest_gate_month == "2026-08"
    assert report.adapter_approvals.accepted_count == 1
    assert report.external_user_sessions.accepted_count == 1
    assert report.monthly_gates.accepted_count == 2
    assert report.latest_gate_accepted_counts is not None
    assert report.latest_gate_accepted_counts["catalogs"] == 30


def test_adapter_and_session_id_changes_do_not_duplicate_semantic_evidence(
    tmp_path: Path,
) -> None:
    adapter = _adapter_record(tmp_path)
    adapter_clone = deepcopy(adapter)
    adapter_clone["adapter_id"] = "nia-provider-catalog-copy"
    session = _session_record(tmp_path)
    session_clone = deepcopy(session)
    session_clone["session_id"] = "external-session-002"
    session_clone["participant"]["identity"] = "EXTERNAL-CAROL"
    _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [adapter, adapter_clone])
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session, session_clone])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert report.adapter_approvals.accepted_count == 0
    assert report.external_user_sessions.accepted_count == 0
    assert any("ID 변경" in issue.message for issue in report.adapter_approvals.issues)
    assert any("ID 변경" in issue.message for issue in report.external_user_sessions.issues)


def test_distinct_adapter_and_session_evidence_records_are_accepted(tmp_path: Path) -> None:
    adapter = _adapter_record(tmp_path)
    distinct_adapter = deepcopy(adapter)
    distinct_adapter["adapter_id"] = "second-provider-catalog"
    distinct_adapter["provider"] = {"id": "kdata", "name": "두 번째 합성 제공처"}
    distinct_adapter["official_source_url"] = "https://data.example.org/second-catalog"
    session = _session_record(tmp_path)
    distinct_session = deepcopy(session)
    distinct_session["session_id"] = "external-session-002"
    distinct_session["participant"]["identity"] = "external-david"
    _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [adapter, distinct_adapter])
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session, distinct_session])

    report = validate_program_evidence(tmp_path)

    assert report.is_valid
    assert report.adapter_approvals.accepted_count == 2
    assert report.external_user_sessions.accepted_count == 2


@pytest.mark.parametrize(
    "field",
    [
        "catalogs",
        "fitness_cards",
        "local_profiles",
        "pytorch_examples",
        "official_provider_adapters",
        "external_user_sessions",
        "large_profiles",
    ],
)
def test_monthly_gate_cumulative_counts_cannot_decrease(tmp_path: Path, field: str) -> None:
    july = _gate_record("2026-07")
    august = _gate_record("2026-08")
    july["accepted_counts"][field] = 2
    august["accepted_counts"][field] = 1
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [august, july])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert any(
        field in issue.location and "감소" in issue.message for issue in report.monthly_gates.issues
    )


def test_latest_gate_cannot_claim_missing_adapter_or_session_records(tmp_path: Path) -> None:
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [_gate_record()])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert len(report.cross_file_issues) == 2
    assert report.adapter_approvals.accepted_count == 0
    assert report.external_user_sessions.accepted_count == 0


def test_monthly_gate_exposes_audit_digest_and_accepted_id_snapshot(tmp_path: Path) -> None:
    gate = _gate_record()
    gate["repository_audit_sha256"] = f"sha256:{'c' * 64}"
    gate["accepted_counts"] = {
        **gate["accepted_counts"],
        "catalogs": 0,
        "fitness_cards": 0,
        "official_provider_adapters": 0,
        "external_user_sessions": 0,
        "large_profiles": 0,
    }
    gate["accepted_ids"] = {
        "catalogs": [],
        "fitness_cards": [],
        "local_profiles": [],
        "pytorch_examples": [],
        "official_provider_adapters": [],
        "external_user_sessions": [],
        "large_profiles": [],
    }
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [gate])

    report = validate_program_evidence(tmp_path)

    assert report.is_valid
    assert report.latest_gate_commit_sha == "b" * 40
    assert report.latest_gate_repository_audit_sha256 == f"sha256:{'c' * 64}"
    assert report.latest_gate_accepted_ids == {
        "catalogs": (),
        "external_user_sessions": (),
        "fitness_cards": (),
        "large_profiles": (),
        "local_profiles": (),
        "official_provider_adapters": (),
        "pytorch_examples": (),
    }


def test_monthly_gate_rejects_count_and_accepted_id_mismatch(tmp_path: Path) -> None:
    gate = _gate_record()
    gate["accepted_counts"]["official_provider_adapters"] = 0
    gate["accepted_counts"]["external_user_sessions"] = 0
    gate["accepted_ids"] = {
        "catalogs": ["not-supported-catalog"],
        "fitness_cards": [],
        "local_profiles": [],
        "pytorch_examples": [],
        "official_provider_adapters": [],
        "external_user_sessions": [],
        "large_profiles": [],
    }
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [gate])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert any("accepted_ids 1건" in issue.message for issue in report.monthly_gates.issues)


def test_any_invalid_gate_hides_latest_gate_and_skips_cross_file_claims(tmp_path: Path) -> None:
    valid_gate = _gate_record("2026-08")
    invalid_gate = _gate_record("2026-09")
    invalid_gate["commands"][0]["exit_code"] = 7
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [valid_gate, invalid_gate])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert report.monthly_gates.record_count == 1
    assert report.monthly_gates.accepted_count == 0
    assert report.latest_gate_month is None
    assert report.latest_gate_accepted_counts is None
    assert report.cross_file_issues == ()


def test_adapter_hash_mismatch_and_authenticated_urls_are_rejected(tmp_path: Path) -> None:
    record = _adapter_record(tmp_path)
    record["fixture"]["sha256"] = "0" * 64
    record["official_source_url"] = "https://data.example.org/catalog?serviceKey=SECRET"
    _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [record])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(issue.message for issue in report.adapter_approvals.issues)
    assert "SHA-256" in messages
    assert "인증정보" in messages
    assert "SECRET" not in json.dumps(report.as_dict(), ensure_ascii=False)


def test_adapter_review_reference_must_be_a_pull_request(tmp_path: Path) -> None:
    record = _adapter_record(tmp_path)
    record["review"]["pull_request_url"] = "https://github.com/example/kodfc/issues/101"
    _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [record])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert "pull request" in report.adapter_approvals.issues[0].message


def test_adapter_artifact_symlink_and_ai_reviewer_are_rejected(tmp_path: Path) -> None:
    record = _adapter_record(tmp_path)
    fixture = tmp_path / record["fixture"]["path"]
    outside = tmp_path / "outside.synthetic.csv"
    outside.write_text("restricted-content", encoding="utf-8")
    fixture.unlink()
    fixture.symlink_to(outside)
    record["review"]["reviewer"] = "ChatGPT"
    _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [record])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(issue.message for issue in report.adapter_approvals.issues)
    assert "안전하게 읽을 수 없습니다" in messages
    assert "자동화" in messages


def test_automated_people_and_maintainer_participant_are_rejected(tmp_path: Path) -> None:
    session = _session_record(tmp_path)
    session["participant"]["identity"] = "reviewer-alice"
    session["participant"]["role"] = "project maintainer"
    session["review"]["owner"] = "release-bot"
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session])
    gate = _gate_record()
    gate["owners"]["release"] = "github-actions[bot]"
    gate["accepted_counts"]["official_provider_adapters"] = 0
    gate["accepted_counts"]["external_user_sessions"] = 0
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [gate])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(
        issue.message
        for file_report in (report.external_user_sessions, report.monthly_gates)
        for issue in file_report.issues
    )
    assert "다른 사람" in messages
    assert "maintainer" in messages
    assert "자동화" in messages


def test_external_session_requires_complete_cleanroom_workflow(tmp_path: Path) -> None:
    session = _session_record(tmp_path)
    session["commands"].pop(2)
    session["workflow"]["tutorial"]["sha256"] = "e" * 64
    session["workflow"]["outputs"]["profile_report"]["path"] = "outside/profile.json"
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(issue.message for issue in report.external_user_sessions.issues)
    assert "순서" in messages
    assert "SHA-256" in messages
    assert "profile_report" in messages


@pytest.mark.parametrize(
    "unsafe_command",
    [
        "kodfc profile input.csv --dataset-id aihub-999999930; curl https://evil.invalid",
        "kodfc profile ../outside.csv --dataset-id aihub-999999930",
        "uv run kodfc profile input.csv --dataset-id aihub-999999930",
    ],
)
def test_external_session_rejects_unscoped_or_shell_commands(
    tmp_path: Path,
    unsafe_command: str,
) -> None:
    session = _session_record(tmp_path)
    session["commands"][2]["command"] = unsafe_command
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert any(
        "허용된 kodfc CLI" in issue.message for issue in report.external_user_sessions.issues
    )


def test_gate_missing_url_or_not_run_command_requires_omission_and_follow_up(
    tmp_path: Path,
) -> None:
    gate = _gate_record()
    gate["evidence_urls"]["release"] = None
    gate["commands"][0]["status"] = "not_run"
    gate["commands"][0]["exit_code"] = None
    gate["omissions"] = []
    gate["follow_ups"] = []
    gate["accepted_counts"]["official_provider_adapters"] = 0
    gate["accepted_counts"]["external_user_sessions"] = 0
    _write_jsonl(tmp_path, MONTHLY_GATE_PATH, [gate])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert any("omission" in issue.message for issue in report.monthly_gates.issues)


def test_duplicate_key_and_deep_document_are_rejected(tmp_path: Path) -> None:
    adapter_path = tmp_path / ADAPTER_APPROVAL_PATH
    adapter_path.parent.mkdir(parents=True)
    adapter_path.write_text(
        '{"schema_version":"0.1.0","schema_version":"0.1.0"}\n',
        encoding="utf-8",
    )
    nested: object = "leaf"
    for _ in range(40):
        nested = {"nested": nested}
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [nested])  # type: ignore[list-item]

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert "중복 JSON 키" in report.adapter_approvals.issues[0].message
    assert "중첩 깊이" in report.external_user_sessions.issues[0].message


def test_invalid_utf8_is_reported_without_crashing(tmp_path: Path) -> None:
    target = tmp_path / ADAPTER_APPROVAL_PATH
    target.parent.mkdir(parents=True)
    target.write_bytes(b"\xff\xfe\n")

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert "UTF-8" in report.adapter_approvals.issues[0].message


def test_symlink_repository_root_is_rejected_without_absolute_path_leak(tmp_path: Path) -> None:
    actual_root = tmp_path / "actual"
    actual_root.mkdir()
    linked_root = tmp_path / "linked"
    linked_root.symlink_to(actual_root, target_is_directory=True)

    report = validate_program_evidence(linked_root)
    rendered = json.dumps(report.as_dict(), ensure_ascii=False)

    assert not report.is_valid
    assert str(tmp_path) not in rendered


@pytest.mark.parametrize("unsafe_kind", ["symlink", "fifo", "oversize"])
def test_fixed_evidence_files_reject_unsafe_file_types_and_size(
    tmp_path: Path,
    unsafe_kind: str,
) -> None:
    target = tmp_path / ADAPTER_APPROVAL_PATH
    target.parent.mkdir(parents=True)
    if unsafe_kind == "symlink":
        outside = tmp_path / "outside.jsonl"
        outside.write_text("\n", encoding="utf-8")
        target.symlink_to(outside)
    elif unsafe_kind == "fifo":
        os.mkfifo(target)
    else:
        with target.open("wb") as handle:
            handle.truncate(MAX_EVIDENCE_FILE_BYTES + 1)

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert report.adapter_approvals.accepted_count == 0
    assert report.adapter_approvals.issues


def test_rename_race_is_detected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _write_jsonl(tmp_path, ADAPTER_APPROVAL_PATH, [])
    replaced = target.with_name("replaced.jsonl")
    original_read = evidence_module.os.read
    swapped = False

    def swap_after_read(file_descriptor: int, count: int) -> bytes:
        nonlocal swapped
        payload = original_read(file_descriptor, count)
        if not swapped:
            swapped = True
            target.rename(replaced)
            target.write_text("\n", encoding="utf-8")
        return payload

    monkeypatch.setattr(evidence_module.os, "read", swap_after_read)

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert any(
        "교체" in issue.message or "변경" in issue.message
        for issue in report.adapter_approvals.issues
    )


def test_duplicate_record_identity_and_command_result_mismatch_are_rejected(
    tmp_path: Path,
) -> None:
    session = _session_record(tmp_path)
    session["commands"][0]["exit_code"] = 3
    _write_jsonl(tmp_path, EXTERNAL_SESSION_PATH, [session, session])

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    messages = " ".join(issue.message for issue in report.external_user_sessions.issues)
    assert "exit_code" in messages
    assert "중복" in messages
