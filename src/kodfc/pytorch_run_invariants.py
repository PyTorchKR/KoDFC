"""PyTorch 실행 보고서의 스키마 밖 교차 필드 불변식."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from kodfc.artifact_paths import inspect_artifact_path
from kodfc.program.evidence_references import (
    is_ci_run_reference,
    is_pull_request_reference,
    is_repository_reference,
    reference_matches_repository,
)

_HASHED_LABEL = re.compile(r"^sha256:[a-f0-9]{64}$")
_OPAQUE_LABEL = re.compile(r"^opaque:label-[1-9][0-9]{0,9}$")
_AUTHORIZED_RUN_SCOPES = frozenset({"authorized_local_sample", "authorized_full_dataset"})
_DTYPES_BY_VALUE_KIND = {
    "boolean": frozenset({"torch.bool"}),
    "integer": frozenset(
        {
            "torch.uint8",
            "torch.uint16",
            "torch.uint32",
            "torch.uint64",
            "torch.int8",
            "torch.int16",
            "torch.int32",
            "torch.int64",
        }
    ),
    "floating": frozenset({"torch.bfloat16", "torch.float16", "torch.float32", "torch.float64"}),
}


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
    observed_batch_size = cast(int, execution["observed_batch_size"])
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
    if observed_batch_size > min(batch_size, sample_count):
        issues.append(
            _issue(
                "execution.observed_batch_size",
                "관측 batch 크기는 설정 batch 크기와 실행 표본 수를 초과할 수 없습니다.",
            )
        )

    tensors = cast(Sequence[Mapping[str, Any]], execution["tensors"])
    names = [cast(str, tensor["name"]) for tensor in tensors]
    if len(names) != len(set(names)):
        issues.append(_issue("execution.tensors", "tensor 이름은 중복될 수 없습니다."))
    for index, tensor in enumerate(tensors):
        shape = cast(Sequence[int], tensor["shape"])
        if shape[0] != observed_batch_size:
            issues.append(
                _issue(
                    f"execution.tensors.{index}.shape.0",
                    "tensor의 첫 차원은 실제 관측 batch 크기와 같아야 합니다.",
                )
            )

    repository_url = report["repository_url"]
    if not is_repository_reference(repository_url):
        issues.append(
            _issue(
                "repository_url",
                "repository_url은 실제 owner/repository의 query 없는 HTTPS URL이어야 합니다.",
            )
        )
    if not is_ci_run_reference(report["ci_reference"]):
        issues.append(
            _issue(
                "ci_reference",
                "CI 근거는 민감한 query를 포함하지 않는 공개 HTTPS URL이어야 합니다.",
            )
        )
    elif not reference_matches_repository(report["ci_reference"], repository_url, kind="ci_run"):
        issues.append(
            _issue(
                "ci_reference",
                "CI 근거는 선언한 repository와 같은 프로젝트를 가리켜야 합니다.",
            )
        )
    authorization = cast(Mapping[str, Any], report["authorization"])
    if report["run_scope"] in _AUTHORIZED_RUN_SCOPES:
        if authorization["input_fingerprint"] != input_document["fingerprint"]:
            issues.append(
                _issue(
                    "authorization.input_fingerprint",
                    "승인된 입력 fingerprint가 실제 실행 입력 fingerprint와 일치하지 않습니다.",
                )
            )
        if not is_pull_request_reference(authorization["approval_reference"]):
            issues.append(
                _issue(
                    "authorization.approval_reference",
                    "승인 근거는 실제 pull 또는 merge request 형태의 공개 HTTPS URL이어야 합니다.",
                )
            )
        elif not reference_matches_repository(
            authorization["approval_reference"], repository_url, kind="pull_request"
        ):
            issues.append(
                _issue(
                    "authorization.approval_reference",
                    "승인 PR은 선언한 repository와 같은 프로젝트를 가리켜야 합니다.",
                )
            )

    issues.extend(
        _validate_label_mapping(
            cast(Mapping[str, Any], report["label_mapping"]),
            tensors=tensors,
            run_scope=cast(str, report["run_scope"]),
            redaction=cast(Mapping[str, Any], report["redaction"]),
        )
    )
    return tuple(issues)


def _validate_label_mapping(
    label_mapping: Mapping[str, Any],
    *,
    tensors: Sequence[Mapping[str, Any]],
    run_scope: str,
    redaction: Mapping[str, Any],
) -> tuple[PytorchRunInvariantIssue, ...]:
    issues: list[PytorchRunInvariantIssue] = []
    name_mode = cast(str, label_mapping["name_mode"])
    tasks = cast(Sequence[Mapping[str, Any]], label_mapping["tasks"])
    task_names = [cast(str, task["task"]) for task in tasks]
    if len(task_names) != len(set(task_names)):
        issues.append(_issue("label_mapping.tasks", "label mapping task는 중복될 수 없습니다."))

    label_value_mode = redaction.get("label_values")
    authorized = run_scope in _AUTHORIZED_RUN_SCOPES
    if run_scope == "synthetic_fixture" and label_value_mode != "synthetic":
        issues.append(
            _issue(
                "redaction.label_values",
                "synthetic_fixture의 label mapping은 synthetic 값임을 명시해야 합니다.",
            )
        )
    if authorized and label_value_mode not in {"redacted", "sha256"}:
        issues.append(
            _issue(
                "redaction.label_values",
                "승인 데이터 label mapping은 redacted 또는 sha256 표현만 허용합니다.",
            )
        )
    if authorized and name_mode != "sha256":
        issues.append(
            _issue(
                "label_mapping.name_mode",
                "승인 데이터의 label 이름은 sha256 공개 식별자여야 합니다.",
            )
        )

    tensor_by_name = {cast(str, tensor["name"]): tensor for tensor in tensors}
    tensor_indexes = {cast(str, tensor["name"]): index for index, tensor in enumerate(tensors)}
    checked_tensor_contracts: set[str] = set()

    for task_index, task in enumerate(tasks):
        labels = cast(Sequence[Mapping[str, Any]], task["labels"])
        names = [cast(str, label["name"]) for label in labels]
        if len(names) != len(set(names)):
            issues.append(
                _issue(
                    f"label_mapping.tasks.{task_index}.labels",
                    "한 task의 label 이름은 중복될 수 없습니다.",
                )
            )
        expected_keys = [_json_scalar_key(label["expected_value"]) for label in labels]
        if len(expected_keys) != len(set(expected_keys)):
            issues.append(
                _issue(
                    f"label_mapping.tasks.{task_index}.labels",
                    "한 task의 expected label 값은 중복될 수 없습니다.",
                )
            )
        observed_by_tensor: dict[str, set[str]] = {}
        for label_index, label in enumerate(labels):
            name = cast(str, label["name"])
            tensor_name = cast(str, label["tensor_name"])
            tensor = tensor_by_name.get(tensor_name)
            if name_mode == "sha256" and _HASHED_LABEL.fullmatch(name) is None:
                issues.append(
                    _issue(
                        f"label_mapping.tasks.{task_index}.labels.{label_index}.name",
                        "sha256 name_mode의 label 이름은 공개 해시 식별자여야 합니다.",
                    )
                )
            if tensor is None:
                issues.append(
                    _issue(
                        f"label_mapping.tasks.{task_index}.labels.{label_index}.tensor_name",
                        "label mapping이 참조한 tensor가 execution.tensors에 없습니다.",
                    )
                )
                continue

            tensor_values = tensor.get("observed_values")
            value_kind = tensor.get("value_kind")
            if not isinstance(tensor_values, list) or not isinstance(value_kind, str):
                issues.append(
                    _issue(
                        f"label_mapping.tasks.{task_index}.labels.{label_index}.tensor_name",
                        "label output tensor에는 value_kind와 observed_values가 필요합니다.",
                    )
                )
                continue
            if tensor_name not in checked_tensor_contracts:
                checked_tensor_contracts.add(tensor_name)
                tensor_index = tensor_indexes[tensor_name]
                dtype = cast(str, tensor["dtype"])
                if dtype not in _DTYPES_BY_VALUE_KIND.get(value_kind, frozenset()):
                    issues.append(
                        _issue(
                            f"execution.tensors.{tensor_index}.dtype",
                            "label output tensor의 dtype과 value_kind가 일치하지 않습니다.",
                        )
                    )
                if not all(
                    _label_scalar_matches_value_kind(value, value_kind=value_kind)
                    for value in tensor_values
                ):
                    issues.append(
                        _issue(
                            f"execution.tensors.{tensor_index}.observed_values",
                            "label output tensor의 관측값 표현이 value_kind와 일치하지 않습니다.",
                        )
                    )
                if authorized and not all(
                    _is_protected_label_scalar(value, mode=cast(str, label_value_mode))
                    for value in tensor_values
                ):
                    issues.append(
                        _issue(
                            f"execution.tensors.{tensor_index}.observed_values",
                            "승인 데이터 label output tensor의 원문 관측값은 허용되지 않습니다.",
                        )
                    )
            if authorized:
                protected_values = (label["expected_value"], *label["observed_values"])
                if not all(
                    _is_protected_label_scalar(value, mode=cast(str, label_value_mode))
                    for value in protected_values
                ):
                    issues.append(
                        _issue(
                            f"label_mapping.tasks.{task_index}.labels.{label_index}",
                            "승인 데이터 label 값의 원문 문자열은 허용되지 않습니다.",
                        )
                    )
            observed = cast(Sequence[object], label["observed_values"])
            observed_keys = {_json_scalar_key(value) for value in observed}
            tensor_value_keys = {_json_scalar_key(value) for value in tensor_values}
            observed_by_tensor.setdefault(tensor_name, set()).update(observed_keys)
            if _json_scalar_key(label["expected_value"]) not in observed_keys:
                issues.append(
                    _issue(
                        (f"label_mapping.tasks.{task_index}.labels.{label_index}.observed_values"),
                        "기대 label 값이 실제 관측값에 포함되어 있지 않습니다.",
                    )
                )
            if not observed_keys <= tensor_value_keys:
                issues.append(
                    _issue(
                        f"label_mapping.tasks.{task_index}.labels.{label_index}.observed_values",
                        "label 관측값이 참조한 output tensor의 관측값에 포함되지 않습니다.",
                    )
                )
            if not _label_scalar_matches_value_kind(
                label["expected_value"], value_kind=value_kind
            ) or not all(
                _label_scalar_matches_value_kind(value, value_kind=value_kind) for value in observed
            ):
                issues.append(
                    _issue(
                        f"label_mapping.tasks.{task_index}.labels.{label_index}",
                        "label 값 표현이 참조한 output tensor의 value_kind와 일치하지 않습니다.",
                    )
                )
        for tensor_name, observed_keys in observed_by_tensor.items():
            tensor = tensor_by_name[tensor_name]
            tensor_value_keys = {
                _json_scalar_key(value)
                for value in cast(Sequence[object], tensor["observed_values"])
            }
            if observed_keys != tensor_value_keys:
                issues.append(
                    _issue(
                        f"label_mapping.tasks.{task_index}.labels",
                        (
                            "task의 label mapping이 참조한 output tensor 관측값 전체를 "
                            "설명하지 않습니다."
                        ),
                    )
                )
    return tuple(issues)


def _is_protected_label_scalar(value: object, *, mode: str) -> bool:
    if not isinstance(value, str):
        return False
    if mode == "sha256":
        return _HASHED_LABEL.fullmatch(value) is not None
    return _HASHED_LABEL.fullmatch(value) is not None or _OPAQUE_LABEL.fullmatch(value) is not None


def _label_scalar_matches_value_kind(value: object, *, value_kind: str) -> bool:
    if isinstance(value, str) and (
        _HASHED_LABEL.fullmatch(value) is not None or _OPAQUE_LABEL.fullmatch(value) is not None
    ):
        return True
    if value_kind == "boolean":
        return isinstance(value, bool)
    if value_kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if value_kind == "floating":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def _json_scalar_key(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _issue(location: str, message: str) -> PytorchRunInvariantIssue:
    return PytorchRunInvariantIssue(location=location, message=message)
