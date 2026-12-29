"""텍스트·표 형식 데이터셋을 외부 전송 없이 읽기 전용으로 분석한다."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import platform
import random
import stat
import tempfile
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Final, Protocol, TextIO, cast

from kodfc import __version__
from kodfc.errors import KODFCError
from kodfc.json_safety import unique_json_object
from kodfc.profilers.models import (
    DATASET_ID_PATTERN,
    ColumnProfile,
    DuplicateSignal,
    ExecutionEnvironment,
    FileProfile,
    NumericSummary,
    ProfileConfig,
    ProfileLimits,
    ProfileReport,
    SamplingInfo,
)
from kodfc.text_encoding import ENCODING_LABELS, TextEncoding, detect_text_encoding

SUPPORTED_SUFFIXES: Final[frozenset[str]] = frozenset({".jsonl", ".csv", ".tsv", ".txt"})
AUTO_LABEL_COLUMNS: Final[tuple[str, ...]] = ("label", "labels", "target", "class")
SNAPSHOT_MEMORY_LIMIT: Final[int] = 8 * 1024 * 1024
BIDI_CONTROL_CODEPOINTS: Final[frozenset[int]] = frozenset(
    {
        0x061C,
        0x200E,
        0x200F,
        0x202A,
        0x202B,
        0x202C,
        0x202D,
        0x202E,
        0x2066,
        0x2067,
        0x2068,
        0x2069,
    }
)

type StructuredRecord = dict[str, object]


class _HashWriter(Protocol):
    def update(self, data: bytes, /) -> None: ...


class ProfileError(KODFCError):
    """사용자 입력 또는 안전 제한 때문에 프로파일링을 수행할 수 없을 때 발생한다."""


@dataclass(frozen=True, slots=True)
class _Record:
    value: str | StructuredRecord | None
    canonical: bytes
    length: int
    is_empty: bool
    is_invalid: bool
    sampleable: bool


@dataclass(frozen=True, slots=True)
class _DiscoveredFile:
    path: Path
    relative_path: str
    format: str
    identity: _FileIdentity

    @property
    def size_bytes(self) -> int:
        return self.identity.size_bytes


@dataclass(frozen=True, slots=True)
class _FileIdentity:
    device: int
    inode: int
    size_bytes: int
    modified_ns: int
    changed_ns: int


@dataclass(frozen=True, slots=True)
class _FileSnapshot:
    stream: BinaryIO
    digest: bytes
    size_bytes: int


@dataclass(slots=True)
class _Aggregate:
    record_count: int = 0
    empty_record_count: int = 0
    invalid_record_count: int = 0
    sample_population: int = 0


def profile_path(
    input_path: Path,
    *,
    config: ProfileConfig,
    dataset_id: str | None = None,
) -> ProfileReport:
    """명시한 파일 또는 디렉터리를 허용 루트 안에서 읽기 전용으로 분석한다.

    상대경로는 ``config.allowed_root``를 기준으로 해석한다. 디렉터리 입력은 정렬된
    상대경로 순서로 순회하며 JSONL, CSV, TSV, TXT 파일만 분석한다.
    """

    validated_dataset_id = _validate_dataset_id(dataset_id)
    target = _resolve_input_path(input_path, config.allowed_root)
    discovered = _discover_files(target, config=config)

    randomizer = random.Random(config.seed)
    samples: list[_Record] = []
    seen_hashes: set[bytes] = set()
    aggregate = _Aggregate()
    file_reports: list[FileProfile] = []
    encodings: Counter[TextEncoding] = Counter()
    dataset_hash = hashlib.sha256(b"kodfc-profile-input-v1\0")
    total_size = 0

    with _open_allowed_root(config) as root_descriptor:
        for item in discovered:
            file_record_count = 0
            file_empty_count = 0
            file_invalid_count = 0
            file_columns: tuple[str, ...] = ()
            try:
                with _secure_snapshot(
                    root_descriptor,
                    item,
                    config=config,
                ) as snapshot:
                    total_size += snapshot.size_bytes
                    if total_size > config.max_total_bytes:
                        raise ProfileError("전체 입력 크기가 허용 한도를 초과했습니다.")
                    _update_dataset_hash(dataset_hash, item.relative_path, snapshot.digest)

                    encoding = detect_text_encoding(snapshot.stream)
                    if encoding is None:
                        raise ProfileError(
                            "UNSUPPORTED_ENCODING: UTF-8, CP949, UTF-16(BOM 포함) 가운데 어느 "
                            f"것으로도 읽을 수 없는 파일입니다: {item.relative_path}"
                        )
                    encodings[encoding] += 1
                    text_handle = io.TextIOWrapper(
                        snapshot.stream,
                        encoding=encoding,
                        newline="",
                    )
                    try:
                        records, file_columns = _records_for_file(
                            item,
                            text_handle,
                            config=config,
                        )
                        for record in records:
                            aggregate.record_count += 1
                            file_record_count += 1
                            if aggregate.record_count > config.max_records:
                                raise ProfileError(
                                    f"레코드 수가 허용 한도 {config.max_records}개를 초과했습니다."
                                )
                            if record.is_empty:
                                aggregate.empty_record_count += 1
                                file_empty_count += 1
                            if record.is_invalid:
                                aggregate.invalid_record_count += 1
                                file_invalid_count += 1

                            seen_hashes.add(hashlib.sha256(record.canonical).digest())
                            if record.sampleable:
                                aggregate.sample_population += 1
                                _reservoir_add(
                                    samples,
                                    record,
                                    population_index=aggregate.sample_population,
                                    sample_size=config.sample_size,
                                    randomizer=randomizer,
                                )
                    finally:
                        text_handle.detach()
            except (OSError, UnicodeError, csv.Error) as error:
                raise ProfileError(
                    f"파일을 안전하게 읽을 수 없습니다: {item.relative_path}"
                ) from error

            file_reports.append(
                FileProfile(
                    path=item.relative_path,
                    format=item.format,
                    size_bytes=item.size_bytes,
                    record_count=file_record_count,
                    empty_record_count=file_empty_count,
                    invalid_record_count=file_invalid_count,
                    columns=tuple(
                        _public_column_name(name, config=config) for name in file_columns
                    ),
                )
            )

    raw_column_profiles = _profile_columns(samples, config=config)
    selected_label = _select_label_column(
        raw_column_profiles,
        config.label_column,
        config=config,
    )
    label_distribution = _label_distribution(
        samples,
        selected_label,
        max_values=config.max_label_values,
        include_values=config.include_label_values,
    )
    duplicate_count = aggregate.record_count - len(seen_hashes)
    warnings = _warnings(
        aggregate=aggregate,
        analyzed_size=len(samples),
        selected_label=selected_label,
        requested_label=(
            _public_label_selector(config.label_column, config=config)
            if config.label_column is not None
            else None
        ),
        label_distribution=label_distribution,
        encodings=encodings,
    )

    relative_target = target.relative_to(config.allowed_root).as_posix() or "."
    formats = tuple(sorted({item.format for item in discovered}))
    return ProfileReport(
        schema_version="0.1.0",
        tool_version=__version__,
        input_fingerprint=f"sha256:{dataset_hash.hexdigest()}",
        input_path=relative_target,
        profile_type=_profile_type(formats),
        formats=formats,
        file_count=len(discovered),
        total_size_bytes=total_size,
        record_count=aggregate.record_count,
        empty_record_count=aggregate.empty_record_count,
        invalid_record_count=aggregate.invalid_record_count,
        sampling=SamplingInfo(
            strategy="deterministic_reservoir",
            seed=config.seed,
            requested_size=config.sample_size,
            population_size=aggregate.sample_population,
            analyzed_size=len(samples),
        ),
        record_length=_numeric_summary(record.length for record in samples),
        files=tuple(file_reports),
        columns=tuple(
            ColumnProfile(
                name=_public_column_name(column.name, config=config),
                analyzed_records=column.analyzed_records,
                present_count=column.present_count,
                missing_count=column.missing_count,
                empty_count=column.empty_count,
                non_empty_count=column.non_empty_count,
                unique_non_empty_count=column.unique_non_empty_count,
                value_length=column.value_length,
            )
            for column in raw_column_profiles
        ),
        label_column=(
            _public_label_selector(selected_label, config=config)
            if selected_label is not None
            else None
        ),
        column_name_mode="plain" if config.include_column_names else "sha256",
        has_header=config.has_header,
        label_value_mode="plain" if config.include_label_values else "sha256",
        label_distribution=label_distribution,
        duplicate_signal=DuplicateSignal(
            unique_record_count=len(seen_hashes),
            duplicate_record_count=duplicate_count,
            duplicate_ratio=(
                duplicate_count / aggregate.record_count if aggregate.record_count else 0.0
            ),
            method="sha256_format_aware_canonical_record",
        ),
        limits=ProfileLimits(
            max_files=config.max_files,
            max_total_bytes=config.max_total_bytes,
            max_file_bytes=config.max_file_bytes,
            max_records=config.max_records,
            sample_size=config.sample_size,
            max_label_values=config.max_label_values,
            max_columns=config.max_columns,
            max_column_name_length=config.max_column_name_length,
        ),
        warnings=warnings,
        execution_environment=_execution_environment(),
        dataset_id=validated_dataset_id,
    )


def _validate_dataset_id(dataset_id: str | None) -> str | None:
    if dataset_id is None:
        return None
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise ProfileError(
            "PROFILE_DATASET_ID_INVALID: dataset_id는 소문자 영문 또는 숫자로 시작하고 "
            "소문자 영문, 숫자, 마침표, 밑줄, 하이픈으로 된 3~128자여야 합니다."
        )
    return dataset_id


def _execution_environment() -> ExecutionEnvironment:
    """시간·호스트명처럼 실행마다 달라지는 값 없이 실행 환경을 기록한다."""

    return ExecutionEnvironment(
        python_implementation=platform.python_implementation() or "unknown",
        python_version=platform.python_version() or "unknown",
        platform_system=platform.system() or "unknown",
        platform_release=platform.release() or "unknown",
        platform_machine=platform.machine() or "unknown",
    )


def _resolve_input_path(input_path: Path, allowed_root: Path) -> Path:
    try:
        candidate = input_path.expanduser()
    except RuntimeError as error:
        raise ProfileError("입력 경로의 사용자 홈을 확인할 수 없습니다.") from error
    if not candidate.is_absolute():
        candidate = allowed_root / candidate
    if candidate.is_symlink():
        raise ProfileError("심볼릭 링크 경로는 분석할 수 없습니다.")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(allowed_root)
    except FileNotFoundError as error:
        raise ProfileError("입력 경로를 찾을 수 없습니다.") from error
    except (OSError, RuntimeError, ValueError) as error:
        raise ProfileError("입력 경로는 allowed_root 내부에 있어야 합니다.") from error
    if not resolved.is_file() and not resolved.is_dir():
        raise ProfileError("입력 경로는 일반 파일 또는 디렉터리여야 합니다.")
    return resolved


def _discover_files(target: Path, *, config: ProfileConfig) -> tuple[_DiscoveredFile, ...]:
    if target.is_file():
        return (_inspect_file(target, config=config),)

    discovered: list[_DiscoveredFile] = []
    visited_files = 0

    def on_error(error: OSError) -> None:
        raise ProfileError("입력 디렉터리를 안전하게 순회할 수 없습니다.") from error

    for directory, directory_names, file_names in os.walk(
        target, followlinks=False, onerror=on_error
    ):
        directory_path = Path(directory)
        directory_names.sort()
        file_names.sort()

        for name in directory_names:
            if (directory_path / name).is_symlink():
                raise ProfileError("입력 디렉터리 안의 심볼릭 링크는 분석할 수 없습니다.")

        for name in file_names:
            visited_files += 1
            if visited_files > config.max_files:
                raise ProfileError(f"파일 수가 허용 한도 {config.max_files}개를 초과했습니다.")
            path = directory_path / name
            if path.is_symlink():
                raise ProfileError("입력 디렉터리 안의 심볼릭 링크는 분석할 수 없습니다.")
            if path.suffix.casefold() not in SUPPORTED_SUFFIXES:
                continue
            discovered.append(_inspect_file(path, config=config))

    if not discovered:
        raise ProfileError("분석 가능한 JSONL, CSV, TSV, TXT 파일이 없습니다.")
    discovered.sort(key=lambda item: item.relative_path)
    total_size = sum(item.size_bytes for item in discovered)
    if total_size > config.max_total_bytes:
        raise ProfileError(
            f"전체 입력 크기가 허용 한도 {config.max_total_bytes}바이트를 초과했습니다."
        )
    return tuple(discovered)


def _inspect_file(path: Path, *, config: ProfileConfig) -> _DiscoveredFile:
    suffix = path.suffix.casefold()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ProfileError("지원 형식은 JSONL, CSV, TSV, TXT입니다.")
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(config.allowed_root)
        status = resolved.stat(follow_symlinks=False)
        if not stat.S_ISREG(status.st_mode):
            raise ProfileError("입력 경로는 일반 파일이어야 합니다.")
    except FileNotFoundError as error:
        raise ProfileError("분석할 파일을 찾을 수 없습니다.") from error
    except (OSError, RuntimeError, ValueError) as error:
        raise ProfileError("분석 파일은 allowed_root 내부에 있어야 합니다.") from error

    size = status.st_size
    if size > config.max_file_bytes:
        raise ProfileError(f"파일 크기가 허용 한도 {config.max_file_bytes}바이트를 초과했습니다.")
    if size > config.max_total_bytes:
        raise ProfileError(
            f"전체 입력 크기가 허용 한도 {config.max_total_bytes}바이트를 초과했습니다."
        )
    return _DiscoveredFile(
        path=resolved,
        relative_path=resolved.relative_to(config.allowed_root).as_posix(),
        format=suffix.removeprefix("."),
        identity=_file_identity(status),
    )


def _file_identity(status: os.stat_result) -> _FileIdentity:
    return _FileIdentity(
        device=status.st_dev,
        inode=status.st_ino,
        size_bytes=status.st_size,
        modified_ns=status.st_mtime_ns,
        changed_ns=status.st_ctime_ns,
    )


def _identity_matches(status: os.stat_result, expected: _FileIdentity) -> bool:
    return _file_identity(status) == expected


def _secure_open_flags(*, directory: bool = False) -> int:
    no_follow = cast(int | None, getattr(os, "O_NOFOLLOW", None))
    if no_follow is None:
        raise ProfileError("현재 플랫폼은 안전한 심볼릭 링크 방지를 지원하지 않습니다.")
    close_on_exec = cast(int, getattr(os, "O_CLOEXEC", 0))
    flags = os.O_RDONLY | no_follow | close_on_exec
    if directory:
        directory_flag = cast(int | None, getattr(os, "O_DIRECTORY", None))
        if directory_flag is None:
            raise ProfileError("현재 플랫폼은 안전한 디렉터리 열기를 지원하지 않습니다.")
        flags |= directory_flag
    return flags


@contextmanager
def _open_allowed_root(config: ProfileConfig) -> Iterator[int]:
    try:
        descriptor = os.open(
            config.allowed_root,
            _secure_open_flags(directory=True),
        )
    except OSError as error:
        raise ProfileError("allowed_root를 안전하게 다시 열 수 없습니다.") from error
    try:
        status = os.fstat(descriptor)
        if (
            not stat.S_ISDIR(status.st_mode)
            or status.st_dev != config._allowed_root_device
            or status.st_ino != config._allowed_root_inode
        ):
            raise ProfileError("allowed_root가 검사 이후 변경되었습니다.")
        yield descriptor
    finally:
        os.close(descriptor)


def _open_relative_file(root_descriptor: int, relative_path: str) -> int:
    parts = PurePosixPath(relative_path).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise ProfileError("안전하지 않은 상대 파일 경로입니다.")

    current_descriptor = os.dup(root_descriptor)
    try:
        for component in parts[:-1]:
            next_descriptor = os.open(
                component,
                _secure_open_flags(directory=True),
                dir_fd=current_descriptor,
            )
            os.close(current_descriptor)
            current_descriptor = next_descriptor
        return os.open(
            parts[-1],
            _secure_open_flags(),
            dir_fd=current_descriptor,
        )
    except OSError as error:
        raise ProfileError("분석 파일을 심볼릭 링크 없이 다시 열 수 없습니다.") from error
    finally:
        os.close(current_descriptor)


@contextmanager
def _secure_snapshot(
    root_descriptor: int,
    item: _DiscoveredFile,
    *,
    config: ProfileConfig,
) -> Iterator[_FileSnapshot]:
    descriptor = _open_relative_file(root_descriptor, item.relative_path)
    source = os.fdopen(descriptor, "rb", closefd=True)
    snapshot = tempfile.SpooledTemporaryFile(
        max_size=SNAPSHOT_MEMORY_LIMIT,
        mode="w+b",
    )
    try:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode) or not _identity_matches(
            before,
            item.identity,
        ):
            raise ProfileError("분석 파일이 검사 이후 변경되었습니다.")

        digest = hashlib.sha256()
        copied = 0
        while chunk := source.read(1024 * 1024):
            copied += len(chunk)
            if copied > config.max_file_bytes:
                raise ProfileError("분석 중 파일 크기가 허용 한도를 초과했습니다.")
            digest.update(chunk)
            snapshot.write(chunk)

        after = os.fstat(source.fileno())
        if not _identity_matches(after, item.identity) or copied != before.st_size:
            raise ProfileError("분석 파일이 스냅샷 생성 중 변경되었습니다.")

        snapshot.seek(0)
        yield _FileSnapshot(
            stream=cast(BinaryIO, snapshot),
            digest=digest.digest(),
            size_bytes=copied,
        )
    except OSError as error:
        raise ProfileError("분석 파일의 안전한 스냅샷을 만들 수 없습니다.") from error
    finally:
        source.close()
        snapshot.close()


def _update_dataset_hash(
    dataset_hash: _HashWriter,
    relative_path: str,
    file_digest: bytes,
) -> None:
    path_bytes = relative_path.encode("utf-8")
    dataset_hash.update(len(path_bytes).to_bytes(8, byteorder="big"))
    dataset_hash.update(path_bytes)
    dataset_hash.update(len(file_digest).to_bytes(8, byteorder="big"))
    dataset_hash.update(file_digest)


def _records_for_file(
    item: _DiscoveredFile,
    handle: TextIO,
    *,
    config: ProfileConfig,
) -> tuple[Iterator[_Record], tuple[str, ...]]:
    if item.format == "csv":
        return _iter_delimited(handle, delimiter=",", config=config)
    if item.format == "tsv":
        return _iter_delimited(handle, delimiter="\t", config=config)
    if item.format == "jsonl":
        return _iter_jsonl(handle, config=config), ()
    return _iter_txt(handle), ()


def _iter_txt(handle: TextIO) -> Iterator[_Record]:
    for line in handle:
        value = line.rstrip("\r\n")
        yield _Record(
            value=value,
            canonical=b"txt\0" + value.encode("utf-8"),
            length=len(value),
            is_empty=_is_empty(value),
            is_invalid=False,
            sampleable=True,
        )


def _iter_jsonl(
    handle: TextIO,
    *,
    config: ProfileConfig,
) -> Iterator[_Record]:
    for line in handle:
        raw = line.rstrip("\r\n")
        stripped = raw.strip()
        if not stripped:
            yield _Record(
                value=None,
                canonical=b"jsonl\0",
                length=0,
                is_empty=True,
                is_invalid=False,
                sampleable=False,
            )
            continue
        try:
            value = json.loads(
                stripped,
                object_pairs_hook=unique_json_object,
                parse_constant=_reject_json_constant,
            )
        except (json.JSONDecodeError, ValueError, RecursionError):
            yield _Record(
                value=None,
                canonical=b"invalid-jsonl\0" + stripped.encode("utf-8"),
                length=len(raw),
                is_empty=False,
                is_invalid=True,
                sampleable=False,
            )
            continue
        if isinstance(value, dict):
            _validate_column_names(tuple(value), config=config)
        try:
            canonical = b"jsonl\0" + json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            yield _Record(
                value=None,
                canonical=b"invalid-jsonl\0" + stripped.encode("utf-8"),
                length=len(raw),
                is_empty=False,
                is_invalid=True,
                sampleable=False,
            )
            continue
        structured = value if isinstance(value, dict) else None
        yield _Record(
            value=structured if structured is not None else _json_scalar_text(value),
            canonical=canonical,
            length=len(raw),
            is_empty=_is_empty(value),
            is_invalid=False,
            sampleable=True,
        )


def _iter_delimited(
    handle: TextIO,
    *,
    delimiter: str,
    config: ProfileConfig,
) -> tuple[Iterator[_Record], tuple[str, ...]]:
    reader = csv.reader(handle, delimiter=delimiter)
    try:
        first_row = next(reader)
    except StopIteration:
        return iter(()), ()

    if config.has_header:
        columns = _unique_column_names(first_row, config=config)
        first_data_row: list[str] | None = None
    else:
        _validate_column_count(len(first_row), config=config)
        columns = tuple(f"column_{index + 1}" for index in range(len(first_row)))
        first_data_row = first_row

    def rows() -> Iterator[_Record]:
        if first_data_row is not None:
            yield _delimited_record(first_data_row, columns, config=config)
        for raw_row in reader:
            yield _delimited_record(raw_row, columns, config=config)

    return rows(), columns


def _delimited_record(
    raw_row: list[str],
    columns: tuple[str, ...],
    *,
    config: ProfileConfig,
) -> _Record:
    _validate_column_count(len(raw_row), config=config)
    value: StructuredRecord = {
        column: raw_row[index] for index, column in enumerate(columns) if index < len(raw_row)
    }
    for index, extra in enumerate(raw_row[len(columns) :], start=1):
        value[f"__extra_{index}"] = extra
    canonical = b"tabular\0" + json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return _Record(
        value=value,
        canonical=canonical,
        length=sum(len(cell) for cell in raw_row),
        is_empty=not raw_row or all(_is_empty(cell) for cell in raw_row),
        is_invalid=len(raw_row) != len(columns),
        sampleable=True,
    )


def _unique_column_names(
    raw_header: list[str],
    *,
    config: ProfileConfig,
) -> tuple[str, ...]:
    _validate_column_count(len(raw_header), config=config)
    names: list[str] = []
    occurrences: Counter[str] = Counter()
    for index, value in enumerate(raw_header):
        base = value.strip() or f"column_{index + 1}"
        _validate_column_name(base, config=config)
        occurrences[base] += 1
        suffix = occurrences[base]
        name = base if suffix == 1 else f"{base}_{suffix}"
        _validate_column_name(name, config=config)
        names.append(name)
    return tuple(names)


def _reservoir_add(
    reservoir: list[_Record],
    record: _Record,
    *,
    population_index: int,
    sample_size: int,
    randomizer: random.Random,
) -> None:
    if len(reservoir) < sample_size:
        reservoir.append(record)
        return
    selected = randomizer.randrange(population_index)
    if selected < sample_size:
        reservoir[selected] = record


def _profile_columns(
    samples: list[_Record],
    *,
    config: ProfileConfig,
) -> tuple[ColumnProfile, ...]:
    structured = [record.value for record in samples if isinstance(record.value, dict)]
    column_names = sorted({column for record in structured for column in record})
    _validate_column_names(tuple(column_names), config=config)
    profiles: list[ColumnProfile] = []
    for name in column_names:
        present = 0
        empty = 0
        lengths: list[int] = []
        unique_hashes: set[bytes] = set()
        for record in structured:
            if name not in record:
                continue
            present += 1
            value = record[name]
            if _is_empty(value):
                empty += 1
                continue
            rendered = _stable_value(value)
            lengths.append(len(rendered))
            unique_hashes.add(hashlib.sha256(rendered.encode("utf-8")).digest())
        profiles.append(
            ColumnProfile(
                name=name,
                analyzed_records=len(structured),
                present_count=present,
                missing_count=len(structured) - present,
                empty_count=empty,
                non_empty_count=present - empty,
                unique_non_empty_count=len(unique_hashes),
                value_length=_numeric_summary(lengths),
            )
        )
    return tuple(profiles)


def _select_label_column(
    columns: tuple[ColumnProfile, ...],
    requested: str | None,
    *,
    config: ProfileConfig,
) -> str | None:
    available = {column.name for column in columns}
    if requested is not None:
        if not config.include_column_names and _is_public_column_identifier(requested):
            matches = sorted(
                name for name in available if _public_column_name(name, config=config) == requested
            )
            if len(matches) > 1:
                raise ProfileError("비공개 열 식별자가 둘 이상의 열과 일치합니다.")
            if matches:
                return matches[0]
        return requested
    return next((candidate for candidate in AUTO_LABEL_COLUMNS if candidate in available), None)


def _label_distribution(
    samples: list[_Record],
    label_column: str | None,
    *,
    max_values: int,
    include_values: bool,
) -> dict[str, int]:
    if label_column is None:
        return {}
    counts: Counter[str] = Counter()
    for record in samples:
        if not isinstance(record.value, dict):
            continue
        value = record.value.get(label_column)
        if _is_empty(value):
            continue
        rendered = _stable_value(value)
        key = (
            _public_label_value(rendered)
            if include_values
            else f"sha256:{hashlib.sha256(rendered.encode()).hexdigest()[:16]}"
        )
        counts[key] += 1

    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    selected = ordered[:max_values]
    result = dict(selected)
    omitted = sum(count for _, count in ordered[max_values:])
    if omitted:
        result["__other__"] = omitted
    return result


def _warnings(
    *,
    aggregate: _Aggregate,
    analyzed_size: int,
    selected_label: str | None,
    requested_label: str | None,
    label_distribution: dict[str, int],
    encodings: Mapping[TextEncoding, int],
) -> tuple[str, ...]:
    warnings: list[str] = []
    converted = [
        f"{label} {encodings[encoding]}개"
        for encoding, label in ENCODING_LABELS.items()
        if encoding != "utf-8-sig" and encodings.get(encoding)
    ]
    if converted:
        warnings.append(f"UTF-8이 아닌 파일을 변환해 읽었습니다({', '.join(converted)}).")
    if analyzed_size < aggregate.sample_population:
        warnings.append("열·길이·라벨 통계는 결정적으로 선택한 샘플을 기준으로 계산했습니다.")
    if aggregate.invalid_record_count:
        warnings.append("해석할 수 없거나 열 수가 맞지 않는 레코드가 포함되어 있습니다.")
    if requested_label is not None and not label_distribution:
        warnings.append(
            f"요청한 라벨 열 {requested_label!r}에서 비어 있지 않은 값을 찾지 못했습니다."
        )
    elif selected_label is None:
        warnings.append(
            "라벨 열을 지정하거나 자동으로 식별하지 못해 라벨 분포를 계산하지 않았습니다."
        )
    return tuple(warnings)


def _profile_type(formats: tuple[str, ...]) -> str:
    has_tabular = any(value in {"csv", "tsv"} for value in formats)
    has_text = any(value in {"jsonl", "txt"} for value in formats)
    if has_tabular and has_text:
        return "mixed"
    return "tabular" if has_tabular else "text"


def _numeric_summary(values: Iterable[int]) -> NumericSummary:
    observations = list(values)
    if not observations:
        return NumericSummary(count=0, minimum=None, maximum=None, mean=None)
    return NumericSummary(
        count=len(observations),
        minimum=min(observations),
        maximum=max(observations),
        mean=sum(observations) / len(observations),
    )


def _validate_column_count(count: int, *, config: ProfileConfig) -> None:
    if count > config.max_columns:
        raise ProfileError(f"열 수가 허용 한도 {config.max_columns}개를 초과했습니다.")


def _validate_column_name(name: str, *, config: ProfileConfig) -> None:
    if len(name) > config.max_column_name_length:
        raise ProfileError(
            f"열 이름 길이가 허용 한도 {config.max_column_name_length}자를 초과했습니다."
        )


def _validate_column_names(
    names: tuple[str, ...],
    *,
    config: ProfileConfig,
) -> None:
    _validate_column_count(len(names), config=config)
    for name in names:
        _validate_column_name(name, config=config)


def _public_column_name(name: str, *, config: ProfileConfig) -> str:
    if not config.include_column_names:
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
        return f"sha256:{digest}"

    escaped = "".join(_visible_character(character) for character in name)
    if len(escaped) <= config.max_column_name_length:
        return escaped
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    prefix_length = config.max_column_name_length - len(digest) - 1
    return f"{escaped[:prefix_length]}~{digest}"


def _public_label_selector(name: str, *, config: ProfileConfig) -> str:
    if not config.include_column_names and _is_public_column_identifier(name):
        return name
    return _public_column_name(name, config=config)


def _is_public_column_identifier(value: str) -> bool:
    return (
        len(value) == 23
        and value.startswith("sha256:")
        and all(character in "0123456789abcdef" for character in value[7:])
    )


def _visible_character(character: str) -> str:
    codepoint = ord(character)
    if codepoint < 32 or 0x7F <= codepoint <= 0x9F or codepoint in BIDI_CONTROL_CODEPOINTS:
        return f"⟦U+{codepoint:04X}⟧"
    return character


def _public_label_value(value: str) -> str:
    escaped = "".join(_visible_character(character) for character in value)
    prefix = "value:"
    maximum_length = 4_096
    if len(prefix) + len(escaped) <= maximum_length:
        return f"{prefix}{escaped}"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    available = maximum_length - len(prefix) - len(digest) - 1
    return f"{prefix}{escaped[:available]}~{digest}"


def _is_empty(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return False


def _stable_value(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _json_scalar_text(value: object) -> str:
    return _stable_value(value)


def _reject_json_constant(value: str) -> object:
    raise ValueError(f"표준 JSON 상수가 아닙니다: {value}")
