from __future__ import annotations

import json
import os
import shlex
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from jsonschema import Draft202012Validator

from kodfc.profile_output import (
    ProfileOutputError,
    build_profile_document,
    build_reproduction_command,
    render_profile_json,
    render_profile_markdown,
    render_profile_yaml,
    write_profile_output,
)
from kodfc.profilers import ProfileConfig, ProfileError, ProfileReport, profile_path

SCHEMA_PATH = Path(__file__).parents[1] / "schemas" / "profile-report.schema.json"
LEGACY_REPORT_PATH = Path(__file__).parent / "fixtures" / "profile-report-v0.1-legacy.json"


def _profile(
    root: Path,
    *,
    filename: str = "dataset.csv",
    include_label_values: bool = False,
) -> tuple[ProfileReport, ProfileConfig]:
    path = root / filename
    path.write_text(
        (
            "private_text_column,private_label_column\n"
            "TOP-SECRET-SAMPLE,private-label\n일반 문장,public-label\n"
        ),
        encoding="utf-8",
    )
    config = ProfileConfig(
        allowed_root=root,
        sample_size=10,
        seed=17,
        label_column="private_label_column",
        include_label_values=include_label_values,
        max_files=20,
        max_total_bytes=1024 * 1024,
        max_file_bytes=512 * 1024,
        max_records=1000,
        max_label_values=10,
    )
    return profile_path(path, config=config), config


def _load_schema() -> dict[str, Any]:
    raw = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return cast(dict[str, Any], raw)


def test_profile_document_validates_against_v01_schema(tmp_path: Path) -> None:
    report, config = _profile(tmp_path)
    schema = _load_schema()
    Draft202012Validator.check_schema(schema)

    document = build_profile_document(report, config=config)
    errors = sorted(
        Draft202012Validator(schema).iter_errors(document),
        key=lambda error: list(error.path),
    )

    assert errors == []
    assert document["schema_version"] == "0.1.0"
    assert document["tool_version"] == "0.1.0"
    assert document["input_path"] == "dataset.csv"
    assert document["supported_formats"] == ["csv", "jsonl", "tsv", "txt"]
    assert cast(dict[str, int], document["limits"])["max_records"] == 1000
    assert document["execution_environment"] == report.to_dict()["execution_environment"]
    assert set(cast(dict[str, str], document["execution_environment"])) == {
        "python_implementation",
        "python_version",
        "platform_system",
        "platform_release",
        "platform_machine",
    }
    assert "dataset_id" not in document


def test_v01_legacy_report_without_evidence_fields_remains_schema_valid() -> None:
    schema = _load_schema()
    legacy_document = json.loads(LEGACY_REPORT_PATH.read_text(encoding="utf-8"))

    assert "execution_environment" not in legacy_document
    assert "dataset_id" not in legacy_document
    assert Draft202012Validator(schema).is_valid(legacy_document)


def test_profile_report_public_api_omits_unset_additive_fields(tmp_path: Path) -> None:
    report, _ = _profile(tmp_path)

    legacy_shape = replace(report, execution_environment=None, dataset_id=None).to_dict()

    assert "execution_environment" not in legacy_shape
    assert "dataset_id" not in legacy_shape


def test_dataset_id_and_execution_environment_are_rendered_deterministically(
    tmp_path: Path,
) -> None:
    report, config = _profile(tmp_path)
    linked = profile_path(
        tmp_path / "dataset.csv",
        config=config,
        dataset_id="example-korean-text",
    )

    json_document = json.loads(render_profile_json(linked, config=config))
    yaml_document = yaml.safe_load(render_profile_yaml(linked, config=config))
    markdown = render_profile_markdown(linked, config=config)
    command_arguments = shlex.split(
        build_reproduction_command(linked, config=config, output_format="json")
    )

    assert linked.execution_environment == report.execution_environment
    assert json_document["dataset_id"] == "example-korean-text"
    assert yaml_document["dataset_id"] == "example-korean-text"
    assert json_document["execution_environment"] == yaml_document["execution_environment"]
    assert "| 데이터셋 ID | example-korean-text |" in markdown
    assert "| Python 버전 |" in markdown
    assert command_arguments[command_arguments.index("--dataset-id") + 1] == "example-korean-text"
    assert render_profile_json(linked, config=config) == render_profile_json(
        linked,
        config=config,
    )


