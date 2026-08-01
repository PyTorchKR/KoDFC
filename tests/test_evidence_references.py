from __future__ import annotations

import pytest

from kodfc.evidence_references import is_ci_run_reference, is_pull_request_reference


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
