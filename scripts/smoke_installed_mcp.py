"""설치된 ``kodfc-mcp`` 진입점의 stdio 프로토콜 왕복 smoke 검사."""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
from collections.abc import Sequence
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

EXPECTED_TOOLS = {
    "get_catalog_status",
    "get_dataset",
    "get_fitness_card",
    "get_schema",
    "get_taxonomy",
    "search_datasets",
}


async def _run_smoke(repository_root: Path) -> None:
    executable = Path(sys.executable).with_name("kodfc-mcp")
    if not executable.is_file():
        raise RuntimeError("현재 Python 환경에서 kodfc-mcp 설치 진입점을 찾을 수 없습니다.")

    parameters = StdioServerParameters(
        command=str(executable),
        args=["--repository-root", str(repository_root)],
        cwd=repository_root,
    )
    async with Client(stdio_client(parameters)) as client:
        listed = await client.list_tools()
        tool_names = {tool.name for tool in listed.tools}
        if tool_names != EXPECTED_TOOLS:
            raise RuntimeError(f"설치된 MCP 도구 목록이 예상 범위와 다릅니다: {sorted(tool_names)}")

        status = await client.call_tool("get_catalog_status")
        if status.is_error or status.structured_content is None:
            raise RuntimeError("설치된 MCP에서 get_catalog_status 호출이 실패했습니다.")
        if status.structured_content.get("is_valid") is not True:
            raise RuntimeError("설치된 MCP가 유효한 저장소 상태를 반환하지 않았습니다.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="설치된 KODFC MCP stdio 진입점과 읽기 전용 도구를 왕복 검사합니다.",
    )
    parser.add_argument(
        "--repository-root",
        type=Path,
        default=Path.cwd(),
        help="검사할 KODFC 저장소 루트(기본 현재 디렉터리)",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=30.0,
        help="전체 프로토콜 검사 제한 시간(기본 30초)",
    )
    args = parser.parse_args(argv)
    repository_root = args.repository_root.expanduser().resolve()
    if not math.isfinite(args.timeout_seconds) or args.timeout_seconds <= 0:
        parser.error("--timeout-seconds는 유한한 양수여야 합니다.")

    asyncio.run(
        asyncio.wait_for(
            _run_smoke(repository_root),
            timeout=args.timeout_seconds,
        )
    )
    print("설치된 KODFC MCP stdio 프로토콜 smoke: 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
