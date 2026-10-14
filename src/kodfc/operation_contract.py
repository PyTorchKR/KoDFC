"""Fitness Card의 기능 문서 관측을 실행 없는 에이전트 입력으로 투영한다."""

from __future__ import annotations

from typing import Any

from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object

_HEADERS = ["항목명(국문)", "항목명(영문)", "항목크기", "항목구분", "항목설명"]


def operation_contract(
    entry: dict[str, Any], card: dict[str, Any], operation_sequence: str
) -> dict[str, Any]:
    """같은 데이터셋의 근거가 있는 문서 한 개만 반환한다. 표시값은 해석하지 않는다."""
    try:
        if card["dataset_id"] != entry["dataset_id"]:
            raise ValueError
        source = entry["source"]
        native_id = source["source_dataset_id"]
        if not isinstance(native_id, str) or not native_id or not operation_sequence:
            raise ValueError
        observations = [
            value
            for value in card["data_profile"]["observations"]
            if value["name"] == "official_operation_documentation"
        ]
        if len(observations) != 1:
            raise ValueError
        observation = observations[0]
        payload = observation["value"]
        if not isinstance(payload, str) or len(payload.encode("utf-8")) > 1024 * 1024:
            raise ValueError
        documents = loads_finite_json(payload, object_pairs_hook=unique_json_object)
        ensure_document_depth(documents, max_depth=20)
        if not isinstance(documents, list) or not 1 <= len(documents) <= 1000:
            raise ValueError
        sequences = set()
        selected = None
        for document in documents:
            sequence = document["operation_sequence"]
            if (
                not isinstance(sequence, str)
                or not sequence
                or sequence in sequences
                or document["source_dataset_id"] != native_id
                or document["source_url"] != source["dataset_url"]
            ):
                raise ValueError
            sequences.add(sequence)
            if sequence == operation_sequence:
                selected = document
        if selected is None:
            raise ValueError

        references = observation["evidence_refs"]
        evidence = [value for value in card["review"]["evidence"] if value["id"] in references]
        if not references or len(set(references)) != len(references):
            raise ValueError
        if len(evidence) != len(references) or {value["id"] for value in evidence} != set(
            references
        ):
            raise ValueError
        if (
            not isinstance(selected["operation_label"], str)
            or not isinstance(selected["observed_at"], str)
            or not isinstance(selected["headings"], list)
            or not selected["headings"]
            or not all(isinstance(value, str) for value in selected["headings"])
            or selected["headings"][-2:]
            != ["요청변수(Request Parameter)", "출력결과(Response Element)"]
        ):
            raise ValueError
        tables = selected["parameter_tables"]
        if not isinstance(tables, list) or len(tables) != 2:
            raise ValueError
        parameters = []
        for table in tables:
            if table["headers"] != _HEADERS or not isinstance(table["rows"], list):
                raise ValueError
            rows = []
            for row in table["rows"]:
                if (
                    not isinstance(row, list)
                    or len(row) != 5
                    or not all(isinstance(value, str) for value in row)
                ):
                    raise ValueError
                rows.append(
                    dict(
                        zip(
                            (
                                "name_ko",
                                "name_en",
                                "size_display",
                                "requirement_display",
                                "description",
                            ),
                            row,
                            strict=True,
                        )
                    )
                )
            parameters.append(rows)
        addresses = [
            value["value"] for value in selected["metadata"] if value["label"] == "요청주소"
        ]
        if len(addresses) != 1 or not isinstance(addresses[0], str):
            raise ValueError
    except (KeyError, IndexError, TypeError, ValueError, RecursionError) as exc:
        raise ValueError("같은 데이터셋의 기능 문서·항목 정의·근거를 확인할 수 없습니다.") from exc

    return {
        "format_version": "0.1.0",
        "scope": "documentation_only",
        "dataset_id": entry["dataset_id"],
        "source": source,
        "operation_sequence": operation_sequence,
        "operation_label": selected["operation_label"],
        "document_heading": selected["headings"][0],
        "observed_at": selected["observed_at"],
        "request": {
            "address_display": addresses[0],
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