def test_profile_rejects_invalid_dataset_id_with_specific_error(tmp_path: Path) -> None:
    path = tmp_path / "dataset.txt"
    path.write_text("공개 문장\n", encoding="utf-8")
    config = ProfileConfig(allowed_root=tmp_path)

    with pytest.raises(ProfileError, match="PROFILE_DATASET_ID_INVALID"):
        profile_path(path, config=config, dataset_id="INVALID ID")


def test_schema_rejects_unknown_fields_absolute_paths_and_bad_fingerprints(
    tmp_path: Path,
) -> None:
    report, config = _profile(tmp_path)
    schema = _load_schema()
    validator = Draft202012Validator(schema)
    document = build_profile_document(report, config=config)

    with_unknown = dict(document, unknown=True)
    with_absolute_path = dict(document, input_path="/private/data.csv")
    with_bad_fingerprint = dict(document, input_fingerprint="sha256:not-a-fingerprint")
    with_bad_dataset_id = dict(document, dataset_id="INVALID ID")
    with_bad_environment = dict(
        document,
        execution_environment={
            **cast(dict[str, str], document["execution_environment"]),
            "hostname": "internal.example",
        },
    )

    assert not validator.is_valid(with_unknown)
    assert not validator.is_valid(with_absolute_path)
    assert not validator.is_valid(with_bad_fingerprint)
    assert not validator.is_valid(with_bad_dataset_id)
    assert not validator.is_valid(with_bad_environment)


def test_json_and_yaml_round_trip_to_the_same_document(tmp_path: Path) -> None:
    report, config = _profile(tmp_path)

    json_document = json.loads(render_profile_json(report, config=config))
    yaml_document = yaml.safe_load(render_profile_yaml(report, config=config))

    assert {
        key: value for key, value in json_document.items() if key != "reproduction_command"
    } == {key: value for key, value in yaml_document.items() if key != "reproduction_command"}
    assert json_document == build_profile_document(report, config=config)
    assert render_profile_json(report, config=config) == render_profile_json(
        report,
        config=config,
    )
    assert render_profile_yaml(report, config=config) == render_profile_yaml(
        report,
        config=config,
    )


def test_outputs_do_not_expose_raw_samples_or_default_label_values(tmp_path: Path) -> None:
    report, config = _profile(tmp_path)

    outputs = (
        render_profile_json(report, config=config),
        render_profile_yaml(report, config=config),
        render_profile_markdown(report, config=config),
    )

    for output in outputs:
        assert "TOP-SECRET-SAMPLE" not in output
        assert "private-label" not in output
        assert "public-label" not in output
        assert "private_text_column" not in output
        assert "private_label_column" not in output
    assert "KODFC 데이터셋 프로파일링 보고서" in outputs[2]
    assert "허용 루트 기준 상대 입력" in outputs[2]
    assert "적용한 제한" in outputs[2]


def test_markdown_masks_labels_even_when_plain_values_are_opted_in(tmp_path: Path) -> None:
    report, config = _profile(tmp_path, include_label_values=True)

    machine_output = render_profile_json(report, config=config)
    markdown = render_profile_markdown(report, config=config)

    assert "private-label" in machine_output
    assert "public-label" in machine_output
    assert "private-label" not in markdown
    assert "public-label" not in markdown
    assert "라벨 1 (마스킹됨)" in markdown
    assert "기계 판독 출력의 라벨 값 모드: plain" in markdown


def test_markdown_is_deterministic_and_renders_korean_warnings(tmp_path: Path) -> None:
    path = tmp_path / "records.jsonl"
    path.write_text('{"text":"정상"}\nnot-json\n', encoding="utf-8")
    config = ProfileConfig(
        allowed_root=tmp_path,
        sample_size=10,
        max_label_values=10,
    )
    report = profile_path(path, config=config)

    first = render_profile_markdown(report, config=config)
    second = render_profile_markdown(report, config=config)

    assert first == second
    assert "## 주의사항" in first
    assert "해석할 수 없거나 열 수가 맞지 않는 레코드" in first
    assert "원본 레코드를 포함하지 않는 집계 결과" in first


