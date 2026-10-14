"""로컬 stdio의 기존 조회 도구로 기능 문서 계약 한 개를 읽는 에이전트 PoC."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from kodfc.cli_parser import KoreanArgumentParser
from kodfc.operation_contract import operation_contract


async def query(repository_root: Path, dataset_id: str, sequence: str) -> dict[str, object]:
    """원격 서비스 대신 지정한 로컬 카탈로그와 카드만 조회한다."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "kodfc.mcp_server", "--repository-root", str(repository_root)],
    )
    async with Client(stdio_client(params)) as client:
        listed = await client.list_tools()
        if len(listed.tools) != 6 or any(
            not tool.annotations or not tool.annotations.read_only_hint for tool in listed.tools
        ):
            raise ValueError("읽기 전용 MCP 미리보기 도구 집합과 일치하지 않습니다.")
        dataset = await client.call_tool("get_dataset", {"dataset_id": dataset_id})
        card = await client.call_tool("get_fitness_card", {"dataset_id": dataset_id})
        if dataset.is_error or card.is_error:
            raise ValueError("해당 데이터셋의 카탈로그와 카드를 조회할 수 없습니다.")
        if dataset.structured_content is None or card.structured_content is None:
            raise ValueError("구조화된 카탈로그와 카드 응답이 없습니다.")
        if dataset.structured_content.get("dataset_id") != dataset_id:
            raise ValueError("요청한 데이터셋과 MCP 응답이 일치하지 않습니다.")
        result = operation_contract(dataset.structured_content, card.structured_content, sequence)
        return {"read_only": True, "tool_count": len(listed.tools), "contract": result}


def main() -> None:
    parser = KoreanArgumentParser(
        description="MCP 카드에서 기능 문서의 항목 정의 한 개를 조회합니다."
    )
    parser.add_argument("--repository-root", type=Path, required=True, help="로컬 카드 저장소")
    parser.add_argument("--dataset-id", required=True, help="카탈로그 데이터셋 ID")
    parser.add_argument("--operation-sequence", required=True, help="해당 데이터셋의 기능 ID")
    args = parser.parse_args()
    try:
        result = asyncio.run(
            query(args.repository_root.resolve(), args.dataset_id, args.operation_sequence)
        )
    except ValueError as exc:
        parser.exit(1, f"오류: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
