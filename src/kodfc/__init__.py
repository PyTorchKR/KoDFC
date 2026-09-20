"""KODFC 공개 Python API."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from kodfc.acceptance import (
        AcceptanceCategoryReport,
        AcceptanceCheck,
        AcceptanceDecision,
    )
    from kodfc.acceptance_records import AcceptanceRecordReport
    from kodfc.artifact_audit import ArtifactAuditReport, ArtifactSnapshotIntegrityReport
    from kodfc.execution_evidence import ExecutionEvidenceReport, FinalGoalIntersection
    from kodfc.remote_ci import RemoteCiMatrixReport, validate_remote_ci_matrix
    from kodfc.repository import (
        DatasetCatalogService,
        RepositoryAuditReport,
        RepositoryConfig,
        RepositoryReport,
    )
    from kodfc.roadmap_readiness import RoadmapReadinessReport, evaluate_roadmap_readiness
    from kodfc.validation import (
        ValidationIssue,
        ValidationReport,
        validate_card_file,
        validate_catalog_file,
        validate_profile_report_file,
        validate_pytorch_run_report_file,
    )

__all__ = [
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
]

__version__ = "0.1.0"

_LAZY_EXPORTS = {
    "AcceptanceCategoryReport": ("kodfc.acceptance", "AcceptanceCategoryReport"),
    "AcceptanceCheck": ("kodfc.acceptance", "AcceptanceCheck"),
    "AcceptanceDecision": ("kodfc.acceptance", "AcceptanceDecision"),
    "AcceptanceRecordReport": ("kodfc.acceptance_records", "AcceptanceRecordReport"),
    "ArtifactAuditReport": ("kodfc.artifact_audit", "ArtifactAuditReport"),
    "ArtifactSnapshotIntegrityReport": (
        "kodfc.artifact_audit",
        "ArtifactSnapshotIntegrityReport",
    ),
    "DatasetCatalogService": ("kodfc.repository", "DatasetCatalogService"),
    "ExecutionEvidenceReport": ("kodfc.execution_evidence", "ExecutionEvidenceReport"),
    "FinalGoalIntersection": ("kodfc.execution_evidence", "FinalGoalIntersection"),
    "RemoteCiMatrixReport": ("kodfc.remote_ci", "RemoteCiMatrixReport"),
    "RepositoryAuditReport": ("kodfc.repository", "RepositoryAuditReport"),
    "RepositoryConfig": ("kodfc.repository", "RepositoryConfig"),
    "RepositoryReport": ("kodfc.repository", "RepositoryReport"),
    "RoadmapReadinessReport": ("kodfc.roadmap_readiness", "RoadmapReadinessReport"),
    "ValidationIssue": ("kodfc.validation", "ValidationIssue"),
    "ValidationReport": ("kodfc.validation", "ValidationReport"),
    "evaluate_roadmap_readiness": (
        "kodfc.roadmap_readiness",
        "evaluate_roadmap_readiness",
    ),
    "validate_card_file": ("kodfc.validation", "validate_card_file"),
    "validate_catalog_file": ("kodfc.validation", "validate_catalog_file"),
    "validate_profile_report_file": ("kodfc.validation", "validate_profile_report_file"),
    "validate_pytorch_run_report_file": (
        "kodfc.validation",
        "validate_pytorch_run_report_file",
    ),
    "validate_remote_ci_matrix": ("kodfc.remote_ci", "validate_remote_ci_matrix"),
}


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute = _LAZY_EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = getattr(import_module(module_name), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
