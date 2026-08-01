"""네트워크 접근 없이 문자열 payload를 읽는 범용 수집 어댑터."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from dataclasses import dataclass
from io import StringIO
from typing import cast

from kodfc.collectors.ids import validate_source_id
from kodfc.collectors.models import AdapterError, RawRecord

DEFAULT_MAX_PAYLOAD_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class JsonSourceAdapter:
    """이미 확보한 JSON 문자열에서 객체 레코드 배열을 읽는다."""

    source_id: str
    payload: str
    records_path: str | None = None
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES

    def __post_init__(self) -> None:
        validate_source_id(self.source_id)
        _validate_size_limit(self.max_payload_bytes)

    def records(self) -> tuple[RawRecord, ...]:
        """JSON 배열 또는 ``records_path``가 가리키는 배열을 반환한다."""

        _ensure_payload_size(self.payload, self.max_payload_bytes)
        try:
            document = json.loads(self.payload, object_pairs_hook=_unique_json_object)
        except (DuplicateJsonKeyError, json.JSONDecodeError, RecursionError) as error:
            raise AdapterError("JSON 메타데이터를 안전하게 해석할 수 없습니다.") from error

        selected = _resolve_path(document, self.records_path)
        if not isinstance(selected, list):
            raise AdapterError("JSON 레코드 위치의 값은 객체 배열이어야 합니다.")

        records: list[RawRecord] = []
        for index, item in enumerate(selected, start=1):
            if not isinstance(item, Mapping):
                raise AdapterError(f"JSON 레코드 {index}의 최상위 값은 객체여야 합니다.")
            records.append(cast(RawRecord, item))
        return tuple(records)


@dataclass(frozen=True, slots=True)
class CsvSourceAdapter:
    """이미 확보한 CSV 문자열에서 헤더 기반 레코드를 읽는다."""

    source_id: str
    payload: str
    delimiter: str = ","
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES
    expected_headers: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        validate_source_id(self.source_id)
        _validate_size_limit(self.max_payload_bytes)
        if len(self.delimiter) != 1:
            raise ValueError("CSV delimiter는 문자 하나여야 합니다.")
        if self.expected_headers is not None:
            normalized = tuple(header.strip() for header in self.expected_headers)
            if any(not header for header in normalized):
                raise ValueError("expected_headers에는 빈 열 이름을 사용할 수 없습니다.")
            if len(set(normalized)) != len(normalized):
                raise ValueError("expected_headers의 열 이름이 중복됩니다.")
            if normalized != self.expected_headers:
                raise ValueError("expected_headers의 열 이름 앞뒤에는 공백을 사용할 수 없습니다.")

    def records(self) -> tuple[RawRecord, ...]:
        """중복되거나 비어 있는 헤더를 거부하고 CSV 행을 반환한다."""

        _ensure_payload_size(self.payload, self.max_payload_bytes)
        payload = self.payload.removeprefix("\ufeff")
        try:
            reader = csv.DictReader(StringIO(payload), delimiter=self.delimiter)
            headers = reader.fieldnames
            if headers is None:
                raise AdapterError("CSV 헤더를 찾을 수 없습니다.")
            normalized_headers = [header.strip() for header in headers]
            if any(not header for header in normalized_headers):
                raise AdapterError("CSV 헤더에는 빈 열 이름을 사용할 수 없습니다.")
            if len(set(normalized_headers)) != len(normalized_headers):
                raise AdapterError("CSV 헤더의 열 이름이 중복됩니다.")
            if self.expected_headers is not None:
                if tuple(headers) != self.expected_headers:
                    raise AdapterError("CSV 헤더가 예상한 고정 형식과 일치하지 않습니다.")

            records: list[RawRecord] = []
            for index, row in enumerate(reader, start=1):
                if None in row:
                    raise AdapterError(f"CSV 레코드 {index}의 열 수가 헤더보다 많습니다.")
                normalized: dict[str, object] = {}
                for header, normalized_header in zip(headers, normalized_headers, strict=True):
                    normalized[normalized_header] = row.get(header)
                records.append(normalized)
        except csv.Error as error:
            raise AdapterError("CSV 메타데이터를 안전하게 해석할 수 없습니다.") from error
        return tuple(records)


class DuplicateJsonKeyError(ValueError):
    """JSON 객체에서 중복 키를 발견했을 때 발생한다."""


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJsonKeyError(key)
        result[key] = value
    return result


def _resolve_path(document: object, path: str | None) -> object:
    if path is None or not path.strip():
        return document
    current = document
    for part in path.split("."):
        if not part or not isinstance(current, Mapping) or part not in current:
            raise AdapterError("JSON records_path가 가리키는 값을 찾을 수 없습니다.")
        current = current[part]
    return current


def _validate_size_limit(max_payload_bytes: int) -> None:
    if max_payload_bytes < 1:
        raise ValueError("max_payload_bytes는 1 이상이어야 합니다.")


def _ensure_payload_size(payload: str, max_payload_bytes: int) -> None:
    if len(payload.encode("utf-8")) > max_payload_bytes:
        raise AdapterError("메타데이터 payload가 허용된 크기를 초과합니다.")
