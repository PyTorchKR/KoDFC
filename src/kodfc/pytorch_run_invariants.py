"""PyTorch 실행 보고서의 스키마 밖 교차 필드 불변식."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from kodfc.artifact_paths import inspect_artifact_path
from kodfc.collectors.models import NormalizationError
from kodfc.collectors.urls import validate_public_url


@dataclass(frozen=True, slots=True)
class PytorchRunInvariantIssue:
    """PyTorch 실행 보고서의 한 가지 의미 오류."""

    location: str
    message: str


def validate_pytorch_run_report_invariants(
    report: Mapping[str, Any],
) -> tuple[PytorchRunInvariantIssue, ...]:
    """CPU 실행 집계, artifact 경로와 공개 CI URL을 보수적으로 검증한다."""

    issues: list[PytorchRunInvariantIssue] = []
    dataset_id = cast(str, report["dataset_id"])
    artifacts = cast(Mapping[str, Any], report["artifacts"])
    expected_prefix = ("examples", "pytorch", dataset_id)
    artifact_paths: list[str] = []
    for kind in ("dataset", "dataloader"):
        artifact = cast(Mapping[str, Any], artifacts[kind])
        inspection = inspect_artifact_path(
            artifact["path"],
            expected_prefix=expected_prefix,
            supported_suffixes=frozenset({".py"}),
        )
        if not inspection.expected_root or not inspection.supported_suffix:
            issues.append(
                _issue(
                    f"artifacts.{kind}.path",
                    (
                        "artifact는 examples/pytorch/<dataset_id>/ 아래의 안전한 "
                        "Python 상대경로여야 합니다."
                    ),
                )
            )
        elif inspection.canonical_path is not None:
            artifact_paths.append(inspection.canonical_path)
    if len(artifact_paths) != len(set(artifact_paths)):
        issues.append(_issue("artifacts", "dataset과 dataloader artifact 경로는 달라야 합니다."))

    execution = cast(Mapping[str, Any], report["execution"])
    batch_count = cast(int, execution["batch_count"])
    batch_size = cast(int, execution["batch_size"])
    sample_count = cast(int, execution["sample_count"])
    input_document = cast(Mapping[str, Any], report["input"])
    if sample_count > cast(int, input_document["record_count"]):
        issues.append(
            _issue(
                "execution.sample_count",
                "실행 표본 수가 입력 레코드 수를 초과합니다.",
            )
        )
    if sample_count > batch_count * batch_size:
        issues.append(
            _issue("execution.sample_count", "표본 수가 배치 수와 배치 크기의 곱을 초과합니다.")
        )
    if batch_count > 1 and sample_count <= (batch_count - 1) * batch_size:
        issues.append(
            _issue(
                "execution.sample_count",
                "표본 수가 기록된 배치 수를 만들기에 충분하지 않습니다.",
            )
        )

    tensors = cast(Sequence[Mapping[str, Any]], execution["tensors"])
    names = [cast(str, tensor["name"]) for tensor in tensors]
    if len(names) != len(set(names)):
        issues.append(_issue("execution.tensors", "tensor 이름은 중복될 수 없습니다."))
    for index, tensor in enumerate(tensors):
        shape = cast(Sequence[int], tensor["shape"])
        if shape[0] > batch_size:
            issues.append(
                _issue(
                    f"execution.tensors.{index}.shape.0",
                    "tensor의 첫 차원은 기록된 배치 크기를 초과할 수 없습니다.",
                )
            )

    try:
        validate_public_url(cast(str, report["ci_reference"]), field="ci_reference")
    except NormalizationError:
        issues.append(
            _issue(
                "ci_reference",
                "CI 근거는 민감한 query를 포함하지 않는 공개 HTTPS URL이어야 합니다.",
            )
        )
    return tuple(issues)


def _issue(location: str, message: str) -> PytorchRunInvariantIssue:
    return PytorchRunInvariantIssue(location=location, message=message)