def test_reproduction_command_uses_relative_path_and_safe_shell_escaping(
    tmp_path: Path,
) -> None:
    filename = "자료; echo PWNED $(touch owned) '인용'.csv"
    report, config = _profile(tmp_path, filename=filename)

    command = build_reproduction_command(report, config=config, output_format="yaml")
    arguments = shlex.split(command)

    assert arguments[:2] == ["kodfc", "profile"]
    assert arguments[arguments.index("--allowed-root") + 1] == "."
    assert arguments[arguments.index("--output-format") + 1] == "yaml"
    assert arguments[-2:] == ["--", filename]
    label_argument = next(value for value in arguments if value.startswith("--label-column="))
    assert label_argument.startswith("--label-column=sha256:")
    assert "private_label_column" not in command
    assert str(tmp_path) not in command
    assert ";" not in arguments
    assert "$(" not in arguments
    assert arguments.count(filename) == 1


def test_private_label_identifier_reproduces_the_same_distribution(tmp_path: Path) -> None:
    report, config = _profile(tmp_path)
    assert report.label_column is not None
    assert report.label_column.startswith("sha256:")

    reproduced = profile_path(
        tmp_path / "dataset.csv",
        config=replace(config, label_column=report.label_column),
    )

    assert reproduced.label_column == report.label_column
    assert reproduced.label_distribution == report.label_distribution


def test_reproduction_command_uses_equals_for_option_like_label(tmp_path: Path) -> None:
    path = tmp_path / "-records.csv"
    path.write_text("-private,text\nA,hello\n", encoding="utf-8")
    config = ProfileConfig(
        allowed_root=tmp_path,
        label_column="-private",
        include_column_names=True,
        sample_size=10,
        max_label_values=10,
    )
    report = profile_path(path, config=config)

    command = build_reproduction_command(report, config=config, output_format="markdown")
    arguments = shlex.split(command)

    assert "--label-column=-private" in arguments
    assert arguments[-2:] == ["--", "-records.csv"]
    assert arguments[arguments.index("--output-format") + 1] == "markdown"


def test_yaml_and_markdown_embed_matching_reproduction_format(tmp_path: Path) -> None:
    report, config = _profile(tmp_path)

    yaml_document = yaml.safe_load(render_profile_yaml(report, config=config))
    markdown = render_profile_markdown(report, config=config)

    assert "--output-format yaml" in cast(str, yaml_document["reproduction_command"])
    assert "--output-format markdown" in markdown


def test_output_rejects_unsafe_or_incompatible_report_configuration(tmp_path: Path) -> None:
    report, config = _profile(tmp_path)

    with pytest.raises(ProfileOutputError, match="상대경로"):
        build_profile_document(replace(report, input_path="../secret.csv"), config=config)

    incompatible = replace(config, seed=config.seed + 1)
    with pytest.raises(ProfileOutputError, match="시드"):
        build_profile_document(report, config=incompatible)

    inconsistent = replace(report, file_count=report.file_count + 1)
    with pytest.raises(ProfileOutputError, match="파일 수 집계"):
        build_profile_document(inconsistent, config=config)

    wrong_type = replace(report, profile_type="text")
    with pytest.raises(ProfileOutputError, match="프로필 유형"):
        build_profile_document(wrong_type, config=config)

    wrong_header = replace(report, has_header=not report.has_header)
    with pytest.raises(ProfileOutputError, match="헤더 설정"):
        build_profile_document(wrong_header, config=config)

    raw_label = replace(report, label_distribution={"private-label": 1})
    with pytest.raises(ProfileOutputError, match="라벨 값"):
        build_profile_document(raw_label, config=config)

    changed_limits = replace(config, max_files=config.max_files + 1)
    with pytest.raises(ProfileOutputError, match="실행 제한"):
        build_profile_document(report, config=changed_limits)

    with pytest.raises(ProfileOutputError, match="dataset_id"):
        build_profile_document(replace(report, dataset_id="INVALID ID"), config=config)

    assert report.execution_environment is not None
    unsafe_environment = replace(report.execution_environment, platform_system="Darwin\nforged")
    with pytest.raises(ProfileOutputError, match="실행 환경"):
        build_profile_document(
            replace(report, execution_environment=unsafe_environment),
            config=config,
        )

    plain_config = replace(config, include_column_names=True)
    plain_report = profile_path(tmp_path / "dataset.csv", config=plain_config)
    unsafe_column = replace(plain_report.columns[0], name="private\x01column")
    forged_plain = replace(
        plain_report,
        columns=(unsafe_column, *plain_report.columns[1:]),
    )
    with pytest.raises(ProfileOutputError, match="평문 열 이름"):
        build_profile_document(forged_plain, config=plain_config)


