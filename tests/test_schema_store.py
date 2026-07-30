from __future__ import annotations

from kodfc.schema_store import available_schemas, load_schema, schema_text


def test_available_schemas_are_stable() -> None:
    assert available_schemas() == ("catalog", "fitness-card", "profile-report")


def test_schema_files_are_loadable() -> None:
    for name in available_schemas():
        schema = load_schema(name)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert '"schema_version"' in schema_text(name)
