"""AIHub 569 합성 Dataset을 결정적 CPU batch로 만드는 DataLoader."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import torch
from torch import Tensor
from torch.utils.data import DataLoader

PAD_TOKEN_ID = 0
_SCALAR_KEYS = (
    "start_positions",
    "end_positions",
    "qa_type",
    "label",
    "is_impossible",
    "has_answer_span",
)


def _dataset_module() -> ModuleType:
    module_name = "kodfc_example_aihub_569_dataset"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(
        module_name, Path(__file__).with_name("dataset.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("dataset.py를 로드할 수 없습니다.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(module_name, None)
        raise
    return module


def _tensor(sample: Mapping[str, object], key: str) -> Tensor:
    value = sample[key]
    if not isinstance(value, Tensor):
        raise TypeError(f"{key}는 Tensor여야 합니다.")
    return value


def collate_batch(samples: list[dict[str, Tensor | str]]) -> dict[str, Tensor | list[str]]:
    """가변 길이 byte token을 CPU long tensor로 패딩합니다."""

    if not samples:
        raise ValueError("빈 batch는 결합할 수 없습니다.")
    max_length = max(_tensor(sample, "input_ids").numel() for sample in samples)
    input_ids = torch.full((len(samples), max_length), PAD_TOKEN_ID, dtype=torch.long, device="cpu")
    attention_mask = torch.zeros_like(input_ids)
    for row, sample in enumerate(samples):
        sample_ids = _tensor(sample, "input_ids")
        length = sample_ids.numel()
        input_ids[row, :length] = sample_ids
        attention_mask[row, :length] = _tensor(sample, "attention_mask")

    batch: dict[str, Tensor | list[str]] = {
        "input_ids": input_ids,
        "attention_mask": attention_mask,
        "question_id": [str(sample["question_id"]) for sample in samples],
    }
    batch.update(
        {key: torch.stack([_tensor(sample, key) for sample in samples]) for key in _SCALAR_KEYS}
    )
    return batch


def create_dataloader(
    path: Path,
    *,
    batch_size: int = 2,
    max_length: int = 512,
) -> DataLoader[dict[str, Tensor | str]]:
    """shuffle 없이 식별자 순서의 CPU batch를 반환합니다."""

    if batch_size < 1:
        raise ValueError("batch_size는 1 이상이어야 합니다.")
    dataset_class = _dataset_module().AIHub569Dataset
    return DataLoader(
        dataset_class(path, max_length=max_length),
        batch_size=batch_size,
        shuffle=False,
        num_workers=0,
        collate_fn=collate_batch,
    )


if __name__ == "__main__":
    fixture_path = Path(__file__).with_name("fixture.synthetic.json")
    first_batch = next(iter(create_dataloader(fixture_path)))
    input_ids = _tensor(first_batch, "input_ids")
    print("합성 CPU batch:", tuple(input_ids.shape), input_ids.dtype, input_ids.device)
