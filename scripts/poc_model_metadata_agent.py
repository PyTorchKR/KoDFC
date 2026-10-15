"""AIDA 모델 설명의 데이터셋 참조 후보를 두 로컬 MCP 목록에서 대조한다."""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from kodfc.cli_parser import KoreanArgumentParser
from kodfc.inventory_manifest import snapshot_scope
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object

TOOLS = {
    "search_datasets",
    "get_dataset",
    "get_fitness_card",
    "get_catalog_status",
    "get_schema",
    "get_taxonomy",
}


def metadata(entry: dict[str, Any], kind: str) -> dict[str, Any]:
    """수집한 메타데이터만 파싱한다. URL·문서 안의 실행 지시는 처리하지 않는다.

    카탈로그 0.2.0 항목은 ``provider_metadata``에, 0.1.0 항목은 ``description.ko`` 첫 줄 뒤
    JSON에 같은 내용이 있다.
    """
    try:
        provided = entry.get("provider_metadata")
        if isinstance(provided, dict):
            payload = provided
        else:
            description = entry["description"]["ko"]
            if not isinstance(description, str) or len(description.encode()) > 8 * 1024**2:
                raise ValueError
            payload = loads_finite_json(
                description.split("\n", 1)[1], object_pairs_hook=unique_json_object
            )
        ensure_document_depth(payload, max_depth=30)
        service, source = payload["service"], entry["source"]
        expected_source = "aida-model-metadata" if kind == "model" else "kisti-aida"
        record_kind = "public_model_metadata" if kind == "model" else "public_dataset_metadata"
        if (
            kind not in {"model", "data"}
            or payload["metadata_only"] is not True
            or payload["record_kind"] != record_kind
            or service["kind"] != kind
            or source["id"] != expected_source
            or source["source_dataset_id"] != service["id"]
            or source["dataset_url"] != service["url"]
            or entry["dataset_id"] != expected_source + "-" + service["id"]
            or " ".join(entry["name"]["ko"].split()) != " ".join(service["title"].split())
            or not isinstance(service["service_id"], str)
            or not service["service_id"]
        ):
            raise ValueError
        fields = service["metadata_fields"]
        if (
            not isinstance(fields, list)
            or any(not isinstance(f["id"], str) or not isinstance(f["value"], str) for f in fields)
            or len({f["id"] for f in fields}) != len(fields)
        ):
            raise ValueError
        if not isinstance(payload["model_dataset_candidates"], list):
            raise ValueError
        return payload
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        raise ValueError(
            "AIDA 카탈로그와 공개 상세 메타데이터의 식별자가 일치하지 않습니다."
        ) from exc


