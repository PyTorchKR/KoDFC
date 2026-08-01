from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

torch = pytest.importorskip("torch")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_DIR = PROJECT_ROOT / "examples" / "pytorch" / "aihub-71565"
FIXTURE = EXAMPLE_DIR / "fixture.synthetic.json"


def _load_module(filename: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, EXAMPLE_DIR / filename)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


loader = _load_module("dataset.py", "kodfc_example_aihub_71565")
dataloader = _load_module("dataloader.py", "kodfc_example_aihub_71565_dataloader")


def test_dataset_order_shape_dtype_device_and_label_mapping() -> None:
    dataset = loader.AIHub71565Dataset(FIXTURE)
    samples = [dataset[index] for index in range(len(dataset))]

    assert [sample["question_id"] for sample in samples] == ["question-01", "question-02"]
    assert [sample["label"].item() for sample in samples] == [
        loader.ANSWERABLE_LABEL,
        loader.IMPOSSIBLE_LABEL,
    ]
    assert [sample["is_impossible"].item() for sample in samples] == [False, True]

    for sample in samples:
        assert sample["input_ids"].ndim == 1
        assert sample["attention_mask"].shape == sample["input_ids"].shape
        assert sample["input_ids"].dtype == torch.int64
        assert sample["attention_mask"].dtype == torch.int64
        assert sample["label"].dtype == torch.int64
        assert sample["is_impossible"].dtype == torch.bool
        assert sample["input_ids"].device.type == "cpu"

    assert samples[0]["start_positions"].item() > 0
    assert samples[0]["end_positions"].item() >= samples[0]["start_positions"].item()
    assert samples[1]["start_positions"].item() == 0
    assert samples[1]["end_positions"].item() == 0


def test_dataloader_has_deterministic_padded_cpu_batch() -> None:
    first = next(iter(dataloader.create_dataloader(FIXTURE, batch_size=2)))
    second = next(iter(dataloader.create_dataloader(FIXTURE, batch_size=2)))

    assert first["input_ids"].shape[0] == 2
    assert first["attention_mask"].shape == first["input_ids"].shape
    assert first["start_positions"].shape == (2,)
    assert first["label"].shape == (2,)
    assert first["input_ids"].dtype == torch.int64
    assert first["input_ids"].device.type == "cpu"
    assert first["question_id"] == ["question-01", "question-02"]

    for key in first.keys() - {"question_id"}:
        assert torch.equal(first[key], second[key])


def test_answer_object_must_match_context(tmp_path: Path) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload["data"][0]["paragraphs"][0]["qas"][1]["answer"]["answer_start"] = 0
    invalid_fixture = tmp_path / "invalid.json"
    invalid_fixture.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="context와 일치하지 않습니다"):
        loader.AIHub71565Dataset(invalid_fixture)


@pytest.mark.parametrize("variant", ["empty", "past_end"])
def test_answerable_span_must_be_nonempty_and_within_context(
    tmp_path: Path,
    variant: str,
) -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    paragraph = payload["data"][0]["paragraphs"][0]
    answer = paragraph["qas"][1]["answer"]
    if variant == "empty":
        answer["text"] = ""
    else:
        answer["answer_start"] = len(paragraph["context"]) + 1
    invalid_fixture = tmp_path / "invalid-span.json"
    invalid_fixture.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=r"비어 있지 않은|context와 일치하지 않습니다"):
        loader.AIHub71565Dataset(invalid_fixture)
