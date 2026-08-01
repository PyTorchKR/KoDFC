from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kodfc import validate_pytorch_run_report_file
from kodfc.validation import (
    validate_card_file,
    validate_catalog_file,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_valid_catalog_fixture() -> None:
    report = validate_catalog_file(FIXTURES / "catalog-valid.jsonl")

    assert report.is_valid
    assert report.checked_items == 1
    assert report.issues == ()


def test_catalog_accepts_unknown_sample_availability_without_sample_url(
    tmp_path: Path,
) -> None:
    fixture = FIXTURES / "catalog-valid.jsonl"
    entry = json.loads(fixture.read_text(encoding="utf-8"))
    entry["access"]["sample_available"] = None
    entry["access"]["public_sample_url"] = None
    catalog = tmp_path / "unknown-sample.jsonl"
    catalog.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert report.is_valid


@pytest.mark.parametrize("sample_available", [False, None])
def test_catalog_requires_confirmed_sample_when_public_url_exists(
    tmp_path: Path,
    sample_available: bool | None,
) -> None:
    fixture = FIXTURES / "catalog-valid.jsonl"
    entry = json.loads(fixture.read_text(encoding="utf-8"))
    entry["access"]["sample_available"] = sample_available
    catalog = tmp_path / "inconsistent-sample.jsonl"
    catalog.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert any(issue.location == "line 1:access.sample_available" for issue in report.issues)


def test_invalid_catalog_fixture() -> None:
    report = validate_catalog_file(FIXTURES / "catalog-invalid.jsonl")

    assert not report.is_valid
    assert report.checked_items == 1
    assert len(report.issues) >= 1


def test_catalog_rejects_invalid_uri(tmp_path: Path) -> None:
    fixture = FIXTURES / "catalog-valid.jsonl"
    entry = json.loads(fixture.read_text(encoding="utf-8"))
    entry["source"]["dataset_url"] = "not a uri"
    catalog = tmp_path / "invalid-uri.jsonl"
    catalog.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert any("uri" in issue.message for issue in report.issues)


@pytest.mark.parametrize(
    ("location", "set_value"),
    [
        (
            "source.dataset_url",
            lambda entry, value: entry["source"].__setitem__("dataset_url", value),
        ),
        (
            "access.public_sample_url",
            lambda entry, value: entry["access"].__setitem__("public_sample_url", value),
        ),
        (
            "license.url",
            lambda entry, value: entry["license"].__setitem__("url", value),
        ),
        (
            "provenance.source_urls.0",
            lambda entry, value: entry["provenance"].__setitem__("source_urls", [value]),
        ),
    ],
)
def test_catalog_rejects_sensitive_public_urls_without_exposing_secret(
    tmp_path: Path,
    location: str,
    set_value: object,
) -> None:
    fixture = FIXTURES / "catalog-valid.jsonl"
    entry = json.loads(fixture.read_text(encoding="utf-8"))
    secret = "NEVER-PRINT-THIS-TOKEN"
    setter = set_value
    assert callable(setter)
    setter(entry, f"https://example.com/data?access_token={secret}")
    catalog = tmp_path / "sensitive-url.jsonl"
    catalog.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert any(location in issue.location for issue in report.issues)
    assert all(secret not in issue.message for issue in report.issues)


def test_catalog_rejects_duplicate_json_key(tmp_path: Path) -> None:
    catalog = tmp_path / "duplicate-key.jsonl"
    catalog.write_text(
        '{"schema_version":"0.1.0","schema_version":"0.1.0"}\n',
        encoding="utf-8",
    )

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert any("중복 JSON 키" in issue.message for issue in report.issues)


def test_catalog_rejects_deeply_nested_json(tmp_path: Path) -> None:
    nested: object = 0
    for _ in range(120):
        nested = [nested]
    catalog = tmp_path / "deeply-nested.jsonl"
    catalog.write_text(json.dumps({"value": nested}), encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert any("중첩 깊이" in issue.message for issue in report.issues)


def test_catalog_rejects_duplicate_dataset_id(tmp_path: Path) -> None:
    fixture = FIXTURES / "catalog-valid.jsonl"
    entry = json.loads(fixture.read_text(encoding="utf-8"))
    catalog = tmp_path / "duplicate-dataset-id.jsonl"
    serialized = json.dumps(entry, ensure_ascii=False)
    catalog.write_text(f"{serialized}\n{serialized}\n", encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert report.checked_items == 2
    assert any(
        issue.location == "line 2:dataset_id" and "중복" in issue.message for issue in report.issues
    )


@pytest.mark.parametrize(
    "card_path",
    [
        "cards/../private/secret.yaml",
        "/cards/community/example.yaml",
        r"cards/community\example.yaml",
    ],
    ids=["traversal", "absolute", "backslash"],
)
def test_catalog_rejects_unsafe_card_path(tmp_path: Path, card_path: str) -> None:
    fixture = FIXTURES / "catalog-valid.jsonl"
    entry = json.loads(fixture.read_text(encoding="utf-8"))
    entry["card_path"] = card_path
    catalog = tmp_path / "unsafe-card-path.jsonl"
    catalog.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert not report.is_valid
    assert any("card_path" in issue.location for issue in report.issues)


def test_empty_catalog_is_valid(tmp_path: Path) -> None:
    catalog = tmp_path / "datasets.jsonl"
    catalog.write_text("", encoding="utf-8")

    report = validate_catalog_file(catalog)

    assert report.is_valid
    assert report.checked_items == 0


def test_valid_pytorch_run_report_fixture() -> None:
    report = validate_pytorch_run_report_file(FIXTURES / "pytorch-run-report-valid.json")

    assert report.is_valid
    assert report.checked_items == 1


@pytest.mark.parametrize(
    ("field", "value", "expected_location"),
    [
        ("python_implementation", "PyPy", "environment.python_implementation"),
        ("python_version", "3.11.9", "environment.python_version"),
        ("python_version", "3.13.0", "environment.python_version"),
    ],
)
def test_pytorch_run_report_requires_cpython_312(
    tmp_path: Path,
    field: str,
    value: str,
    expected_location: str,
) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    document["environment"][field] = value
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert not report.is_valid
    assert any(issue.location == expected_location for issue in report.issues)


@pytest.mark.parametrize(
    ("mutation", "expected_location"),
    [
        ("missing_tensor", "label_mapping.tasks.0.labels.0.tensor_name"),
        ("missing_output_contract", "label_mapping.tasks.0.labels.0.tensor_name"),
        ("dtype_mismatch", "execution.tensors.1.dtype"),
        ("value_kind_mismatch", "execution.tensors.1.observed_values"),
        ("batch_mismatch", "execution.tensors.1.shape.0"),
        ("observed_batch_overflow", "execution.observed_batch_size"),
        ("unobserved_tensor_value", "label_mapping.tasks.0.labels"),
        ("mapping_value_not_in_tensor", "label_mapping.tasks.0.labels.0.observed_values"),
    ],
)
def test_pytorch_run_report_binds_label_mapping_to_observed_output_tensor(
    tmp_path: Path,
    mutation: str,
    expected_location: str,
) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    label_tensor = document["execution"]["tensors"][1]
    first_label = document["label_mapping"]["tasks"][0]["labels"][0]
    if mutation == "missing_tensor":
        first_label["tensor_name"] = "missing_label"
    elif mutation == "missing_output_contract":
        del label_tensor["value_kind"]
        del label_tensor["observed_values"]
    elif mutation == "dtype_mismatch":
        label_tensor["dtype"] = "torch.float32"
    elif mutation == "value_kind_mismatch":
        label_tensor["observed_values"] = [True]
    elif mutation == "batch_mismatch":
        label_tensor["shape"][0] = 1
    elif mutation == "observed_batch_overflow":
        document["execution"]["observed_batch_size"] = 3
        for tensor in document["execution"]["tensors"]:
            tensor["shape"][0] = 3
    elif mutation == "unobserved_tensor_value":
        label_tensor["observed_values"].append("opaque:label-3")
    else:
        first_label["observed_values"].append("opaque:label-3")
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert not report.is_valid
    assert any(issue.location == expected_location for issue in report.issues)


def test_synthetic_pytorch_report_accepts_integer_output_tensor_values(tmp_path: Path) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    labels = document["label_mapping"]["tasks"][0]["labels"]
    for index, label in enumerate(labels):
        label["expected_value"] = index
        label["observed_values"] = [0, 1]
    document["execution"]["tensors"][1]["observed_values"] = [0, 1]
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert report.is_valid


def test_authorized_pytorch_report_redacts_output_tensor_values(tmp_path: Path) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    document["run_scope"] = "authorized_local_sample"
    document["redaction"]["label_values"] = "redacted"
    document["authorization"] = {
        "confirmed": True,
        "approving_authority": "human-data-owner",
        "approval_reference": "https://github.com/pytorchkr/KoDFC/pull/321",
        "input_fingerprint": document["input"]["fingerprint"],
    }
    document["execution"]["tensors"][1]["observed_values"] = [7]
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert not report.is_valid
    assert any(issue.location == "execution.tensors.1.observed_values" for issue in report.issues)


@pytest.mark.parametrize(
    ("mutation", "expected_location"),
    [
        ("absolute_path", "artifacts.dataset.path"),
        ("hostname", "environment"),
        ("stdout", "redaction.stdout_included"),
        ("gpu", "device"),
        ("failed_check", "checks.dataset_loaded"),
        ("wildcard_version", "environment.pytorch_version"),
        ("bad_counts", "execution.sample_count"),
        ("secret_ci", "ci_reference"),
    ],
)
def test_pytorch_run_report_rejects_unsafe_or_inconsistent_evidence(
    tmp_path: Path,
    mutation: str,
    expected_location: str,
) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    secret = "DO-NOT-LEAK"
    if mutation == "absolute_path":
        document["artifacts"]["dataset"]["path"] = "/private/dataset.py"
    elif mutation == "hostname":
        document["environment"]["hostname"] = secret
    elif mutation == "stdout":
        document["redaction"]["stdout_included"] = True
    elif mutation == "gpu":
        document["device"] = "cuda"
    elif mutation == "failed_check":
        document["checks"]["dataset_loaded"] = False
    elif mutation == "wildcard_version":
        document["environment"]["pytorch_version"] = "2.x"
    elif mutation == "bad_counts":
        document["execution"]["sample_count"] = 5
    else:
        document["ci_reference"] = f"https://example.com/run?api_key={secret}"
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert not report.is_valid
    assert any(issue.location == expected_location for issue in report.issues)
    assert all(secret not in issue.message for issue in report.issues)


@pytest.mark.parametrize(
    ("mutation", "expected_location"),
    [
        ("authorization_fingerprint", "authorization.input_fingerprint"),
        ("generic_pull_request", "authorization.approval_reference"),
        ("label_not_observed", "label_mapping.tasks.0.labels.0.observed_values"),
        ("label_check_false", "checks.label_mapping_verified"),
        ("short_commit", "commit_sha"),
        ("zero_commit", "commit_sha"),
        ("generic_ci_run", "ci_reference"),
        ("cross_repository_ci", "ci_reference"),
        ("cross_repository_pull_request", "authorization.approval_reference"),
        ("plain_authorized_labels", "redaction.label_values"),
    ],
)
def test_pytorch_run_report_rejects_unlinked_authorization_and_label_contract(
    tmp_path: Path,
    mutation: str,
    expected_location: str,
) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    if mutation in {
        "authorization_fingerprint",
        "generic_pull_request",
        "cross_repository_pull_request",
        "plain_authorized_labels",
    }:
        document["run_scope"] = "authorized_local_sample"
        document["authorization"] = {
            "confirmed": True,
            "approving_authority": "human-data-owner",
            "approval_reference": "https://github.com/pytorchkr/KoDFC/pull/321",
            "input_fingerprint": document["input"]["fingerprint"],
        }
        document["redaction"]["label_values"] = "redacted"
    if mutation == "authorization_fingerprint":
        document["authorization"]["input_fingerprint"] = "sha256:" + "9" * 64
    elif mutation == "generic_pull_request":
        document["authorization"]["approval_reference"] = (
            "https://github.com/example/project/pull/321"
        )
    elif mutation == "label_not_observed":
        document["label_mapping"]["tasks"][0]["labels"][0]["observed_values"] = [1]
    elif mutation == "label_check_false":
        document["checks"]["label_mapping_verified"] = False
    elif mutation == "short_commit":
        document["commit_sha"] = "abc123"
    elif mutation == "zero_commit":
        document["commit_sha"] = "0" * 40
    elif mutation == "generic_ci_run":
        document["ci_reference"] = "https://github.com/example/project/actions/runs/42"
    elif mutation == "cross_repository_ci":
        document["ci_reference"] = "https://github.com/another-org/another-repo/actions/runs/42"
    elif mutation == "cross_repository_pull_request":
        document["authorization"]["approval_reference"] = (
            "https://github.com/another-org/another-repo/pull/321"
        )
    elif mutation == "plain_authorized_labels":
        document["redaction"]["label_values"] = "not_present"
        document["label_mapping"]["name_mode"] = "plain"
        label = document["label_mapping"]["tasks"][0]["labels"][0]
        label["name"] = "private-class-name"
        label["expected_value"] = "private-label-value"
        label["observed_values"] = ["private-label-value"]
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert not report.is_valid
    assert any(issue.location == expected_location for issue in report.issues)


@pytest.mark.parametrize("raw_value", [7, True, None, "opaque:PRIVATE-CODE"])
def test_authorized_pytorch_report_rejects_raw_or_semantic_label_scalars(
    tmp_path: Path,
    raw_value: object,
) -> None:
    document = json.loads((FIXTURES / "pytorch-run-report-valid.json").read_text(encoding="utf-8"))
    document["run_scope"] = "authorized_local_sample"
    document["redaction"]["label_values"] = "redacted"
    document["authorization"] = {
        "confirmed": True,
        "approving_authority": "human-data-owner",
        "approval_reference": "https://github.com/pytorchkr/KoDFC/pull/321",
        "input_fingerprint": document["input"]["fingerprint"],
    }
    label = document["label_mapping"]["tasks"][0]["labels"][0]
    label["expected_value"] = raw_value
    label["observed_values"] = [raw_value]
    path = tmp_path / "run.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    report = validate_pytorch_run_report_file(path)

    assert not report.is_valid
    assert any(issue.location == "label_mapping.tasks.0.labels.0" for issue in report.issues)


def test_valid_card_fixture() -> None:
    report = validate_card_file(FIXTURES / "card-valid.yaml")

    assert report.is_valid
    assert report.checked_items == 1


def test_invalid_card_fixture() -> None:
    report = validate_card_file(FIXTURES / "card-invalid.yaml")

    assert not report.is_valid
    assert report.checked_items == 1
    assert len(report.issues) >= 1


def test_card_rejects_sensitive_reference_url_without_exposing_secret(tmp_path: Path) -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    secret = "CARD-REFERENCE-SECRET"
    card["references"][0]["url"] = f"https://example.com/doc?api_key={secret}"
    path = tmp_path / "sensitive-reference.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any(issue.location == "references.0.url" for issue in report.issues)
    assert all(secret not in issue.message for issue in report.issues)


def test_card_rejects_duplicate_yaml_key(tmp_path: Path) -> None:
    path = tmp_path / "duplicate-key.yaml"
    path.write_text(
        "schema_version: 0.1.0\nschema_version: 0.1.0\n",
        encoding="utf-8",
    )

    report = validate_card_file(path)

    assert not report.is_valid
    assert any("중복 YAML 키" in issue.message for issue in report.issues)


def test_card_rejects_recursive_yaml_alias(tmp_path: Path) -> None:
    path = tmp_path / "recursive-alias.yaml"
    path.write_text("schema_version: &loop [*loop]\n", encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any("YAML alias" in issue.message for issue in report.issues)


def test_card_rejects_deeply_nested_yaml_without_crashing(tmp_path: Path) -> None:
    path = tmp_path / "deeply-nested.yaml"
    path.write_text("value: " + "[" * 1500 + "0" + "]" * 1500, encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any("중첩 깊이" in issue.message for issue in report.issues)


def test_card_rejects_deeply_nested_json_without_crashing(tmp_path: Path) -> None:
    path = tmp_path / "deeply-nested.json"
    path.write_text("[" * 1500 + "0" + "]" * 1500, encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any("중첩 깊이" in issue.message for issue in report.issues)


def test_card_rejects_duplicate_evidence_id(tmp_path: Path) -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    duplicate = dict(card["review"]["evidence"][0])
    duplicate["description"] = "같은 ID를 사용하는 별도의 근거"
    card["review"]["evidence"].append(duplicate)
    path = tmp_path / "duplicate-evidence.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any(
        issue.location == "review.evidence.1.id" and "중복" in issue.message
        for issue in report.issues
    )


def test_card_rejects_unknown_evidence_reference(tmp_path: Path) -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    card["access"]["evidence_refs"] = ["missing-evidence"]
    path = tmp_path / "unknown-evidence-reference.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any(
        issue.location == "access.evidence_refs.0" and "존재하지 않는" in issue.message
        for issue in report.issues
    )


@pytest.mark.parametrize(
    "uri",
    [
        "/private/profile.json",
        "reports/profiles/example-korean-text/../profile.json",
        "reports/profiles/another-dataset/profile.json",
    ],
    ids=["absolute", "traversal", "wrong-prefix"],
)
def test_card_rejects_unsafe_local_profile_uri(tmp_path: Path, uri: str) -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    card["review"]["evidence"].append(
        {
            "id": "local-profile",
            "type": "local_profile",
            "description": "로컬 집계 보고서",
            "uri": uri,
            "sha256": "a" * 64,
        }
    )
    path = tmp_path / "unsafe-local-profile.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any(issue.location == "review.evidence.1.uri" for issue in report.issues)


@pytest.mark.parametrize(
    "artifact_path",
    [
        "/private/dataset.py",
        "examples/pytorch/example-korean-text/../dataset.py",
        "examples/pytorch/another-dataset/dataset.py",
    ],
    ids=["absolute", "traversal", "wrong-prefix"],
)
def test_card_rejects_unsafe_planned_pytorch_path(
    tmp_path: Path,
    artifact_path: str,
) -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    card["pytorch"]["status"] = "planned"
    card["pytorch"]["artifacts"] = [{"kind": "dataset", "path": artifact_path}]
    path = tmp_path / "unsafe-planned-artifact.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    report = validate_card_file(path)

    assert not report.is_valid
    assert any(issue.location == "pytorch.artifacts.0.path" for issue in report.issues)


def test_card_path_validation_does_not_open_safe_artifacts(tmp_path: Path) -> None:
    card = yaml.safe_load((FIXTURES / "card-valid.yaml").read_text(encoding="utf-8"))
    card["pytorch"]["status"] = "planned"
    card["pytorch"]["artifacts"] = [
        {
            "kind": "dataset",
            "path": "examples/pytorch/example-korean-text/not-created.py",
        }
    ]
    path = tmp_path / "safe-missing-planned-artifact.yaml"
    path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")

    assert validate_card_file(path).is_valid


def test_missing_card_returns_issue(tmp_path: Path) -> None:
    report = validate_card_file(tmp_path / "missing.yaml")

    assert not report.is_valid
    assert report.checked_items == 0
