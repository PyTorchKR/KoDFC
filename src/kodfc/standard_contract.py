"""표준데이터의 공개 문서 관측을 실행 없는 입력·출력 정의로 투영한다."""

from __future__ import annotations

from typing import Any

from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object


def standard_contract(entry: dict[str, Any], card: dict[str, Any]) -> dict[str, Any]:
    """같은 데이터셋의 출처·구역·근거를 검사하고 항목 표시값을 그대로 반환한다."""
    try:
        if card["dataset_id"] != entry["dataset_id"]:
            raise ValueError
        observations = [
            value
            for value in card["data_profile"]["observations"]
            if value["name"] == "official_standard_parameter_documentation"
        ]
        if len(observations) != 1:
            raise ValueError
        observation = observations[0]
        payload = observation["value"]
        if not isinstance(payload, str) or len(payload.encode("utf-8")) > 1024 * 1024:
            raise ValueError
        document = loads_finite_json(payload, object_pairs_hook=unique_json_object)
        ensure_document_depth(document, max_depth=20)
        source = entry["source"]
        if (
            not isinstance(document, dict)
            or document["dataset_id"] != entry["dataset_id"]
            or document["source_dataset_id"] != source["source_dataset_id"]
            or document["source_url"] != source["dataset_url"]
            or not isinstance(document["title"], str)
            or not isinstance(document["observed_at"], str)
            or not isinstance(document["request_address_display"], str)
        ):
            raise ValueError
        tables = document["parameter_tables"]
        if not isinstance(tables, list) or len(tables) != 2:
            raise ValueError
        parameters = []
        for table, heading in zip(
            tables,
            ["요청변수(Request Parameter)", "출력결과(Response Element)"],
            strict=True,
        ):
            if (
                table["headers"] != ["항목명(국문)", "항목설명"]
                or table["section_headings"] != [heading]
                or table["discarded_headers"] != ["샘플데이터"]
                or not isinstance(table["rows"], list)
            ):
                raise ValueError
            rows = []
            for row in table["rows"]:
                if (
                    not isinstance(row, dict)
                    or set(row) != {"item_display", "description"}
                    or not all(isinstance(value, str) for value in row.values())
                ):
                    raise ValueError
                rows.append(dict(row))
            parameters.append(rows)
        references = observation["evidence_refs"]
        evidence = [value for value in card["review"]["evidence"] if value["id"] in references]
        if (
            not references
            or len(set(references)) != len(references)
            or len(evidence) != len(references)
            or {value["id"] for value in evidence} != set(references)
        ):
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError, RecursionError) as exc:
        raise ValueError("같은 데이터셋의 표준 항목 문서·구역·근거를 확인할 수 없습니다.") from exc

    return {
        "format_version": "0.1.0",
        "scope": "documentation_only",
        "dataset_id": entry["dataset_id"],
        "source": source,
        "title": document["title"],
        "observed_at": document["observed_at"],
        "item_column_label": "항목명(국문)",
        "request": {
            "address_display": document["request_address_display"],
            "method": "not_assessed",
            "parameters": parameters[0],
        },
        "response": {"parameters": parameters[1]},
        "evidence": evidence,
        "fitness": "not_assessed",
        "model_input_mapping": "not_assessed",
        "service_execution": "not_executed",
        "model_execution": "not_executed",
    }
