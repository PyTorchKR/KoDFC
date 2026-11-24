from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kodfc.cli import main
from kodfc.program.program_evidence import (
    REQUIRED_GATE_CHECK_IDS,
    EvidenceFileReport,
    GateEvidenceSnapshot,
    ProgramEvidenceReport,
)
from kodfc.program.release_evidence import ReleaseEvidenceReport
from kodfc.program.remote_ci import REMOTE_CI_MATRIX_PATH, RemoteCiMatrixReport
from kodfc.program.roadmap_readiness import (
    FINAL_TARGETS,
    MONTHLY_MINIMUMS,
    ROADMAP_MONTHS,
    _assess_gate_chain,
    _attested_profile_ids,
    _attested_pytorch_ids,
    _final_pytorch_target_ids,
    _ReleaseEvidenceSummary,
    evaluate_roadmap_readiness,
)
from kodfc.repository import DatasetCatalogService, RepositoryConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIGEST = f"sha256:{'b' * 64}"
COMMIT_SHA = "a" * 40


def _ids(prefix: str, count: int) -> tuple[str, ...]:
    return tuple(f"{prefix}-{index:03d}" for index in range(count))


def _actual_ids() -> dict[str, tuple[str, ...]]:
    catalogs = _ids("catalog", 100)
    cards = _ids("card", 12)
    profiles = _ids("profile", 3)
    pytorch = _ids("pytorch", 2)
    return {
        "catalogs": catalogs,
        "fitness_cards": cards,
        "published_cards": cards,
        "local_profiles": profiles,
        "final_profile_intersections": profiles,
        "pytorch_examples": pytorch,
        "official_provider_adapters": ("nia-aihub-catalog",),
        "external_user_sessions": ("external-session-001", "external-session-002"),
        "large_profiles": ("large-profile-001",),
        "remote_ci_matrices": (COMMIT_SHA,),
        "release_records": (COMMIT_SHA,),
    }


def _snapshot(month: str, actual: dict[str, tuple[str, ...]]) -> GateEvidenceSnapshot:
    minimums = MONTHLY_MINIMUMS[month]
    ids = {
        field: tuple(actual[field][: minimums.get(field, 0)])
        for field in (
            "catalogs",
            "fitness_cards",
            "local_profiles",
            "pytorch_examples",
            "official_provider_adapters",
            "external_user_sessions",
            "large_profiles",
        )
    }
    if month == "2026-11":
        ids = {
            "catalogs": actual["catalogs"],
            "fitness_cards": actual["published_cards"],
            "local_profiles": actual["final_profile_intersections"],
            "pytorch_examples": actual["pytorch_examples"],
            "official_provider_adapters": actual["official_provider_adapters"],
            "external_user_sessions": actual["external_user_sessions"],
            "large_profiles": actual["large_profiles"],
        }
    return GateEvidenceSnapshot(
        month=month,
        commit_sha=COMMIT_SHA,
        repository_audit_sha256=AUDIT_DIGEST,
        accepted_counts={field: len(values) for field, values in ids.items()},
        accepted_ids=ids,
        passed_check_ids=tuple(sorted(REQUIRED_GATE_CHECK_IDS[month])),
        owner_roles=(
            "catalog",
            "external_validation",
            "fitness_cards",
            "local_profiles",
            "mcp",
            "provider_adapters",
            "pytorch",
            "release",
        ),
        ci_url="https://github.com/pytorchkr/KoDFC/actions/runs/1",
        review_url="https://github.com/pytorchkr/KoDFC/pull/1",
        release_url="https://github.com/pytorchkr/KoDFC/releases/tag/v0.1.0",
        all_commands_passed=True,
    )


