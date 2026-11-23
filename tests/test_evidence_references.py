from __future__ import annotations

import pytest

from kodfc.program.evidence_references import (
    canonical_repository_reference,
    is_ci_run_reference,
    is_pull_request_reference,
    is_repository_reference,
    reference_matches_repository,
)


@pytest.mark.parametrize(
    "value",
    [
        "https://github.com/pytorchkr/KoDFC/pull/321",
        "https://gitlab.company.invalid-team/repo/-/merge_requests/42",
        "https://code.company.dev/team/repo/pull-requests/17",
    ],
)
def test_pull_request_reference_accepts_generic_host_independent_review_paths(value: str) -> None:
    assert is_pull_request_reference(value)


@pytest.mark.parametrize(
    "value",
    [
        "http://github.com/pytorchkr/KoDFC/pull/321",
        "https://github.com/pytorchkr/KoDFC/issues/321",
        "https://github.com/example/project/pull/321",
        "https://example.com/repository/pull/321",
        "https://github.com/pytorchkr/KoDFC/pull/321?token=secret",
    ],
)
def test_pull_request_reference_rejects_non_review_or_generic_urls(value: str) -> None:
    assert not is_pull_request_reference(value)


@pytest.mark.parametrize(
    "value",
    [
        "https://github.com/pytorchkr/KoDFC/actions/runs/1001",
        "https://gitlab.company.dev/team/repo/-/pipelines/88",
        "https://ci.company.dev/team/repo/ci/jobs/job-123",
    ],
)
def test_ci_reference_accepts_host_independent_ci_run_paths(value: str) -> None:
    assert is_ci_run_reference(value)


@pytest.mark.parametrize(
    "value",
    [
        "http://github.com/pytorchkr/KoDFC/actions/runs/1001",
        "https://github.com/pytorchkr/KoDFC/actions",
        "https://github.com/example/project/actions/runs/1001",
        "https://example.org/ci/runs/1001",
        "https://ci.company.dev/team/repo/ci/jobs/job-123#logs",
    ],
)
def test_ci_reference_rejects_non_run_or_generic_urls(value: str) -> None:
    assert not is_ci_run_reference(value)


def test_repository_reference_links_pr_and_ci_to_one_project() -> None:
    repository = "https://github.com/pytorchkr/KoDFC.git"

    assert is_repository_reference(repository)
    assert canonical_repository_reference(repository) == "https://github.com/pytorchkr/KoDFC"
    assert reference_matches_repository(
        "https://github.com/pytorchkr/KoDFC/pull/321",
        repository,
        kind="pull_request",
    )
    assert reference_matches_repository(
        "https://github.com/pytorchkr/KoDFC/actions/runs/1001",
        repository,
        kind="ci_run",
    )
    assert not reference_matches_repository(
        "https://docs.company.dev/pytorchkr/KoDFC/ci/runs/1001",
        repository,
        kind="ci_run",
    )
    assert not reference_matches_repository(
        "https://github.com:8443/pytorchkr/KoDFC/actions/runs/1001",
        repository,
        kind="ci_run",
    )


@pytest.mark.parametrize(
    "value",
    [
        "https://github.com/pytorchkr/%4boDFC/pull/321",
        "https://github.com/pytorchkr//KoDFC/pull/321",
        "https://github.com/pytorchkr/../KoDFC/pull/321",
        "https://github.com/pytorchkr\\KoDFC/pull/321",
    ],
)
def test_evidence_reference_rejects_ambiguous_paths(value: str) -> None:
    assert not is_pull_request_reference(value)


@pytest.mark.parametrize(
    "repository",
    [
        "https://github.com/owner/project",
        "https://github.com/owner/project/",
        "https://github.com/owner/project.git",
        "https://github.com/example-owner/repository",
        "https://example.com/pytorchkr/KoDFC",
    ],
)
def test_repository_reference_rejects_exact_generic_projects(repository: str) -> None:
    assert not is_repository_reference(repository)
