from __future__ import annotations

import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _dependency_name(specifier: str) -> str:
    return specifier.split("[", maxsplit=1)[0].split("<", maxsplit=1)[0].split(">", maxsplit=1)[0]


def test_torch_is_bounded_and_only_in_pytorch_extra() -> None:
    configuration = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = configuration["project"]
    core_names = {_dependency_name(value).lower() for value in project["dependencies"]}
    pytorch_specifiers = project["optional-dependencies"]["pytorch"]

    assert "torch" not in core_names
    assert pytorch_specifiers == ["torch>=2,<3"]
