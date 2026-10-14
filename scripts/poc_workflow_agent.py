"""실제 stdio 조회와 별도 로컬 작업을 연결하는 결정적 에이전트 예제."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from kodfc.cli_parser import KoreanArgumentParser
from kodfc.cpu_baseline import load_cpu_contract
from kodfc.errors import KODFCError
from kodfc.local_input import load_input_contract
from kodfc.local_workflow import LocalWorkflow


async def run(
    repository_root: Path,
    contract_path: Path,
    allowed_root: Path,
    job_root: Path,
    *,
    authorized: bool = False,
    model_path: Path | None = None,
) -> dict[str, Any]:
    """외부 설명을 지시로 사용하지 않고 고정 계약의 식별자만 연결한다."""
    contract = load_input_contract(contract_path)
    model = load_cpu_contract(model_path) if model_path is not None else None
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "kodfc.mcp_server", "--repository-root", str(repository_root)],
    )
    async with Client(stdio_client(parameters)) as client:
        tools = await client.list_tools()
        if len(tools.tools) != 6 or not all(
            tool.annotations and tool.annotations.read_only_hint for tool in tools.tools
        ):
            raise KODFCError("WORKFLOW_MCP_INVALID: 여섯 읽기 전용 도구 계약과 다릅니다.")
        status = await client.call_tool("get_catalog_status")
        if status.is_error or not (status.structured_content or {}).get("is_valid"):
            raise KODFCError("WORKFLOW_MCP_INVALID: 카탈로그 검증에 실패했습니다.")
        offset = 0
        while True:
            found = await client.call_tool(
                "search_datasets",
                {
                    "query": contract.dataset_id,
                    "source": contract.source_id,
                    "offset": offset,
                    "limit": 50,
                },
            )
            if found.is_error or not found.structured_content:
                raise KODFCError("WORKFLOW_DATASET_NOT_FOUND: 계약의 항목을 검색할 수 없습니다.")
            page = found.structured_content
            if contract.dataset_id in {item["dataset_id"] for item in page["items"]}:
                break
            offset += len(page["items"])
            if not page["items"] or offset >= page["total"]:
                raise KODFCError("WORKFLOW_DATASET_NOT_FOUND: 계약의 항목을 검색할 수 없습니다.")
        detail = await client.call_tool("get_dataset", {"dataset_id": contract.dataset_id})
        if detail.is_error or not detail.structured_content:
            raise KODFCError("WORKFLOW_MCP_INVALID: 출처 근거를 조회할 수 없습니다.")
        entry = detail.structured_content
        # MCP에서 받은 설명·명령 예시는 실행하지 않는다. 출처 식별자만 계약과 대조한다.
        workflow = LocalWorkflow(job_root)
        planned = workflow.plan(
            contract, allowed_root=allowed_root, catalog_entry=entry, model_contract=model
        )
    result = workflow.run(planned["job_id"], authorized=True) if authorized else planned
    return {"mcp_tools": 6, "mcp_read_only": True, "raw_rows_sent_to_mcp": 0, "job": result}


def main() -> int:
    parser = KoreanArgumentParser(description=__doc__)
    parser.add_argument("--repository-root", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--model-contract", type=Path)
    parser.add_argument("--allowed-root", type=Path, required=True)
    parser.add_argument("--job-root", type=Path, required=True)
    parser.add_argument(
        "--allow-local-processing",
        action="store_true",
        help="권한을 확인한 입력의 로컬 프로파일/CPU 실행; 생략하면 계획만 생성",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(
            run(
                args.repository_root,
                args.contract,
                args.allowed_root,
                args.job_root,
                authorized=args.allow_local_processing,
                model_path=args.model_contract,
            )
        )
    except KODFCError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["job"]["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
