from __future__ import annotations

from jsonschema import Draft202012Validator

from kodfc.schema_store import available_schemas, load_schema, schema_text


def test_available_schemas_are_stable() -> None:
    assert available_schemas() == (
        "catalog",
        "fitness-card",
        "profile-report",
        "local-input",
        "cpu-baseline",
        "pytorch-run-report",
        "acceptance-record",
        "adapter-approval-record",
        "external-user-session",
        "monthly-gate-manifest",
        "release-publication-record",
        "remote-ci-matrix-record",
        "analysis-candidate-record",
    )


def test_schema_files_are_loadable() -> None:
    for name in available_schemas():
        schema = load_schema(name)
        Draft202012Validator.check_schema(schema)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert '"schema_version"' in schema_text(name)
