from __future__ import annotations

from pathlib import Path

import pytest

from kodfc.json_safety import NonFiniteJSONNumberError, iter_jsonl_lines, loads_finite_json
from kodfc.program.acceptance_records import load_acceptance_records
from kodfc.program.program_evidence import ADAPTER_APPROVAL_PATH, validate_program_evidence
from kodfc.program.release_evidence import RELEASE_PUBLICATION_PATH, validate_release_evidence
from kodfc.program.remote_ci import REMOTE_CI_MATRIX_PATH, validate_remote_ci_matrix
from kodfc.validation import (
    parse_and_validate_card_content,
    parse_and_validate_profile_content,
    parse_and_validate_pytorch_run_report_content,
)


@pytest.mark.parametrize("non_finite", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_finite_json_parser_rejects_non_finite_numbers(non_finite: str) -> None:
    with pytest.raises(NonFiniteJSONNumberError):
        loads_finite_json(f'{{"value":{non_finite}}}')


def test_acceptance_jsonl_rejects_non_finite_number(tmp_path: Path) -> None:
    target = tmp_path / "acceptance" / "records.jsonl"
    target.parent.mkdir()
    target.write_text('{"value":NaN}\n', encoding="utf-8")

    report = load_acceptance_records(tmp_path, known_dataset_ids=set()).report

    assert not report.is_valid
    assert report.record_count == 0
    assert "NaN" in report.issues[0].message


def test_program_evidence_jsonl_rejects_non_finite_number(tmp_path: Path) -> None:
    target = tmp_path / ADAPTER_APPROVAL_PATH
    target.parent.mkdir(parents=True)
    target.write_text('{"value":Infinity}\n', encoding="utf-8")

    report = validate_program_evidence(tmp_path)

    assert not report.is_valid
    assert report.adapter_approvals.record_count == 0
    assert "Infinity" in report.adapter_approvals.issues[0].message


def test_release_evidence_jsonl_rejects_non_finite_number(tmp_path: Path) -> None:
    target = tmp_path / RELEASE_PUBLICATION_PATH
    target.parent.mkdir(parents=True)
    target.write_text('{"value":-Infinity}\n', encoding="utf-8")

    report = validate_release_evidence(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert "Infinity" in report.issues[0].message


def test_remote_ci_json_rejects_non_finite_number(tmp_path: Path) -> None:
    target = tmp_path / REMOTE_CI_MATRIX_PATH
    target.parent.mkdir(parents=True)
    target.write_text('{"value":1e999}', encoding="utf-8")

    report = validate_remote_ci_matrix(tmp_path)

    assert not report.is_valid
    assert report.accepted_count == 0
    assert "유한" in report.issues[0].message


@pytest.mark.parametrize(
    ("content", "suffix"),
    [('{"value":NaN}', ".json"), ("value: .inf\n", ".yaml")],
)
def test_profile_report_parser_rejects_non_finite_numbers(content: str, suffix: str) -> None:
    _, report = parse_and_validate_profile_content(content, suffix=suffix)

    assert not report.is_valid
    assert report.checked_items == 0


@pytest.mark.parametrize("content", ["value: .nan\n", ".inf: value\n"])
def test_card_yaml_parser_rejects_non_finite_values_and_keys(content: str) -> None:
    _, report = parse_and_validate_card_content(content, suffix=".yaml")

    assert not report.is_valid
    assert report.checked_items == 0


def test_pytorch_run_report_parser_rejects_non_finite_number() -> None:
    _, report = parse_and_validate_pytorch_run_report_content('{"value":NaN}')

    assert not report.is_valid
    assert report.checked_items == 0


def test_jsonl_lines_split_only_on_lf_and_crlf() -> None:
    content = '{"a":"x\u2028y"}\r\n\n{"b":"p\u2029q\x85\x0cr"}\n'

    assert list(iter_jsonl_lines(content)) == [
        (1, '{"a":"x\u2028y"}'),
        (2, ""),
        (3, '{"b":"p\u2029q\x85\x0cr"}'),
        (4, ""),
    ]
