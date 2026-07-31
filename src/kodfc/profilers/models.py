"""로컬 데이터셋 프로파일링 결과 모델."""

from __future__ import annotations

import json
import re
import stat
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

INT64_MIN: Final[int] = -(2**63)
INT64_MAX: Final[int] = 2**63 - 1
MAX_FILE_COUNT: Final[int] = 100_000
MAX_TOTAL_BYTES: Final[int] = 64 * 1024 * 1024 * 1024
MAX_RECORD_COUNT: Final[int] = 100_000_000
MAX_SAMPLE_SIZE: Final[int] = 100_000
MAX_LABEL_VALUES: Final[int] = 10_000
MAX_COLUMN_COUNT: Final[int] = 100_000
MAX_COLUMN_NAME_LENGTH: Final[int] = 1_024
DATASET_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9._-]{2,127}$")


@dataclass(frozen=True, slots=True)
class ProfileConfig:
    """로컬 프로파일러의 입력 경계와 결정적 샘플링 설정."""

    allowed_root: Path
    max_files: int = 1_000
    max_total_bytes: int = 256 * 1024 * 1024
    max_file_bytes: int = 64 * 1024 * 1024
    max_records: int = 1_000_000
    sample_size: int = 1_000
    seed: int = 0
    label_column: str | None = None
    max_label_values: int = 0
    include_label_values: bool = False
    has_header: bool = True
    include_column_names: bool = False
    max_columns: int = 10_000
    max_column_name_length: int = 1_024
    _allowed_root_device: int = field(init=False, repr=False, compare=False)
    _allowed_root_inode: int = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        try:
            root = self.allowed_root.expanduser().resolve(strict=True)
            root_status = root.stat()
        except (OSError, RuntimeError) as error:
            raise ValueError("allowed_root는 존재하는 디렉터리여야 합니다.") from error
        if not stat.S_ISDIR(root_status.st_mode):
            raise ValueError("allowed_root는 존재하는 디렉터리여야 합니다.")
        object.__setattr__(self, "allowed_root", root)
        object.__setattr__(self, "_allowed_root_device", root_status.st_dev)
        object.__setattr__(self, "_allowed_root_inode", root_status.st_ino)
        if isinstance(self.max_label_values, bool):
            raise ValueError("max_label_values는 정수여야 합니다.")
        if self.max_label_values == 0:
            object.__setattr__(self, "max_label_values", min(100, self.sample_size))

        bounded_limits = {
            "max_files": (self.max_files, MAX_FILE_COUNT),
            "max_total_bytes": (self.max_total_bytes, MAX_TOTAL_BYTES),
            "max_file_bytes": (self.max_file_bytes, MAX_TOTAL_BYTES),
            "max_records": (self.max_records, MAX_RECORD_COUNT),
            "sample_size": (self.sample_size, MAX_SAMPLE_SIZE),
            "max_label_values": (self.max_label_values, MAX_LABEL_VALUES),
            "max_columns": (self.max_columns, MAX_COLUMN_COUNT),
            "max_column_name_length": (
                self.max_column_name_length,
                MAX_COLUMN_NAME_LENGTH,
            ),
        }
        for name, (value, maximum) in bounded_limits.items():
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{name}는 정수여야 합니다.")
            if not 1 <= value <= maximum:
                raise ValueError(f"{name}는 1 이상 {maximum} 이하여야 합니다.")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("seed는 정수여야 합니다.")
        if not INT64_MIN <= self.seed <= INT64_MAX:
            raise ValueError("seed는 signed 64-bit 정수 범위여야 합니다.")
        if self.max_file_bytes > self.max_total_bytes:
            raise ValueError("max_file_bytes는 max_total_bytes보다 클 수 없습니다.")
        if self.sample_size > self.max_records:
            raise ValueError("sample_size는 max_records보다 클 수 없습니다.")
        if self.max_label_values > self.sample_size:
            raise ValueError("max_label_values는 sample_size보다 클 수 없습니다.")
        if self.max_column_name_length < 32:
            raise ValueError("max_column_name_length는 32 이상이어야 합니다.")
        if not isinstance(self.has_header, bool):
            raise ValueError("has_header는 boolean이어야 합니다.")
        if not isinstance(self.include_label_values, bool):
            raise ValueError("include_label_values는 boolean이어야 합니다.")
        if not isinstance(self.include_column_names, bool):
            raise ValueError("include_column_names는 boolean이어야 합니다.")
        if self.label_column is not None and not self.label_column.strip():
            raise ValueError("label_column은 비어 있지 않은 문자열이어야 합니다.")
        if self.label_column is not None:
            label_column = self.label_column.strip()
            if len(label_column) > self.max_column_name_length:
                raise ValueError("label_column이 허용된 열 이름 길이를 초과했습니다.")
            object.__setattr__(self, "label_column", label_column)


