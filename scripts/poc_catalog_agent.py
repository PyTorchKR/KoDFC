"""로컬 MCP stdio로 여러 목록 snapshot을 조회하는 결정적 에이전트 클라이언트 PoC."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from time import perf_counter
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from kodfc.cli_parser import KoreanArgumentParser
from kodfc.inventory_manifest import report_snapshots, snapshot_scope
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object
from kodfc.mcp_contract import parse_tool_error
from kodfc.secure_io import read_repository_file


def index_scope(index_root: Path) -> dict[str, Any]:
    """클라이언트 관측을 완료 manifest에 묶는다. DB 검증은 MCP 서버가 수행한다."""
    _, raw, error = read_repository_file(index_root, ("manifest.json",), max_bytes=4 * 1024**2)
    if error or raw is None:
        raise RuntimeError("색인의 완료 manifest를 읽을 수 없습니다.")
    try:
        manifest = loads_finite_json(raw, object_pairs_hook=unique_json_object)
        ensure_document_depth(manifest, max_depth=40)
        if (
            not isinstance(manifest, dict)
            or manifest["kind"] != "kodfc-inventory-index"
            or manifest["format_version"] != "0.1.0"
            or manifest["status"] != "complete"
            or any(
                type(manifest[key]) is not int or manifest[key] < 0
                for key in ("records", "snapshots")
            )
        ):
            raise ValueError
        return {
            **{key: manifest[key] for key in ("records", "snapshots", "built_at", "database")},
            "manifest_sha256": hashlib.sha256(raw).hexdigest(),
            "provider_catalog_coverage": "not_assessed",
        }
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise RuntimeError("색인의 완료 manifest 형식이 유효하지 않습니다.") from exc


async def reference_card(client: Any, entry: dict[str, Any]) -> dict[str, Any]:
    """같은 출처·원본 ID에 대한 별도 검토문서를 조회하며 입력 검증으로 승격하지 않는다."""
    response = await client.call_tool("get_dataset", {"dataset_id": entry["dataset_id"]})
    if response.is_error or response.structured_content is None:
        return {"status": "reference_dataset_unavailable"}
    reference = response.structured_content
    source, reference_source = entry["source"], reference["source"]
    native_ids = (source.get("source_dataset_id"), reference_source.get("source_dataset_id"))
    if (
        any(not isinstance(value, str) or not value.strip() for value in native_ids)
        or entry["dataset_id"] != reference["dataset_id"]
        or source["id"] != reference_source["id"]
        or native_ids[0] != native_ids[1]
    ):
        return {"status": "reference_identity_not_verified"}
    relation = {
        "match_basis": "catalog_dataset_id_source_id_and_native_id",
        "snapshot_dataset_url": source["dataset_url"],
        "reference_dataset_url": reference_source["dataset_url"],
        "url_strings_equal": source["dataset_url"] == reference_source["dataset_url"],
        "input_version_match": "not_assessed",
    }
    if not reference.get("card_path"):
        return {"status": "reference_card_not_available", **relation}
    card = await client.call_tool("get_fitness_card", {"dataset_id": entry["dataset_id"]})
    if card.is_error or card.structured_content is None:
        return {"status": "reference_card_unavailable", **relation}
    return {"status": "reference_card_available", **relation, "card": card.structured_content}


async def card_references(
    repository_root: Path, entries: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "kodfc.mcp_server", "--repository-root", str(repository_root)],
    )
    async with Client(stdio_client(parameters)) as client:
        tools = await client.list_tools()
        if len(tools.tools) != 6 or not all(
            tool.annotations and tool.annotations.read_only_hint for tool in tools.tools
        ):
            raise RuntimeError("참조 서버의 읽기 전용 MCP 계약이 일치하지 않습니다.")
        status = await client.call_tool("get_catalog_status")
        if (
            status.is_error
            or not status.structured_content
            or not status.structured_content.get("is_valid")
        ):
            return [{"status": "reference_catalog_invalid"} for _ in entries]
        return [await reference_card(client, entry) for entry in entries]


async def inspect_catalog(
    repository_root: Path,
    query: str,
    card_repository_root: Path | None = None,
    *,
    expected_scope: dict[str, Any] | None = None,
    is_index: bool = False,
    source: str | None = None,
) -> dict[str, Any]:
    started = perf_counter()
    read_scope = index_scope if is_index else snapshot_scope
    scope = read_scope(repository_root)
    if expected_scope is not None and scope != expected_scope:
        raise RuntimeError("보고서 선택 이후 snapshot이 변경되었습니다.")
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "kodfc.mcp_server",
            "--inventory-index" if is_index else "--repository-root",
            str(repository_root),
        ],
    )
    async with Client(stdio_client(parameters)) as client:
        tools = await client.list_tools()
        if len(tools.tools) != 6 or not all(
            tool.annotations and tool.annotations.read_only_hint for tool in tools.tools
        ):
            raise RuntimeError("예상한 읽기 전용 MCP 계약과 다릅니다.")
        status = await client.call_tool("get_catalog_status")
        if status.is_error or not status.structured_content:
            raise RuntimeError("카탈로그 상태 조회 실패")
        if not status.structured_content.get("is_valid"):
            raise RuntimeError("카탈로그 검증 실패")
        if is_index and status.structured_content["dataset_count"] != scope["records"]:
            raise RuntimeError("색인 manifest와 서버의 건수가 다릅니다.")
        search_args: dict[str, Any] = {"query": query, "limit": 3}
        if source is not None:
            search_args["source"] = source
        search = await client.call_tool("search_datasets", search_args)
        error = parse_tool_error(_content_text(search.content)) if search.is_error else None
        if error is not None and error["code"] == "INVALID_FILTER":
            # 계약 v0.2는 등록부에 없는 출처를 오류로 알린다. 이 PoC에서는 일치 0건이다.
            found: dict[str, Any] = {"items": [], "total": 0}
        elif search.is_error or search.structured_content is None:
            raise RuntimeError("카탈로그 검색 실패")
        else:
            found = search.structured_content
        checked = []
        for item in found["items"]:
            detail = await client.call_tool("get_dataset", {"dataset_id": item["dataset_id"]})
            if detail.is_error or detail.structured_content is None:
                raise RuntimeError("식별자 기반 상세 조회 실패")
            entry = detail.structured_content
            checked.append(
                {
                    "dataset_id": entry["dataset_id"],
                    "name": entry["name"],
                    "source": entry["source"],
                    "access": entry["access"],
                    "license": entry["license"],
                    "status": entry["status"],
                    "fitness": "not_assessed",
                    "model_execution": "not_executed",
                }
            )
        prompt = await client.get_prompt(
            "plan_dataset_selection",
            arguments={"project_goal": query},
        )
        if not prompt.messages:
            raise RuntimeError("에이전트 절차 prompt 조회 실패")
        if read_scope(repository_root) != scope:
            raise RuntimeError("MCP 조회 중 snapshot이 변경되었습니다.")
        result = {
            "inventory_index" if is_index else "repository_root": str(repository_root),
            "input_index" if is_index else "input_snapshot": scope,
            "query": query,
            "matches_in_index" if is_index else "matches_in_shard": found["total"],
            "examples": checked,
            "tool_count": len(tools.tools),
            "prompt_checked": True,
            "seconds": round(perf_counter() - started, 3),
        }
        if is_index:
            result["source_filter"] = source
    if card_repository_root is not None:
        try:
            references = await asyncio.wait_for(card_references(card_repository_root, checked), 30)
        except TimeoutError:
            references = [{"status": "reference_timeout"} for _ in checked]
        except Exception:
            # 참조 실패가 이미 검증된 snapshot 검색 결과를 없애지 않도록 구분한다.
            references = [{"status": "reference_server_unavailable"} for _ in checked]
        for entry, reference in zip(checked, references, strict=True):
            entry["reference_card"] = reference
        result["card_repository_root"] = str(card_repository_root)
        result["seconds"] = round(perf_counter() - started, 3)
        if read_scope(repository_root) != scope:
            raise RuntimeError("카드 참조 중 snapshot이 변경되었습니다.")
    return result


def main() -> None:
    parser = KoreanArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--repository-root", action="append", type=Path)
    inputs.add_argument("--inventory-index", type=Path, help="완료한 단일 로컬 검색 색인")
    inputs.add_argument(
        "--inventory-report",
        action="append",
        type=Path,
        help="이 저장소 안의 수집 보고서 (반복 가능)",
    )
    parser.add_argument("--source", action="append", help="출처 ID (보고서에서만 반복 가능)")
    parser.add_argument("--query", required=True)
    parser.add_argument(
        "--card-repository-root", type=Path, help="기존 카드를 별도로 참조할 로컬 저장소 루트"
    )
    args = parser.parse_args()
    if args.source and not (args.inventory_report or args.inventory_index):
        parser.error("--source는 --inventory-report 또는 --inventory-index와 함께 사용해야 합니다.")
    card_root = args.card_repository_root.resolve() if args.card_repository_root else None
    if args.inventory_index:
        if args.source and len(args.source) != 1:
            parser.error("색인 조회에서는 --source를 하나만 지정하세요.")
        result = asyncio.run(
            asyncio.wait_for(
                inspect_catalog(
                    args.inventory_index.resolve(),
                    args.query,
                    card_root,
                    is_index=True,
                    source=args.source[0] if args.source else None,
                ),
                150 if card_root else 120,
            )
        )
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return
    snapshots = (
        report_snapshots(Path(__file__).resolve().parents[1], args.inventory_report, args.source)
        if args.inventory_report
        else [(root.resolve(), None) for root in args.repository_root]
    )
    # 보고서 선택은 snapshot별로 실행하고 전체 검색은 --inventory-index를 사용한다.
    for root, expected_scope in snapshots:
        result = asyncio.run(
            asyncio.wait_for(
                inspect_catalog(root, args.query, card_root, expected_scope=expected_scope),
                150 if card_root else 120,
            )
        )
        print(json.dumps(result, ensure_ascii=False), flush=True)


def _content_text(content: list[Any]) -> str:
    return " ".join(getattr(item, "text", "") for item in content)


if __name__ == "__main__":
    main()
