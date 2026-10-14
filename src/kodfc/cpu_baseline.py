"""입력 계약이 고정된 단변량 CSV 시계열의 로컬 CPU 실행 예제."""

from __future__ import annotations

import csv
import io
import math
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

from kodfc.errors import KODFCError
from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object
from kodfc.schema_store import load_schema
from kodfc.secure_io import read_repository_file


def load_cpu_contract(path: Path) -> dict[str, Any]:
    """크기가 제한된 로컬 모델 계약을 읽는다."""
    _, raw, error = read_repository_file(path.parent, (path.name,), max_bytes=64 * 1024)
    try:
        if error or raw is None:
            raise ValueError
        document = loads_finite_json(raw, object_pairs_hook=unique_json_object)
        ensure_document_depth(document, max_depth=12)
        return validate_cpu_contract(document)
    except (ValueError, RecursionError):
        raise KODFCError("CPU_CONTRACT_INVALID: 모델 계약을 안전하게 읽을 수 없습니다.") from None


def validate_cpu_contract(document: object) -> dict[str, Any]:
    """모델·열·단위·분할을 선언한다. 임의 코드·모듈·명령은 받지 않는다."""
    validator = Draft202012Validator(load_schema("cpu-baseline"))
    if next(validator.iter_errors(document), None) is not None:
        raise KODFCError("CPU_CONTRACT_INVALID: CPU 모델 입력 계약이 올바르지 않습니다.")
    value = cast(dict[str, Any], document)
    if (
        value["feature_column"] == value["target_column"]
        or value["training_rows"] >= value["expected_rows"]
    ):
        raise KODFCError("CPU_CONTRACT_INVALID: 입력 열과 학습·평가 분할을 확인하세요.")
    return {
        **value,
        "expected_rows": int(value["expected_rows"]),
        "training_rows": int(value["training_rows"]),
    }


def evaluate_cpu_baseline(data: bytes, contract: object) -> dict[str, Any]:
    """앞 구간만으로 선형 추세를 학습하고 뒤 구간의 MAE를 계산한다."""
    model = validate_cpu_contract(contract)
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader)
        if len(header) != len(set(header)) or set(header) != {
            model["feature_column"],
            model["target_column"],
        }:
            raise ValueError
        feature = header.index(model["feature_column"])
        target = header.index(model["target_column"])
        pairs: list[tuple[float, float]] = []
        for row in reader:
            if len(row) != 2 or len(pairs) >= model["expected_rows"]:
                raise ValueError
            x, y = float(row[feature]), float(row[target])
            if not math.isfinite(x) or not math.isfinite(y) or (pairs and x <= pairs[-1][0]):
                raise ValueError
            pairs.append((x, y))
        if len(pairs) != model["expected_rows"]:
            raise ValueError
        training, evaluation = pairs[: model["training_rows"]], pairs[model["training_rows"] :]
        mean_x = math.fsum(x for x, _ in training) / len(training)
        mean_y = math.fsum(y for _, y in training) / len(training)
        variance = math.fsum((x - mean_x) ** 2 for x, _ in training)
        slope = math.fsum((x - mean_x) * (y - mean_y) for x, y in training) / variance
        intercept = mean_y - slope * mean_x
        mae = math.fsum(abs(y - (intercept + slope * x)) for x, y in evaluation) / len(evaluation)
        if not all(math.isfinite(value) for value in (slope, intercept, mae)):
            raise ValueError
    except (UnicodeError, csv.Error, StopIteration, ValueError, ArithmeticError):
        raise KODFCError(
            "CPU_INPUT_INVALID: UTF-8 CSV의 열·유한 수치·시점 순서·행 수가 계약과 다릅니다."
        ) from None
    return {
        "format_version": "0.1.0",
        "recipe": "linear_time_trend",
        "device": "cpu",
        "training_rows": len(training),
        "evaluation_rows": len(evaluation),
        "fit_uses_evaluation_rows": False,
        "slope": slope,
        "intercept": intercept,
        "mae": mae,
        "feature_unit": model["feature_unit"],
        "target_unit": model["target_unit"],
        "units_verified": False,
        "fitness": "not_assessed",
        "publication_approved": False,
        "limitations": [
            "한 시계열의 고정 분할 실행이며 운영 적합성이나 종합 품질 점수가 아닙니다."
        ],
    }