@dataclass(frozen=True, slots=True)
class NumericSummary:
    """정수 관측치의 최소·최대·평균 요약."""

    count: int
    minimum: int | None
    maximum: int | None
    mean: float | None


@dataclass(frozen=True, slots=True)
class FileProfile:
    """분석한 파일 하나의 구조 요약."""

    path: str
    format: str
    size_bytes: int
    record_count: int
    empty_record_count: int
    invalid_record_count: int
    columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ColumnProfile:
    """샘플에서 관찰한 열 하나의 누락·빈 값·고유값 신호."""

    name: str
    analyzed_records: int
    present_count: int
    missing_count: int
    empty_count: int
    non_empty_count: int
    unique_non_empty_count: int
    value_length: NumericSummary


@dataclass(frozen=True, slots=True)
class SamplingInfo:
    """결정적 reservoir sampling 범위."""

    strategy: str
    seed: int
    requested_size: int
    population_size: int
    analyzed_size: int


@dataclass(frozen=True, slots=True)
class DuplicateSignal:
    """원문을 보관하지 않고 해시로 계산한 정확 중복 신호."""

    unique_record_count: int
    duplicate_record_count: int
    duplicate_ratio: float
    method: str


@dataclass(frozen=True, slots=True)
class ProfileLimits:
    """보고서 생성 시 실제 적용한 자원·크기 제한 스냅샷."""

    max_files: int
    max_total_bytes: int
    max_file_bytes: int
    max_records: int
    sample_size: int
    max_label_values: int
    max_columns: int
    max_column_name_length: int


@dataclass(frozen=True, slots=True)
class ExecutionEnvironment:
    """보고서를 생성한 Python과 운영체제 환경의 재현 가능 스냅샷."""

    python_implementation: str
    python_version: str
    platform_system: str
    platform_release: str
    platform_machine: str


@dataclass(frozen=True, slots=True)
class ProfileReport:
    """JSON 직렬화가 가능한 로컬 데이터셋 프로파일링 결과."""

    schema_version: str
    tool_version: str
    input_fingerprint: str
    input_path: str
    profile_type: str
    formats: tuple[str, ...]
    file_count: int
    total_size_bytes: int
    record_count: int
    empty_record_count: int
    invalid_record_count: int
    sampling: SamplingInfo
    record_length: NumericSummary
    files: tuple[FileProfile, ...]
    columns: tuple[ColumnProfile, ...]
    label_column: str | None
    column_name_mode: str
    has_header: bool
    label_value_mode: str
    label_distribution: dict[str, int]
    duplicate_signal: DuplicateSignal
    limits: ProfileLimits
    warnings: tuple[str, ...]
    execution_environment: ExecutionEnvironment | None = None
    dataset_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """표준 ``json`` 모듈로 직렬화할 수 있는 사전을 반환한다."""

        document = asdict(self)
        # v0.1 초기 보고서와 공개 API의 호환성을 위해 새 선택 필드를 지정하지 않은
        # ProfileReport는 기존과 같은 문서 형태로 직렬화한다.
        if self.execution_environment is None:
            document.pop("execution_environment")
        if self.dataset_id is None:
            document.pop("dataset_id")
        return document

    def to_json(self, *, indent: int | None = 2) -> str:
        """한글을 보존한 JSON 문자열을 반환한다."""

        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, sort_keys=True)
