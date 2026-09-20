from __future__ import annotations

import tomllib
from importlib import metadata
from pathlib import Path

import kodfc

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# v0.1 공개 Python API snapshot. 이름을 더하거나 빼는 변경은 이 목록, CHANGELOG와
# 호환성 기록을 같은 변경에서 함께 고쳐야 한다.
PUBLIC_API_V0_1 = (
    "AcceptanceCategoryReport",
    "AcceptanceCheck",
    "AcceptanceDecision",
    "AcceptanceRecordReport",
    "ArtifactAuditReport",
    "ArtifactSnapshotIntegrityReport",
    "DatasetCatalogService",
    "ExecutionEvidenceReport",
    "FinalGoalIntersection",
    "RemoteCiMatrixReport",
    "RepositoryAuditReport",
    "RepositoryConfig",
    "RepositoryReport",
    "RoadmapReadinessReport",
    "ValidationIssue",
    "ValidationReport",
    "__version__",
    "evaluate_roadmap_readiness",
    "validate_card_file",
    "validate_catalog_file",
    "validate_profile_report_file",
    "validate_pytorch_run_report_file",
    "validate_remote_ci_matrix",
)


def test_public_api_matches_the_versioned_snapshot() -> None:
    assert tuple(sorted(kodfc.__all__)) == tuple(sorted(PUBLIC_API_V0_1))
    assert len(set(kodfc.__all__)) == len(kodfc.__all__)


def test_all_public_exports_resolve() -> None:
    assert all(getattr(kodfc, name) is not None for name in kodfc.__all__)


def test_dir_lists_every_public_export() -> None:
    assert set(kodfc.__all__) <= set(dir(kodfc))


def test_unknown_attribute_raises_attribute_error() -> None:
    try:
        kodfc.not_a_public_name  # noqa: B018
    except AttributeError as error:
        assert "not_a_public_name" in str(error)
    else:
        raise AssertionError("알 수 없는 이름은 AttributeError여야 합니다.")


def test_package_version_has_a_single_source_of_truth() -> None:
    configuration = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert kodfc.__version__ == configuration["project"]["version"]
    assert kodfc.__version__ == metadata.version("kodfc")