def _program(snapshots: tuple[GateEvidenceSnapshot, ...]) -> ProgramEvidenceReport:
    empty = EvidenceFileReport("fixture", True, 1, 1, ())
    latest = snapshots[-1] if snapshots else None
    return ProgramEvidenceReport(
        adapter_approvals=empty,
        external_user_sessions=empty,
        monthly_gates=EvidenceFileReport("fixture", True, len(snapshots), len(snapshots), ()),
        release_publications=ReleaseEvidenceReport(
            path="fixture",
            present=False,
            checked_items=0,
            record_count=0,
            structurally_valid_tags=(),
            structurally_valid_commits=(),
            publication_verified_tags=(),
            publication_verified_commits=(),
            validated_tags=(),
            validated_commits=(),
            issues=(),
            publication_issues=(),
            unavailable_reasons=(),
        ),
        accepted_adapter_ids=("nia-aihub-catalog",),
        accepted_session_ids=("external-session-001", "external-session-002"),
        gate_snapshots=snapshots,
        latest_gate_month=latest.month if latest is not None else None,
        latest_gate_commit_sha=latest.commit_sha if latest is not None else None,
        latest_gate_repository_audit_sha256=(
            latest.repository_audit_sha256 if latest is not None else None
        ),
        latest_gate_accepted_counts=latest.accepted_counts if latest is not None else None,
        latest_gate_accepted_ids=latest.accepted_ids if latest is not None else None,
        cross_file_issues=(),
    )


def _remote() -> RemoteCiMatrixReport:
    return RemoteCiMatrixReport(
        path=REMOTE_CI_MATRIX_PATH,
        present=True,
        checked_items=1,
        record_count=1,
        accepted_commit_sha=COMMIT_SHA,
        accepted_repository_url="https://github.com/pytorchkr/KoDFC",
        file_sha256="c" * 64,
        issues=(),
    )


def _release() -> _ReleaseEvidenceSummary:
    return _ReleaseEvidenceSummary(
        is_valid=True,
        accepted_count=1,
        accepted_commits=(COMMIT_SHA,),
        report={},
    )


def test_gate_chain_requires_minimums_predecessors_and_same_commit() -> None:
    actual = _actual_ids()
    snapshots = tuple(_snapshot(month, actual) for month in ROADMAP_MONTHS)

    reports = _assess_gate_chain(
        program=_program(snapshots),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
    )

    assert [report.month for report in reports] == list(ROADMAP_MONTHS)
    assert all(report.ready for report in reports)


def test_missing_predecessor_blocks_all_later_gates() -> None:
    actual = _actual_ids()
    snapshots = tuple(_snapshot(month, actual) for month in ROADMAP_MONTHS if month != "2026-08")

    reports = _assess_gate_chain(
        program=_program(snapshots),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
    )

    assert reports[0].ready
    assert not reports[1].ready
    assert not all(report.checks["prerequisite_gates_ready"] for report in reports[2:])


def test_latest_manifest_cannot_overclaim_actual_repository_state() -> None:
    actual = _actual_ids()
    snapshots = list(_snapshot(month, actual) for month in ROADMAP_MONTHS)
    latest = snapshots[-1]
    asserted = dict(latest.accepted_ids or {})
    asserted["catalogs"] = (*asserted["catalogs"], "catalog-not-in-audit")
    snapshots[-1] = GateEvidenceSnapshot(
        month=latest.month,
        commit_sha=latest.commit_sha,
        repository_audit_sha256=latest.repository_audit_sha256,
        accepted_counts={**latest.accepted_counts, "catalogs": 101},
        accepted_ids=asserted,
        passed_check_ids=latest.passed_check_ids,
        owner_roles=latest.owner_roles,
        ci_url=latest.ci_url,
        review_url=latest.review_url,
        release_url=latest.release_url,
        all_commands_passed=latest.all_commands_passed,
    )

    reports = _assess_gate_chain(
        program=_program(tuple(snapshots)),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
    )

    assert not reports[-1].ready
    assert reports[-1].checks["latest_manifest_exact"] is False
    assert reports[-1].checks["manifest_ids_supported"] is False


def test_gate_chain_rejects_missing_or_failed_required_check() -> None:
    actual = _actual_ids()
    snapshots = [_snapshot(month, actual) for month in ROADMAP_MONTHS]
    august = snapshots[1]
    snapshots[1] = replace(
        august,
        passed_check_ids=august.passed_check_ids[1:],
    )

    reports = _assess_gate_chain(
        program=_program(tuple(snapshots)),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
    )

    assert not reports[1].ready
    assert reports[1].checks["required_gate_checks_passed"] is False

    snapshots[1] = replace(august, all_commands_passed=False)
    reports = _assess_gate_chain(
        program=_program(tuple(snapshots)),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
    )
    assert reports[1].checks["all_manifest_commands_passed"] is False