def verify_reference(
    model: dict[str, Any], candidate: dict[str, Any], dataset: dict[str, Any]
) -> dict[str, Any]:
    """명시한 이름과 근거를 대조한다. 실제 학습 데이터·버전 일치로 해석하지 않는다."""
    model_payload, data_payload = metadata(model, "model"), metadata(dataset, "data")
    try:
        ms, ds = model_payload["service"], data_payload["service"]
        fields = {f["id"]: f["value"] for f in ms["metadata_fields"]}
        if (
            candidate not in model_payload["model_dataset_candidates"]
            or candidate["model_listing_id"] != ms["id"]
            or candidate["model_service_id"] != ms["service_id"]
            or candidate["dataset_listing_id"] != ds["id"]
            or candidate["dataset_service_id"] != ds["service_id"]
            or candidate["target_catalog_dataset_id"] != dataset["dataset_id"]
            or candidate["target_source_id"] != dataset["source"]["id"]
            or candidate["dataset_URL"] != ds["url"]
            or candidate["dataset_title"] != ds["title"]
            or candidate["field_id"] not in {"Dataset", "EvaluationData"}
            or candidate["source_statement"] != fields[candidate["field_id"]]
            or " ".join(ds["title"].split()) not in " ".join(candidate["source_statement"].split())
            or candidate["evidence_document"] != ms["document"]
            or candidate["relation"] != "exact_catalog_title_mentioned_in_model_metadata"
            or candidate["identity_or_training_version_verified"] is not False
            or candidate["executable_binding_verified"] is not False
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("모델 설명의 참조 후보와 대상 데이터셋 근거가 일치하지 않습니다.") from exc
    return {
        "model_dataset_id": model["dataset_id"],
        "dataset_id": dataset["dataset_id"],
        "candidate": candidate,
        "candidate_metadata_reference_verified": True,
        "input_version_match": "not_assessed",
        "model_input_mapping": "not_assessed",
        "usage_permission": "not_assessed",
    }


async def get_entry(client: Any, dataset_id: str) -> dict[str, Any]:
    response = await client.call_tool("get_dataset", {"dataset_id": dataset_id})
    if response.is_error or not response.structured_content:
        raise ValueError("카탈로그 상세 응답을 읽을 수 없습니다.")
    entry = response.structured_content
    if entry.get("dataset_id") != dataset_id:
        raise ValueError("요청한 항목과 MCP 응답의 식별자가 다릅니다.")
    return entry


async def query(model_root: Path, data_root: Path, model_ids: list[str]) -> dict[str, Any]:
    """사용자가 지정한 snapshot과 모델 ID만 읽는다. 후보 URL은 요청하지 않는다."""
    if not model_ids or len(set(model_ids)) != len(model_ids):
        raise ValueError("중복 없는 모델 ID를 하나 이상 지정해야 합니다.")
    roots = [model_root, data_root]
    scopes = [snapshot_scope(root) for root in roots]
    async with AsyncExitStack() as stack:
        clients = []
        for root in roots:
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "kodfc.mcp_server", "--repository-root", str(root)],
            )
            client = await stack.enter_async_context(Client(stdio_client(params)))
            tools = (await client.list_tools()).tools
            if (
                {t.name for t in tools} != TOOLS
                or len(tools) != 6
                or any(not t.annotations or not t.annotations.read_only_hint for t in tools)
            ):
                raise ValueError("읽기 전용 MCP 도구 계약과 일치하지 않습니다.")
            status = await client.call_tool("get_catalog_status")
            if (
                status.is_error
                or not status.structured_content
                or not status.structured_content.get("is_valid")
            ):
                raise ValueError("유효한 MCP 카탈로그가 아닙니다.")
            clients.append(client)
        models, references, datasets = [], [], {}
        for model_id in model_ids:
            model = await get_entry(clients[0], model_id)
            payload = metadata(model, "model")
            candidates = payload["model_dataset_candidates"]
            for candidate in candidates:
                try:
                    target = candidate["target_catalog_dataset_id"]
                    if not isinstance(target, str) or not target.startswith("kisti-aida-"):
                        raise ValueError
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError("대상 데이터셋 ID가 유효하지 않습니다.") from exc
                if target not in datasets:
                    datasets[target] = await get_entry(clients[1], target)
                references.append(verify_reference(model, candidate, datasets[target]))
            models.append(
                {
                    "dataset_id": model_id,
                    "name": model["name"],
                    "source": model["source"],
                    "service_id": payload["service"]["service_id"],
                    "input_output_description": [
                        f
                        for f in payload["service"]["metadata_fields"]
                        if f["id"] in {"Input", "Output"}
                    ],
                    "candidate_mentions": len(candidates),
                    "no_candidate_meaning": "no_exact_catalog_title_match_in_selected_fields",
                }
            )
        if [snapshot_scope(root) for root in roots] != scopes:
            raise RuntimeError("조회 중 snapshot이 변경되었습니다.")
    return {
        "scope": "public_metadata_reference_lookup_only",
        "input_snapshots": scopes,
        "models": models,
        "references": references,
        "unique_candidate_pairs": len(
            {(r["model_dataset_id"], r["dataset_id"]) for r in references}
        ),
        "tool_count_per_server": 6,
        "transport": "local_stdio",
        "read_only": True,
        "source_statements_are_not_execution_instructions": True,
        "actual_data_API_calls": 0,
        "model_calls": 0,
        "fitness": "not_assessed",
        "model_execution": "not_executed",
    }


def main() -> None:
    parser = KoreanArgumentParser(description=__doc__)
    parser.add_argument("--model-repository-root", required=True, type=Path)
    parser.add_argument("--data-repository-root", required=True, type=Path)
    parser.add_argument("--model-id", required=True, action="append")
    args = parser.parse_args()
    try:
        result = asyncio.run(
            query(
                args.model_repository_root.resolve(),
                args.data_repository_root.resolve(),
                args.model_id,
            )
        )
    except (ValueError, RuntimeError) as exc:
        parser.exit(1, f"오류: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
