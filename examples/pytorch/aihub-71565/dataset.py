"""AIHub 71565 공개 JSON 구조를 위한 합성 CPU Dataset/DataLoader 예제."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import torch
from torch import Tensor
from torch.utils.data import DataLoader, Dataset

PAD_TOKEN_ID = 0
CLS_TOKEN_ID = 1
SEP_TOKEN_ID = 2
BYTE_TOKEN_OFFSET = 3

ANSWERABLE_LABEL = 0
IMPOSSIBLE_LABEL = 1


@dataclass(frozen=True)
class _Record:
    doc_id: str
    context_id: str
    question_id: str
    context: str
    question: str
    is_impossible: bool
    answer_text: str
    answer_start: int


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"{field}는 문자열 키를 가진 object여야 합니다.")
    return value


def _sequence(value: object, field: str) -> Sequence[object]:
    if not isinstance(value, list):
        raise ValueError(f"{field}는 array여야 합니다.")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field}는 string이어야 합니다.")
    return value


def _integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field}는 integer여야 합니다.")
    return value


def _load_records(path: Path) -> list[_Record]:
    payload = _mapping(json.loads(path.read_text(encoding="utf-8")), "root")
    records: list[_Record] = []

    for document_index, document_value in enumerate(_sequence(payload.get("data"), "data")):
        document = _mapping(document_value, f"data[{document_index}]")
        doc_id = _string(document.get("doc_id"), f"data[{document_index}].doc_id")
        paragraphs = _sequence(document.get("paragraphs"), f"data[{document_index}].paragraphs")
        for paragraph_index, paragraph_value in enumerate(paragraphs):
            prefix = f"data[{document_index}].paragraphs[{paragraph_index}]"
            paragraph = _mapping(paragraph_value, prefix)
            context_id = _string(paragraph.get("context_id"), f"{prefix}.context_id")
            context = _string(paragraph.get("context"), f"{prefix}.context")
            for qa_index, qa_value in enumerate(_sequence(paragraph.get("qas"), f"{prefix}.qas")):
                qa_field = f"{prefix}.qas[{qa_index}]"
                qa = _mapping(qa_value, qa_field)
                impossible_value = qa.get("is_impossible")
                if not isinstance(impossible_value, bool):
                    raise ValueError(f"{qa_field}.is_impossible은 boolean이어야 합니다.")
                answer = _mapping(qa.get("answer"), f"{qa_field}.answer")
                answer_start = _integer(
                    answer.get("answer_start"), f"{qa_field}.answer.answer_start"
                )
                if answer_start < 0:
                    raise ValueError(f"{qa_field}.answer.answer_start는 0 이상이어야 합니다.")
                answer_text = _string(answer.get("text"), f"{qa_field}.answer.text")
                if not impossible_value:
                    if not answer_text:
                        raise ValueError(
                            f"{qa_field}의 답변 가능한 문항에는 비어 있지 않은 답변이 필요합니다."
                        )
                    answer_end = answer_start + len(answer_text)
                    if answer_end > len(context) or context[answer_start:answer_end] != answer_text:
                        raise ValueError(
                            f"{qa_field}의 answer_start와 text가 context와 일치하지 않습니다."
                        )

                records.append(
                    _Record(
                        doc_id=doc_id,
                        context_id=context_id,
                        question_id=_string(qa.get("question_id"), f"{qa_field}.question_id"),
                        context=context,
                        question=_string(qa.get("question"), f"{qa_field}.question"),
                        is_impossible=impossible_value,
                        answer_text=answer_text,
                        answer_start=answer_start,
                    )
                )

    records.sort(key=lambda item: (item.doc_id, item.context_id, item.question_id))
    sort_keys = [(item.doc_id, item.context_id, item.question_id) for item in records]
    if len(sort_keys) != len(set(sort_keys)):
        raise ValueError("doc_id, context_id, question_id 조합이 중복되었습니다.")
    return records


def _byte_tokens(text: str) -> list[int]:
    return [value + BYTE_TOKEN_OFFSET for value in text.encode("utf-8")]


def _encode(record: _Record, max_length: int) -> dict[str, Tensor | str]:
    prefix = [CLS_TOKEN_ID, *_byte_tokens(record.question), SEP_TOKEN_ID]
    input_ids = [*prefix, *_byte_tokens(record.context), SEP_TOKEN_ID]
    if len(input_ids) > max_length:
        raise ValueError(
            f"{record.question_id}의 인코딩 길이 {len(input_ids)}가 "
            f"max_length={max_length}를 넘습니다."
        )

    if record.is_impossible:
        start_position = CLS_TOKEN_ID - 1
        end_position = CLS_TOKEN_ID - 1
    else:
        start_position = len(prefix) + len(_byte_tokens(record.context[: record.answer_start]))
        answer_length = len(_byte_tokens(record.answer_text))
        end_position = start_position + answer_length - 1

    label = IMPOSSIBLE_LABEL if record.is_impossible else ANSWERABLE_LABEL
    return {
        "input_ids": torch.tensor(input_ids, dtype=torch.long, device="cpu"),
        "attention_mask": torch.ones(len(input_ids), dtype=torch.long, device="cpu"),
        "start_positions": torch.tensor(start_position, dtype=torch.long, device="cpu"),
        "end_positions": torch.tensor(end_position, dtype=torch.long, device="cpu"),
        "label": torch.tensor(label, dtype=torch.long, device="cpu"),
        "is_impossible": torch.tensor(record.is_impossible, dtype=torch.bool, device="cpu"),
        "question_id": record.question_id,
    }


class AIHub71565Dataset(Dataset[dict[str, Tensor | str]]):
    """파일 순서와 무관하게 식별자 순으로 반환하는 AIHub 71565 합성 Dataset."""

    def __init__(self, path: Path, *, max_length: int = 512) -> None:
        if max_length < 3:
            raise ValueError("max_length는 3 이상이어야 합니다.")
        self._records = _load_records(path)
        self._max_length = max_length

    def __len__(self) -> int:
        return len(self._records)

    def __getitem__(self, index: int) -> dict[str, Tensor | str]:
        return _encode(self._records[index], self._max_length)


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

    scalar_keys = ("start_positions", "end_positions", "label", "is_impossible")
    batch: dict[str, Tensor | list[str]] = {
        "input_ids": input_ids,
        "attention_mask": attention_mask,
        "question_id": [str(sample["question_id"]) for sample in samples],
    }
    batch.update(
        {key: torch.stack([_tensor(sample, key) for sample in samples]) for key in scalar_keys}
    )
    return batch


def create_dataloader(
    path: Path,
    *,
    batch_size: int = 2,
    max_length: int = 512,
) -> DataLoader[dict[str, Tensor | str]]:
    """shuffle 없이 결정적 순서로 CPU batch를 만드는 DataLoader를 반환합니다."""

    if batch_size < 1:
        raise ValueError("batch_size는 1 이상이어야 합니다.")
    return DataLoader(
        AIHub71565Dataset(path, max_length=max_length),
        batch_size=batch_size,
        shuffle=False,
        num_workers=0,
        collate_fn=collate_batch,
    )


if __name__ == "__main__":
    fixture_path = Path(__file__).with_name("fixture.synthetic.json")
    first_batch = next(iter(create_dataloader(fixture_path)))
    print(
        "합성 CPU batch:",
        tuple(_tensor(first_batch, "input_ids").shape),
        _tensor(first_batch, "input_ids").dtype,
        _tensor(first_batch, "input_ids").device,
    )
