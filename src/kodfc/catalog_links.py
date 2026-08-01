"""카탈로그 항목에 Fitness Card 저장소 경로를 안전하게 연결한다.

이 모듈은 수집 결과를 제자리에서 바꾸지 않고, 검증된 새 JSONL을
no-clobber로 게시한다. 출처·이용조건·검토 상태는 추론하거나 승격하지 않는다.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path, PurePosixPath
from typing import Any

from kodfc.collector_workflow import (
    read_local_text,
    serialize_catalog_jsonl,
    write_catalog_jsonl,
)
from kodfc.errors import KODFCError
from kodfc.validation import parse_and_validate_catalog_content


def link_card_in_catalog(
    input_path: Path,
    output_path: Path,
    *,
    dataset_id: str,
    card_path: str,
) -> str:
    """검증된 카탈로그 항목 하나에 카드 상대경로를 연결하고 새 파일을 쓴다.

    입력은 변경하지 않으며 출력은 이미 존재하면 거부한다. 이 함수는
    `card_path`만 추가하고 카탈로그 상태나 사람 검토 증거를 바꾸지 않는다.
    """

    content = read_local_text(input_path, label="카탈로그 연결 입력")
    parsed, report = parse_and_validate_catalog_content(content)
    if not report.is_valid:
        raise KODFCError(
            "CATALOG_LINK_INPUT_INVALID: 입력 카탈로그가 스키마·의미 검증을 "
            f"통과하지 못했습니다. 문제 {len(report.issues)}개"
        )
    if not parsed:
        raise KODFCError("CATALOG_LINK_INPUT_INVALID: 입력 카탈로그가 비어 있습니다.")

    matches = [entry for entry in parsed if entry.get("dataset_id") == dataset_id]
    if len(matches) != 1:
        raise KODFCError(
            "CATALOG_LINK_DATASET_NOT_FOUND: dataset_id와 일치하는 항목이 정확히 하나여야 합니다."
        )

    entry = matches[0]
    _validate_card_path(card_path, entry=entry, dataset_id=dataset_id)
    existing = entry.get("card_path")
    if existing is not None and existing != card_path:
        raise KODFCError("CATALOG_LINK_CONFLICT: 항목에 다른 card_path가 이미 연결되어 있습니다.")

    updated = deepcopy(parsed)
    for candidate in updated:
        if candidate.get("dataset_id") == dataset_id:
            candidate["card_path"] = card_path
            break
    serialized = serialize_catalog_jsonl(updated)
    write_catalog_jsonl(output_path, serialized)
    return serialized


def _validate_card_path(
    value: str,
    *,
    entry: dict[str, Any],
    dataset_id: str,
) -> None:
    source = entry.get("source")
    source_id = source.get("id") if isinstance(source, dict) else None
    candidate = PurePosixPath(value)
    expected_prefix = ("cards", source_id) if isinstance(source_id, str) else ()
    valid = (
        isinstance(value, str)
        and value != ""
        and "\\" not in value
        and not candidate.is_absolute()
        and candidate.as_posix() == value
        and len(candidate.parts) == 3
        and candidate.parts[:2] == expected_prefix
        and all(part not in {"", ".", ".."} for part in candidate.parts)
        and candidate.stem == dataset_id
        and candidate.suffix.casefold() in {".json", ".yaml", ".yml"}
    )
    if not valid:
        raise KODFCError(
            "CATALOG_LINK_PATH_INVALID: card_path는 "
            f"cards/{source_id}/{dataset_id}.yaml 형식의 안전한 상대경로여야 합니다."
        )
