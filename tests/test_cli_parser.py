from __future__ import annotations

from collections.abc import Sequence

import pytest

from kodfc.cli import main
from kodfc.cli_parser import MCP_TARGET_REQUIRED
from kodfc.mcp_server import main as mcp_main


@pytest.mark.parametrize(
    ("arguments", "expected_message", "hidden_values"),
    [
        (
            ("catalog", "validate"),
            "필수 인수가 누락되었습니다: path",
            (),
        ),
        (
            ("profile", "/private/kodfc-secret/input.csv"),
            "필수 인수가 누락되었습니다: --allowed-root",
            ("/private/kodfc-secret/input.csv",),
        ),
        (
            ("/private/kodfc-secret/비밀-subcommand",),
            "인수 command: 허용되지 않은 값입니다.",
            ("/private/kodfc-secret/비밀-subcommand",),
        ),
        (
            (
                "catalog",
                "collect-aihub",
                "/private/kodfc-secret/input.json",
                "--format",
                "/private/kodfc-secret/choice",
                "--collected-at",
                "2026-08-01",
            ),
            "인수 --format: 허용되지 않은 값입니다.",
            (
                "/private/kodfc-secret/input.json",
                "/private/kodfc-secret/choice",
            ),
        ),
        (
            (
                "repository",
                "search",
                "--repository-root",
                ".",
                "--limit",
                "/private/kodfc-secret/integer",
            ),
            "인수 --limit: 정수가 필요합니다.",
            ("/private/kodfc-secret/integer",),
        ),
        (
            (
                "repository",
                "status",
                "--repository-root",
                ".",
                "--unknown",
                "/private/kodfc-secret/value",
            ),
            "인식할 수 없는 인수가 있습니다.",
            ("--unknown", "/private/kodfc-secret/value"),
        ),
    ],
)
def test_kodfc_parser_errors_are_korean_and_do_not_repeat_input(
    arguments: Sequence[str],
    expected_message: str,
    hidden_values: Sequence[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as captured:
        main(arguments)

    output = capsys.readouterr()
    assert captured.value.code == 2
    assert output.out == ""
    assert output.err.startswith("사용법: kodfc ")
    assert expected_message in output.err
    assert " error: " not in output.err
    assert "the following arguments are required" not in output.err
    assert "invalid choice" not in output.err
    assert "invalid int value" not in output.err
    for hidden_value in hidden_values:
        assert hidden_value not in output.err


def test_mcp_parser_uses_same_safe_korean_integer_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hidden_value = "/private/kodfc-secret/mcp-integer"

    with pytest.raises(SystemExit) as captured:
        mcp_main(["--repository-root", ".", "--max-results", hidden_value])

    output = capsys.readouterr()
    assert captured.value.code == 2
    assert output.out == ""
    assert output.err.startswith("사용법: kodfc-mcp ")
    assert "인수 --max-results: 정수가 필요합니다." in output.err
    assert hidden_value not in output.err


def test_mcp_parser_names_the_missing_target(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KODFC_REPOSITORY_ROOT", raising=False)
    monkeypatch.delenv("KODFC_WORKSPACE", raising=False)

    with pytest.raises(SystemExit) as captured:
        mcp_main([])

    output = capsys.readouterr()
    assert captured.value.code == 2
    # 일반 문구("명령줄 인수가 올바르지 않습니다.")로 뭉개지지 않고 무엇이 필요한지 알린다.
    assert f"kodfc-mcp: 오류: {MCP_TARGET_REQUIRED}" in output.err
    assert "--workspace" in MCP_TARGET_REQUIRED and "--inventory-index" in MCP_TARGET_REQUIRED


@pytest.mark.parametrize(
    "arguments",
    [["--help"], ["catalog", "--help"], ["repository", "search", "--help"]],
)
def test_help_screens_use_korean_fixed_text(
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(arguments)

    output = capsys.readouterr().out
    assert exit_info.value.code == 0
    assert output.startswith("사용법: kodfc")
    assert "이 도움말을 보여 주고 종료합니다." in output
    for english in ("usage:", "positional arguments", "options:", "show this help message"):
        assert english not in output