def test_output_writer_is_atomic_and_refuses_overwrite(tmp_path: Path) -> None:
    output = tmp_path / "report.json"

    write_profile_output(output, '{"ok": true}\n')

    with pytest.raises(ProfileOutputError, match="OUTPUT_EXISTS"):
        write_profile_output(output, '{"ok": false}\n')
    assert output.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert not list(tmp_path.glob(".report.json.*.tmp"))


def test_output_writer_never_overwrites_protected_input_even_with_force(tmp_path: Path) -> None:
    source = tmp_path / "dataset.json"
    original = '{"source": true}\n'
    source.write_text(original, encoding="utf-8")

    with pytest.raises(ProfileOutputError, match="OUTPUT_CONFLICT"):
        write_profile_output(
            source,
            '{"report": true}\n',
            force=True,
            protected_input=source,
        )

    assert source.read_text(encoding="utf-8") == original


def test_output_writer_rejects_output_inside_protected_directory(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    output = dataset / "report.json"

    with pytest.raises(ProfileOutputError, match="OUTPUT_CONFLICT"):
        write_profile_output(output, "{}\n", protected_input=dataset)
    assert not output.exists()


def test_output_writer_rejects_control_characters_in_filename(tmp_path: Path) -> None:
    output = tmp_path / "report\nforged.json"

    with pytest.raises(ProfileOutputError, match="OUTPUT_INVALID"):
        write_profile_output(output, "{}\n")
    assert not output.exists()


def test_output_writer_rejects_parent_rename_swap_before_dirfd_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protected = tmp_path / "dataset"
    protected.mkdir()
    source = protected / "report.json"
    source.write_text("ORIGINAL\n", encoding="utf-8")
    safe = tmp_path / "reports"
    safe.mkdir()
    parked = tmp_path / "reports-parked"
    original_open = os.open
    swapped = False

    def swapping_open(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        nonlocal swapped
        if not swapped and dir_fd is None and Path(path) == safe.resolve():
            swapped = True
            safe.rename(parked)
            protected.rename(safe)
            descriptor = original_open(path, flags, mode)
            safe.rename(protected)
            parked.rename(safe)
            return descriptor
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", swapping_open)

    with pytest.raises(ProfileOutputError, match="디렉터리가 변경"):
        write_profile_output(
            safe / "report.json",
            "REPLACED\n",
            force=True,
            protected_input=protected,
        )

    assert swapped
    assert source.read_text(encoding="utf-8") == "ORIGINAL\n"
    assert not (safe / "report.json").exists()


def test_protected_writer_never_clobbers_on_publish_time_directory_move(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    protected = tmp_path / "dataset"
    nested = protected / "nested"
    nested.mkdir(parents=True)
    source = nested / "dataset.txt"
    source.write_text("ORIGINAL\n", encoding="utf-8")
    alias = tmp_path / "reports"
    nested.rename(alias)
    original_link = os.link
    swapped = False

    def swap_then_link(
        source_name: str | bytes,
        destination_name: str | bytes,
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
        follow_symlinks: bool = True,
    ) -> None:
        nonlocal swapped
        swapped = True
        alias.rename(nested)
        original_link(
            source_name,
            destination_name,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            follow_symlinks=follow_symlinks,
        )

    monkeypatch.setattr(os, "link", swap_then_link)

    with pytest.raises(ProfileOutputError, match="OUTPUT_EXISTS"):
        write_profile_output(
            alias / "dataset.txt",
            "REPORT\n",
            force=True,
            protected_input=protected,
        )

    assert swapped
    assert source.read_text(encoding="utf-8") == "ORIGINAL\n"