def test_gate_chain_requires_mcp_owner_and_same_repository_urls() -> None:
    actual = _actual_ids()
    snapshots = [_snapshot(month, actual) for month in ROADMAP_MONTHS]
    august = snapshots[1]
    snapshots[1] = replace(
        august,
        owner_roles=tuple(role for role in august.owner_roles if role != "mcp"),
        review_url="https://github.com/another/project/pull/9",
    )

    reports = _assess_gate_chain(
        program=_program(tuple(snapshots)),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
    )

    assert reports[1].checks["mcp_owner_present"] is False
    assert reports[1].checks["review_evidence_same_repository"] is False


def test_gate_chain_requires_latest_target_source_snapshot() -> None:
    actual = _actual_ids()
    snapshots = tuple(_snapshot(month, actual) for month in ROADMAP_MONTHS)

    reports = _assess_gate_chain(
        program=_program(snapshots),
        remote_ci=_remote(),
        release=_release(),
        repository_audit_valid=True,
        repository_audit_sha256=AUDIT_DIGEST,
        actual_ids=actual,
        latest_source_state_matches=False,
    )

    assert not reports[-1].ready
    assert reports[-1].checks["latest_source_state_matches"] is False


@pytest.mark.parametrize(
    ("source_commit", "repository_url", "latest_commit", "expected"),
    [
        (COMMIT_SHA, "https://github.com/pytorchkr/KoDFC", COMMIT_SHA, ("pytorch-001",)),
        ("b" * 40, "https://github.com/pytorchkr/KoDFC", COMMIT_SHA, ()),
        (COMMIT_SHA, "https://github.com/another-org/another-repo", COMMIT_SHA, ()),
        (COMMIT_SHA, "https://github.com/pytorchkr/KoDFC", "b" * 40, ()),
    ],
)
def test_cpu_target_requires_execution_remote_and_latest_manifest_chain(
    source_commit: str,
    repository_url: str,
    latest_commit: str,
    expected: tuple[str, ...],
) -> None:
    accepted = _attested_pytorch_ids(
        ("pytorch-001",),
        source_commits={"pytorch-001": source_commit},
        repository_urls={"pytorch-001": repository_url},
        latest_manifest_commit=latest_commit,
        remote_ci=_remote(),
    )

    assert accepted == expected


@pytest.mark.parametrize(
    ("source_commit", "repository_url", "latest_commit", "expected"),
    [
        (COMMIT_SHA, "https://github.com/pytorchkr/KoDFC", COMMIT_SHA, ("profile-001",)),
        ("b" * 40, "https://github.com/pytorchkr/KoDFC", COMMIT_SHA, ()),
        (COMMIT_SHA, "https://github.com/another-org/another-repo", COMMIT_SHA, ()),
        (COMMIT_SHA, "https://github.com/pytorchkr/KoDFC", "b" * 40, ()),
    ],
)
def test_profile_target_requires_execution_remote_and_latest_manifest_chain(
    source_commit: str,
    repository_url: str,
    latest_commit: str,
    expected: tuple[str, ...],
) -> None:
    accepted = _attested_profile_ids(
        ("profile-001",),
        source_commits={"profile-001": source_commit},
        repository_urls={"profile-001": repository_url},
        latest_manifest_commit=latest_commit,
        remote_ci=_remote(),
    )

    assert accepted == expected


def test_final_cpu_target_requires_november_manifest() -> None:
    assert _final_pytorch_target_ids(("pytorch-001",), latest_manifest_month="2026-10") == ()
    assert _final_pytorch_target_ids(("pytorch-001",), latest_manifest_month="2026-11") == (
        "pytorch-001",
    )


