from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

torch = pytest.importorskip("torch")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_DIR = PROJECT_ROOT / "examples" / "pytorch" / "aihub-569"
FIXTURE = EXAMPLE_DIR / "fixture.synthetic.json"


def _load_module(filename: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, EXAMPLE_DIR / filename)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loader = _load_module("dataset.py", "kodfc_example_aihub_569")
dataloader = _load_module("dataloader.py", "kodfc_example_aihub_569_dataloader")


def test_dataset_order_dtype_device_and_qa_type_mapping() -> None:
    dataset = loader.AIHub569Dataset(FIXTURE)
    samples = [dataset[index] for index in range(len(dataset))]

    assert [sample["question_id"] for sample in samples] == [
        "question-01",
        "question-02",
        "question-03",
        "question-05",
        "question-06",
        "question-07",
    ]
    assert [sample["qa_type"].item() for sample in samples] == [1, 2, 3, 5, 6, 7]
    assert [sample["label"].item() for sample in samples] == [0, 1, 2, 3, 4, 5]
    assert [sample["has_answer_span"].item() for sample in samples] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]

    for sample in samples:
        assert sample["input_ids"].ndim == 1
        assert sample["attention_mask"].shape == sample["input_ids"].shape
        assert sample["input_ids"].dtype == torch.int64
        assert sample["attention_mask"].dtype == torch.int64
        assert sample["label"].dtype == torch.int64
        assert sample["is_impossible"].dtype == torch.bool
        assert sample["input_ids"].device.type == "cpu"

    for sample in samples[:3]:
        assert sample["start_positions"].item() > 0
        assert sample["end_positions"].item() >= sample["start_positions"].item()
    for sample in samples[3:]:
        assert sample["start_positions"].item() == 0
        assert sample["end_positions"].item() == 0


def test_dataloader_has_deterministic_padded_cpu_batches() -> None:
    first = list(dataloader.create_dataloader(FIXTURE, batch_size=4))
    second = list(dataloader.create_dataloader(FIXTURE, batch_size=4))

    assert len(first) == len(second) == 2
    assert first[0]["input_ids"].shape[0] == 4
    assert first[0]["attention_mask"].shape == first[0]["input_ids"].shape
    assert first[0]["label"].shape == (4,)
    assert first[0]["input_ids"].dtype == torch.int64
    assert first[0]["input_ids"].device.type == "cpu"
    assert first[0]["question_id"] == [
        "question-01",
        "question-02",
        "question-03",
        "question-05",
    ]

    for first_batch, second_batch in zip(first, second, strict=True):
        assert first_batch["question_id"] == second_batch["question_id"]
        for key in first_batch.keys() - {"question_id"}:
            assert torch.equal(first_batch[key], second_batch[key])


@pytest.mark.parametrize("variant", ["both", "neither"])
def test_each_qa_requires_exactly_one_answer_key(tmp_path: Path, variant: str) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    qa = payload["data"][1]["paragraphs"][1]["qas"][0]
    if variant == "both":
        qa["answers"] = [copy.deepcopy(qa["answer"])]
    else:
        del qa["answer"]
    invalid_fixture = tmp_path / "invalid.json"
    invalid_fixture.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="정확히 하나"):
        loader.AIHub569Dataset(invalid_fixture)


@pytest.mark.parametrize("variant", ["empty", "past_end"])
def test_answerable_span_must_be_nonempty_and_within_context(
    tmp_path: Path,
    variant: str,
) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    paragraph = payload["data"][1]["paragraphs"][1]
    answer = paragraph["qas"][0]["answer"]
    if variant == "empty":
        answer["text"] = ""
    else:
        answer["answer_start"] = len(paragraph["context"]) + 1
    invalid_fixture = tmp_path / "invalid-span.json"
    invalid_fixture.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=r"비어 있지 않은|context와 일치하지 않습니다"):
        loader.AIHub569Dataset(invalid_fixture)
