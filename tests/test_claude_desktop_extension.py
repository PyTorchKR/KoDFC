"""Claude Desktop 확장(manifest, 실행 스크립트, 묶음 생성)을 검증한다."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from kodfc import __version__
from kodfc.mcp_server import create_mcp_server
from kodfc.repository import RepositoryConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXTENSION = PROJECT_ROOT / "integrations" / "claude-desktop"
LAUNCHER = EXTENSION / "server" / "launch.sh"
posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="확장 실행 스크립트는 POSIX sh 전용"
)


def _manifest() -> dict[str, object]:
    document = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _build_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "build_claude_desktop_extension",
        PROJECT_ROOT / "scripts" / "build_claude_desktop_extension.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_matches_server_and_package(repository_root: Path) -> None:
    manifest = _manifest()
    assert manifest["manifest_version"] == "0.3"
    assert manifest["version"] == __version__
    server = manifest["server"]
    assert isinstance(server, dict)
    assert server["entry_point"] == "server/launch.sh"
    config = server["mcp_config"]
    assert config["command"] == "/bin/sh"
    assert config["args"] == [
        "${__dirname}/server/launch.sh",
        "${user_config.kodfc_root}",
        "${user_config.catalog_path}",
    ]
    user_config = manifest["user_config"]
    assert isinstance(user_config, dict)
    assert set(user_config) == {"kodfc_root", "catalog_path"}
    # Claude Desktop은 필수 설정을 기본값으로 채우지 않으므로 필수로 두지 않고 스크립트가 검사한다.
    assert all(not option.get("required", False) for option in user_config.values())
    assert all("default" not in option for option in user_config.values())

    async def tool_names() -> set[str]:
        server_instance = create_mcp_server(RepositoryConfig(repository_root=repository_root))
        async with Client(server_instance) as client:
            return {tool.name for tool in (await client.list_tools()).tools}

    tools = manifest["tools"]
    assert isinstance(tools, list)
    assert {tool["name"] for tool in tools} == asyncio.run(tool_names())
    assert os.access(LAUNCHER, os.X_OK)


def _kodfc_root(tmp_path: Path, repository_root: Path) -> Path:
    """현재 Python을 .venv/bin/python으로 둔 가짜 KoDFC 저장소."""

    root = tmp_path / "kodfc-root"
    shutil.copytree(repository_root, root)
    (root / ".venv" / "bin").mkdir(parents=True)
    # 가상환경 Python을 그 경로로 실행해야 site-packages가 잡히므로 symlink 대신 감싼다.
    python = root / ".venv" / "bin" / "python"
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    return root


@posix_only
@pytest.mark.parametrize("target_argument", ["", "${user_config.catalog_path}", "same"])
def test_launcher_serves_repository_catalog(
    tmp_path: Path, repository_root: Path, target_argument: str
) -> None:
    root = _kodfc_root(tmp_path, repository_root)
    target = str(root) if target_argument == "same" else target_argument

    async def scenario() -> None:
        parameters = StdioServerParameters(
            command="/bin/sh",
            args=[str(LAUNCHER), str(root), target],
            # Claude Desktop처럼 작업 디렉터리와 PYTHONPATH에 기대지 않는다.
            cwd="/",
            env={"HOME": str(tmp_path), "PYTHONPATH": str(PROJECT_ROOT / "src")},
        )
        async with Client(stdio_client(parameters)) as client:
            status = await client.call_tool("get_catalog_status")
            assert not status.is_error
            assert status.structured_content is not None
            assert status.structured_content["dataset_count"] == 1

    asyncio.run(scenario())


@posix_only
def test_launcher_expands_home_setting(tmp_path: Path, repository_root: Path) -> None:
    root = _kodfc_root(tmp_path, repository_root)
    result = subprocess.run(
        ["/bin/sh", str(LAUNCHER), "${HOME}/kodfc-root", "${HOME}/missing"],
        env={"HOME": str(tmp_path), "PATH": os.environ.get("PATH", "")},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    # ${HOME}가 풀려 .venv를 찾았고, 없는 카탈로그 폴더에서 멈춘다.
    assert result.returncode == 2
    assert "카탈로그 폴더가 아닙니다" in result.stderr
    assert str(tmp_path) not in result.stderr
    assert root.is_dir()


@posix_only
def test_launcher_rejects_missing_settings_without_paths(tmp_path: Path) -> None:
    cases = [
        (["", ""], "KoDFC 저장소 폴더를 지정하세요"),
        (["${user_config.kodfc_root}", ""], "KoDFC 저장소 폴더를 지정하세요"),
        ([str(tmp_path), ""], ".venv/bin/python이 없습니다"),
    ]
    for arguments, message in cases:
        result = subprocess.run(
            ["/bin/sh", str(LAUNCHER), *arguments],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 2
        assert message in result.stderr
        assert str(tmp_path) not in result.stderr


@posix_only
def test_launcher_chooses_inventory_index_mode(tmp_path: Path, repository_root: Path) -> None:
    root = _kodfc_root(tmp_path, repository_root)
    index = tmp_path / "index"
    index.mkdir()
    (index / "manifest.json").write_text("{}", encoding="utf-8")
    (index / "catalog.sqlite").write_bytes(b"")
    result = subprocess.run(
        ["/bin/sh", str(LAUNCHER), str(root), str(index)],
        env={"HOME": str(tmp_path), "PYTHONPATH": str(PROJECT_ROOT / "src")},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    # 색인 모드로 서버가 떴고, 형식이 맞지 않는 색인을 거부했다.
    assert result.returncode == 2
    assert "INDEX_INVALID" in result.stderr


def test_build_creates_bundle_with_executable_launcher(tmp_path: Path) -> None:
    build = _build_module()
    output = tmp_path / "kodfc.mcpb"
    assert build.main(["--output", str(output)]) == 0
    with zipfile.ZipFile(output) as bundle:
        assert sorted(bundle.namelist()) == ["manifest.json", "server/launch.sh"]
        launcher = bundle.getinfo("server/launch.sh")
        assert stat.S_IMODE(launcher.external_attr >> 16) == 0o755
        assert bundle.read("server/launch.sh") == LAUNCHER.read_bytes()
        assert json.loads(bundle.read("manifest.json")) == _manifest()

    with pytest.raises(SystemExit) as exists:
        build.main(["--output", str(output)])
    assert exists.value.code == 2

    local = tmp_path / "local.mcpb"
    build.build(local, kodfc_root="/opt/kodfc", catalog_path="/opt/kodfc/index")
    with zipfile.ZipFile(local) as bundle:
        user_config = json.loads(bundle.read("manifest.json"))["user_config"]
    assert user_config["kodfc_root"]["default"] == "/opt/kodfc"
    assert user_config["catalog_path"]["default"] == "/opt/kodfc/index"
    with pytest.raises(ValueError):
        build.build(tmp_path / "relative.mcpb", kodfc_root="relative/path")