def test_real_repository_reports_external_targets_as_zero_without_fabrication() -> None:
    report = evaluate_roadmap_readiness(PROJECT_ROOT)
    payload = report.as_dict()

    assert report.is_valid
    assert set(payload["final_targets"]) == set(FINAL_TARGETS)
    # 실제 증거가 기록되어도 깨지지 않도록 현재 수량이 아니라 판정의 일관성을 검사한다.
    for name, target in payload["final_targets"].items():
        assert target["target_count"] == FINAL_TARGETS[name]
        assert 0 <= target["accepted_count"]
        assert target["remaining_count"] == max(
            0, target["target_count"] - target["accepted_count"]
        )
    audit = DatasetCatalogService(RepositoryConfig(repository_root=PROJECT_ROOT)).audit_repository()
    assert payload["final_targets"]["catalogs"]["accepted_count"] == len(
        audit.catalog.as_dict()["accepted_ids"]
    )
    if report.is_ready:
        assert all(target["ready"] for target in payload["final_targets"].values())
        assert all(gate["ready"] for gate in payload["monthly_gates"])
    else:
        assert any(
            target["accepted_count"] < target["target_count"]
            for target in payload["final_targets"].values()
        ) or any(not gate["ready"] for gate in payload["monthly_gates"])


def test_readiness_cli_returns_one_for_unmet_targets(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(["evidence", "readiness", "--repository-root", str(repository_root)])
    payload = json.loads(capsys.readouterr().out)

    assert result == 1
    assert payload["is_valid"] is True
    assert payload["is_ready"] is False


def test_readiness_cli_can_return_requested_month_gate_status(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_report = SimpleNamespace(
        as_dict=lambda: {"is_valid": True, "is_ready": False},
        is_valid=True,
        is_ready=False,
        gates=(SimpleNamespace(month="2026-07", ready=True),),
    )
    monkeypatch.setattr(
        "kodfc.program.roadmap_readiness.evaluate_roadmap_readiness",
        lambda _: fake_report,
    )

    result = main(
        [
            "evidence",
            "readiness",
            "--repository-root",
            str(repository_root),
            "--month",
            "2026-07",
        ]
    )
    payload = json.loads(capsys.readouterr().out)

    assert result == 0
    assert payload["requested_gate"] == "2026-07"
    assert payload["requested_gate_ready"] is True


def test_release_post_target_paths_are_a_subset_of_attestation_paths() -> None:
    from kodfc.program.release_evidence import POST_TARGET_EVIDENCE_PATHS
    from kodfc.program.roadmap_readiness import POST_TARGET_ATTESTATION_PATHS

    assert POST_TARGET_EVIDENCE_PATHS < POST_TARGET_ATTESTATION_PATHS
    assert all(path.startswith("evidence/program/") for path in POST_TARGET_ATTESTATION_PATHS)


def test_roadmap_plan_is_the_single_consistent_source_of_months_and_targets() -> None:
    from itertools import pairwise

    from kodfc.program import roadmap_plan
    from kodfc.program.program_evidence import REQUIRED_GATE_CHECK_IDS

    months = roadmap_plan.ROADMAP_MONTHS
    assert tuple(sorted(months)) == months
    assert set(REQUIRED_GATE_CHECK_IDS) == set(months)
    assert set(roadmap_plan.MONTHLY_MINIMUMS) == set(months)
    assert roadmap_plan.FINAL_MONTH == months[-1]

    # 누적 최소값은 달이 지나도 줄어들지 않는다.
    for earlier, later in pairwise(months):
        for name, minimum in roadmap_plan.MONTHLY_MINIMUMS[earlier].items():
            assert roadmap_plan.MONTHLY_MINIMUMS[later].get(name, 0) >= minimum

    final = roadmap_plan.MONTHLY_MINIMUMS[roadmap_plan.FINAL_MONTH]
    targets = roadmap_plan.FINAL_TARGETS
    assert final["catalogs"] == targets["catalogs"]
    assert final["fitness_cards"] == targets["published_cards"]
    assert final["local_profiles"] == targets["final_profile_intersections"]
    assert final["pytorch_examples"] == targets["cpu_execution_intersections"]
    assert final["large_profiles"] == targets["large_profile_executions"]
    assert final["external_user_sessions"] == targets["external_user_sessions"]
    assert final["official_provider_adapters"] == targets["adapter_approvals"]
