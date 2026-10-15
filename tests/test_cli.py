from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from jsonschema import Draft202012Validator

from kodfc.cli import main
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import validate_card_file, validate_catalog_file

FIXTURES = Path(__file__).parent / "fixtures"


def test_schema_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["schema", "list"]) == 0

    output = capsys.readouterr()
    assert "acceptance-record" in output.out
    assert "catalog" in output.out
    assert "fitness-card" in output.out


def test_catalog_validate(capsys: pytest.CaptureFixture[str]) -> None:
    result = main(["catalog", "validate", str(FIXTURES / "catalog-valid.jsonl")])

    output = capsys.readouterr()
    assert result == 0
    assert "유효합니다" in output.out


def test_catalog_search(capsys: pytest.CaptureFixture[str]) -> None:
    result = main(
        [
            "catalog",
            "search",
            str(FIXTURES / "catalog-valid.jsonl"),
            "--task",
            "retrieval",
        ]
    )

    output = capsys.readouterr()
    assert result == 0
    assert "example-korean-text" in output.out
    assert "검색 결과: 1개" in output.err


def test_catalog_collect_outputs_jsonl(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    metadata = tmp_path / "metadata.json"
    metadata.write_text(
        '[{"id":"1","title":"CLI 데이터셋","url":"https://example.com/cli"}]',
        encoding="utf-8",
    )
    config = tmp_path / "mapping.yaml"
    config.write_text(
        """
version: 0.1.0
format: json
source: {id: community, name: 커뮤니티 예시}
fields:
  dataset_url: url
  source_dataset_id: id
  name_ko: title
defaults:
  domains: [general]
  modalities: [text]
  tasks: [classification]
  languages: [ko]
""".lstrip(),
        encoding="utf-8",
    )

    result = main(
        [
            "catalog",
            "collect",
            str(metadata),
            "--config",
            str(config),
            "--collected-at",
            "2026-08-05",
        ]
    )

    output = capsys.readouterr()
    document = json.loads(output.out)
    assert result == 0
    assert document["name"]["ko"] == "CLI 데이터셋"
    assert document["provenance"]["collected_at"] == "2026-08-05"


def test_catalog_collect_allow_partial_writes_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    metadata = tmp_path / "metadata.json"
    metadata.write_text(
        """
[
  {"id":"bad","title":"","url":"https://example.com/bad"},
  {"id":"good","title":"정상","url":"https://example.com/good"}
]
""".lstrip(),
        encoding="utf-8",
    )
    config = tmp_path / "mapping.yaml"
    config.write_text(
        """
version: 0.1.0
format: json
source: {id: community, name: 커뮤니티 예시}
fields: {dataset_url: url, source_dataset_id: id, name_ko: title}
defaults:
  domains: [general]
  modalities: [text]
  tasks: [classification]
  languages: [ko]
""".lstrip(),
        encoding="utf-8",
    )
    output_path = tmp_path / "collected.jsonl"

    result = main(
        [
            "catalog",
            "collect",
            str(metadata),
            "--config",
            str(config),
            "--collected-at",
            "2026-08-05",
            "--allow-partial",
            "--output",
            str(output_path),
        ]
    )

    output = capsys.readouterr()
    assert result == 0
    assert "주의" in output.err
    assert validate_catalog_file(output_path).is_valid
    assert "정상" in output_path.read_text(encoding="utf-8")


def test_invalid_card_returns_failure(capsys: pytest.CaptureFixture[str]) -> None:
    result = main(["card", "validate", str(FIXTURES / "card-invalid.yaml")])

    output = capsys.readouterr()
    assert result == 1
    assert "문제" in output.err


def test_repository_status(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(
        [
            "repository",
            "status",
            "--repository-root",
            str(repository_root),
        ]
    )

    output = capsys.readouterr()
    status = json.loads(output.out)
    assert result == 0
    assert status["dataset_count"] == 1
    assert status["valid_card_count"] == 1


def test_evidence_status_reports_empty_fixed_ledgers(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(
        [
            "evidence",
            "status",
            "--repository-root",
            str(repository_root),
        ]
    )

    output = capsys.readouterr()
    status = json.loads(output.out)
    assert result == 0
    assert status["is_valid"] is True
    assert status["accepted_counts"] == {
        "external_user_sessions": 0,
        "monthly_gates": 0,
        "official_provider_adapters": 0,
        "published_releases": 0,
    }
    assert status["release_ready"] is False


def test_repository_search(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(
        [
            "repository",
            "search",
            "--repository-root",
            str(repository_root),
            "--query",
            "한국어",
            "--limit",
            "5",
        ]
    )

    output = capsys.readouterr()
    document = json.loads(output.out)
    assert result == 0
    assert document["total"] == 1
    assert document["items"][0]["dataset_id"] == "example-korean-text"


def test_card_init_creates_valid_metadata_draft(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card_path.unlink()

    result = main(
        [
            "card",
            "init",
            "--repository-root",
            str(repository_root),
            "--dataset-id",
            "example-korean-text",
            "--reviewer",
            "cli-test",
            "--reviewed-at",
            "2026-07-30",
        ]
    )

    output = capsys.readouterr()
    assert result == 0
    assert "cards/community/example-korean-text.yaml" in output.out
    assert "주의:" not in output.err
    assert validate_card_file(card_path).is_valid


def test_card_init_warns_when_catalog_card_path_is_not_linked(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card_path.unlink()
    catalog_path = repository_root / "catalog" / "datasets.jsonl"
    entry = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry.pop("card_path")
    catalog_path.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")

    result = main(
        [
            "card",
            "init",
            "--repository-root",
            str(repository_root),
            "--dataset-id",
            "example-korean-text",
            "--reviewer",
            "cli-test",
            "--reviewed-at",
            "2026-07-30",
        ]
    )

    output = capsys.readouterr()
    assert result == 0
    assert "cards/community/example-korean-text.yaml" in output.out
    assert "card_path" in output.err
    assert (
        not DatasetCatalogService(RepositoryConfig(repository_root=repository_root))
        .validate_repository()
        .is_valid
    )


def test_card_init_refuses_existing_card(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(
        [
            "card",
            "init",
            "--repository-root",
            str(repository_root),
            "--dataset-id",
            "example-korean-text",
            "--reviewer",
            "cli-test",
            "--reviewed-at",
            "2026-07-30",
        ]
    )

    output = capsys.readouterr()
    assert result == 2
    assert "CARD_EXISTS" in output.err


def test_profile_outputs_schema_valid_redacted_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = tmp_path / "dataset.csv"
    data.write_text(
        (
            "private_text_column,private_label_column\n"
            "TOP-SECRET-SAMPLE,private-label\n일반 문장,public-label\n"
        ),
        encoding="utf-8",
    )

    result = main(
        [
            "profile",
            "dataset.csv",
            "--allowed-root",
            str(tmp_path),
            "--label-column",
            "private_label_column",
            "--sample-size",
            "10",
            "--dataset-id",
            "example-korean-text",
        ]
    )

    output = capsys.readouterr()
    document = json.loads(output.out)
    schema = json.loads(
        (Path(__file__).parents[1] / "schemas" / "profile-report.schema.json").read_text(
            encoding="utf-8"
        )
    )
    assert result == 0
    assert Draft202012Validator(cast(dict[str, Any], schema)).is_valid(document)
    assert document["record_count"] == 2
    assert document["dataset_id"] == "example-korean-text"
    assert document["execution_environment"]["python_version"]
    assert document["label_value_mode"] == "sha256"
    assert "TOP-SECRET-SAMPLE" not in output.out
    assert "private-label" not in output.out
    assert "private_text_column" not in output.out
    assert "private_label_column" not in output.out


def test_profile_rejects_invalid_dataset_id_with_clear_cli_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = tmp_path / "dataset.txt"
    data.write_text("공개 문장\n", encoding="utf-8")

    result = main(
        [
            "profile",
            "dataset.txt",
            "--allowed-root",
            str(tmp_path),
            "--dataset-id",
            "INVALID ID",
        ]
    )

    output = capsys.readouterr()
    assert result == 2
    assert "PROFILE_DATASET_ID_INVALID" in output.err
    assert "3~128자" in output.err


def test_profile_writes_markdown_and_refuses_overwrite(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = tmp_path / "dataset.txt"
    data.write_text("첫째\n둘째\n", encoding="utf-8")
    report = tmp_path / "report.md"
    arguments = [
        "profile",
        "dataset.txt",
        "--allowed-root",
        str(tmp_path),
        "--output-format",
        "markdown",
        "--output",
        str(report),
    ]

    assert main(arguments) == 0
    first_output = capsys.readouterr()
    assert "프로파일링 결과" in first_output.err
    assert "KODFC 데이터셋 프로파일링 보고서" in report.read_text(encoding="utf-8")

    assert main(arguments) == 2
    second_output = capsys.readouterr()
    assert "PROFILE_OUTPUT_EXISTS" in second_output.err


def test_profile_rejects_input_outside_allowed_root(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("비밀\n", encoding="utf-8")

    result = main(
        [
            "profile",
            str(outside),
            "--allowed-root",
            str(allowed),
        ]
    )

    output = capsys.readouterr()
    assert result == 2
    assert "allowed_root" in output.err
    assert "비밀" not in output.err


def test_profile_force_never_overwrites_input_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = tmp_path / "dataset.txt"
    original = "보존할 원본\n"
    data.write_text(original, encoding="utf-8")

    result = main(
        [
            "profile",
            "dataset.txt",
            "--allowed-root",
            str(tmp_path),
            "--output",
            str(data),
            "--force",
        ]
    )

    output = capsys.readouterr()
    assert result == 2
    assert "PROFILE_OUTPUT_CONFLICT" in output.err
    assert data.read_text(encoding="utf-8") == original


def test_profile_rejects_report_inside_analyzed_directory(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    (dataset / "records.txt").write_text("첫째\n둘째\n", encoding="utf-8")
    report = dataset / "report.json"

    result = main(
        [
            "profile",
            "dataset",
            "--allowed-root",
            str(tmp_path),
            "--output",
            str(report),
        ]
    )

    output = capsys.readouterr()
    assert result == 2
    assert "PROFILE_OUTPUT_CONFLICT" in output.err
    assert not report.exists()


@pytest.mark.parametrize(
    "arguments",
    [
        ["repository", "search", "--max-results", "500"],
        ["repository", "search", "--max-results", "0"],
        ["mcp", "serve", "--max-results", "500"],
    ],
)
def test_out_of_range_max_results_is_a_usage_error_without_traceback(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
) -> None:
    result = main([*arguments, "--repository-root", str(repository_root)])

    output = capsys.readouterr()
    assert result == 2
    assert "INVALID_MAX_RESULTS" in output.err
    assert str(repository_root) not in output.err


def test_repository_search_default_limit_follows_max_results(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = main(
        [
            "repository",
            "search",
            "--repository-root",
            str(repository_root),
            "--max-results",
            "1",
        ]
    )

    assert result == 0
    assert json.loads(capsys.readouterr().out)["limit"] == 1


def test_repository_search_card_and_domain_filters(
    repository_root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base = ["repository", "search", "--repository-root", str(repository_root)]
    assert main([*base, "--has-card", "--domain", "korean_language"]) == 0
    with_card = json.loads(capsys.readouterr().out)
    assert main([*base, "--no-has-card"]) == 0
    without_card = json.loads(capsys.readouterr().out)
    assert main([*base, "--status", "deprecated"]) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 0
    assert all(item.get("card_path") for item in with_card["items"])
    assert not any(item.get("card_path") for item in without_card["items"])
