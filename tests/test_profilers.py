from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

import kodfc.profilers.local as profiler_local
from kodfc.mcp_contract import _NEXT_ACTIONS
from kodfc.profilers import ProfileConfig, ProfileError, profile_path


def _config(root: Path, **overrides: object) -> ProfileConfig:
    values: dict[str, object] = {
        "allowed_root": root,
        "sample_size": 100,
        "max_file_bytes": 1024 * 1024,
        "max_total_bytes": 2 * 1024 * 1024,
    }
    values.update(overrides)
    return ProfileConfig(**values)  # type: ignore[arg-type]


def test_profiles_text_and_tabular_directory_without_exposing_records(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    text = data / "sentences.txt"
    text.write_text("안녕\n\n안녕\n길이가 긴 문장\n", encoding="utf-8")
    csv_file = data / "samples.csv"
    csv_file.write_text(
        "text,label,note\nhello,A,\nworld,B,x\nhello,A,\nmissing,,\n",
        encoding="utf-8",
    )
    jsonl = data / "items.jsonl"
    jsonl.write_text(
        '{"text":"첫째","label":"A"}\n{"label":"A","text":"첫째"}\nnot-json\n\n',
        encoding="utf-8",
    )
    original_contents = {path: path.read_bytes() for path in (text, csv_file, jsonl)}

    report = profile_path(
        data,
        config=_config(
            tmp_path,
            label_column="label",
            include_label_values=True,
            include_column_names=True,
        ),
    )
    document = report.to_dict()

    assert report.profile_type == "mixed"
    assert report.file_count == 3
    assert report.record_count == 12
    assert report.empty_record_count == 2
    assert report.invalid_record_count == 1
    assert report.tool_version == "0.1.0"
    assert report.input_fingerprint.startswith("sha256:")
    assert len(report.input_fingerprint) == len("sha256:") + 64
    assert report.duplicate_signal.duplicate_record_count >= 3
    assert report.label_distribution == {"value:A": 4, "value:B": 1}
    assert {column.name for column in report.columns} >= {"text", "label", "note"}
    assert next(column for column in report.columns if column.name == "note").empty_count == 3
    assert json.loads(report.to_json())["record_count"] == 12
    assert "안녕" not in json.dumps(document, ensure_ascii=False)
    assert {path: path.read_bytes() for path in original_contents} == original_contents


def test_profiles_csv_and_tsv_columns_and_missing_values(tmp_path: Path) -> None:
    data = tmp_path / "tables"
    data.mkdir()
    (data / "one.csv").write_text("feature,label\nx,yes\ny\n", encoding="utf-8")
    (data / "two.tsv").write_text("feature\tlabel\nz\tno\n", encoding="utf-8")

    report = profile_path(
        data,
        config=_config(
            tmp_path,
            label_column="label",
            include_label_values=True,
            include_column_names=True,
        ),
    )
    label = next(column for column in report.columns if column.name == "label")

    assert report.profile_type == "tabular"
    assert report.formats == ("csv", "tsv")
    assert report.invalid_record_count == 1
    assert label.missing_count == 1
    assert report.label_distribution == {"value:no": 1, "value:yes": 1}


def test_deterministic_reservoir_sampling(tmp_path: Path) -> None:
    path = tmp_path / "records.jsonl"
    path.write_text(
        "".join(
            json.dumps({"text": f"record-{index}", "label": str(index % 3)}) + "\n"
            for index in range(100)
        ),
        encoding="utf-8",
    )
    config = _config(
        tmp_path,
        sample_size=7,
        seed=42,
        label_column="label",
        max_label_values=7,
    )

    first = profile_path(path, config=config)
    second = profile_path(path, config=config)

    assert first.to_dict() == second.to_dict()
    assert first.input_fingerprint == second.input_fingerprint
    assert first.sampling.population_size == 100
    assert first.sampling.analyzed_size == 7
    assert any("샘플" in warning for warning in first.warnings)


def test_relative_file_path_and_auto_label_detection(tmp_path: Path) -> None:
    path = tmp_path / "dataset.csv"
    path.write_text("value,target\n1,cat\n2,dog\n", encoding="utf-8")

    report = profile_path(
        Path("dataset.csv"),
        config=_config(
            tmp_path,
            include_label_values=True,
            include_column_names=True,
        ),
    )

    assert report.input_path == "dataset.csv"
    assert report.label_column == "target"
    assert report.label_distribution == {"value:cat": 1, "value:dog": 1}
    assert report.files[0].path == "dataset.csv"


def test_redacts_label_values_by_default(tmp_path: Path) -> None:
    path = tmp_path / "sensitive.csv"
    path.write_text("text,label\none,private-class\ntwo,private-class\n", encoding="utf-8")

    report = profile_path(path, config=_config(tmp_path))
    serialized = report.to_json()

    assert report.label_value_mode == "sha256"
    assert "private-class" not in serialized
    assert list(report.label_distribution) == [
        f"sha256:{hashlib.sha256(b'private-class').hexdigest()[:16]}"
    ]


def test_duplicate_signal_distinguishes_formats_and_tabular_schemas(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "one.txt").write_text("1\n", encoding="utf-8")
    (data / "two.jsonl").write_text("1\n", encoding="utf-8")
    (data / "first.csv").write_text("left\nsame\n", encoding="utf-8")
    (data / "second.csv").write_text("right\nsame\n", encoding="utf-8")

    report = profile_path(data, config=_config(tmp_path))

    assert report.record_count == 4
    assert report.duplicate_signal.duplicate_record_count == 0
    assert report.duplicate_signal.method == "sha256_format_aware_canonical_record"


def test_rejects_path_outside_allowed_root_and_symlink(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8")

    with pytest.raises(ProfileError, match="allowed_root"):
        profile_path(outside, config=_config(root))

    link = root / "linked.txt"
    link.symlink_to(outside)
    with pytest.raises(ProfileError, match="심볼릭 링크"):
        profile_path(link, config=_config(root))


def test_rejects_file_count_size_and_record_limits(tmp_path: Path) -> None:
    many = tmp_path / "many"
    many.mkdir()
    (many / "one.txt").write_text("1\n", encoding="utf-8")
    (many / "two.txt").write_text("2\n", encoding="utf-8")

    with pytest.raises(ProfileError, match="파일 수"):
        profile_path(many, config=_config(tmp_path, max_files=1))

    large = tmp_path / "large.txt"
    large.write_text("1234567890", encoding="utf-8")
    with pytest.raises(ProfileError, match="파일 크기"):
        profile_path(
            large,
            config=_config(tmp_path, max_file_bytes=5, max_total_bytes=10),
        )

    records = tmp_path / "records.txt"
    records.write_text("1\n2\n3\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="레코드 수"):
        profile_path(
            records,
            config=_config(
                tmp_path,
                max_records=2,
                sample_size=2,
                max_label_values=2,
            ),
        )


def test_rejects_unsupported_or_empty_directory(tmp_path: Path) -> None:
    unsupported = tmp_path / "data.bin"
    unsupported.write_bytes(b"\x00\x01")
    with pytest.raises(ProfileError, match="지원 형식"):
        profile_path(unsupported, config=_config(tmp_path))

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ProfileError, match="분석 가능한"):
        profile_path(empty, config=_config(tmp_path))


def test_config_normalizes_label_and_reports_missing_root_in_korean(tmp_path: Path) -> None:
    config = _config(tmp_path, label_column=" label ")
    assert config.label_column == "label"
    assert ProfileConfig(allowed_root=tmp_path, sample_size=10).max_label_values == 10

    with pytest.raises(ValueError, match="존재하는 디렉터리"):
        ProfileConfig(allowed_root=tmp_path / "missing")


def test_rejects_symlink_swap_after_discovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    inside = root / "data.csv"
    inside.write_text("label\nsafe\n", encoding="utf-8")
    outside = tmp_path / "outside.csv"
    outside.write_text("label\nEXTERNAL-SECRET\n", encoding="utf-8")
    original_discover = profiler_local._discover_files

    def discover_then_swap(
        target: Path,
        *,
        config: ProfileConfig,
    ) -> tuple[profiler_local._DiscoveredFile, ...]:
        discovered = original_discover(target, config=config)
        inside.unlink()
        inside.symlink_to(outside)
        return discovered

    monkeypatch.setattr(profiler_local, "_discover_files", discover_then_swap)

    with pytest.raises(ProfileError, match="심볼릭 링크 없이 다시 열"):
        profile_path(inside, config=_config(root))


def test_rejects_regular_file_replacement_after_discovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "allowed"
    root.mkdir()
    inside = root / "data.txt"
    inside.write_text("original\n", encoding="utf-8")
    replacement = root / "replacement.txt"
    replacement.write_text("replacement\n", encoding="utf-8")
    original_discover = profiler_local._discover_files

    def discover_then_replace(
        target: Path,
        *,
        config: ProfileConfig,
    ) -> tuple[profiler_local._DiscoveredFile, ...]:
        discovered = original_discover(target, config=config)
        os.replace(replacement, inside)
        return discovered

    monkeypatch.setattr(profiler_local, "_discover_files", discover_then_replace)

    with pytest.raises(ProfileError, match="검사 이후 변경"):
        profile_path(inside, config=_config(root))


def test_headerless_data_and_column_names_are_private_by_default(tmp_path: Path) -> None:
    path = tmp_path / "headerless.csv"
    path.write_text("Alice,010-1234-5678\nBob,010-9999-0000\n", encoding="utf-8")

    private_report = profile_path(
        path,
        config=_config(tmp_path, has_header=False),
    )
    private_text = private_report.to_json()

    assert private_report.record_count == 2
    assert "Alice" not in private_text
    assert "010-1234-5678" not in private_text
    assert all(column.name.startswith("sha256:") for column in private_report.columns)

    named_report = profile_path(
        path,
        config=_config(
            tmp_path,
            has_header=False,
            include_column_names=True,
        ),
    )
    assert [column.name for column in named_report.columns] == ["column_1", "column_2"]


def test_plain_column_names_escape_controls_and_bidi(tmp_path: Path) -> None:
    escape = "\x1b"
    bidi = "\u202e"
    path = tmp_path / "unsafe.csv"
    path.write_text(f"name{escape}[31m,safe{bidi}evil\nx,y\n", encoding="utf-8")

    report = profile_path(
        path,
        config=_config(tmp_path, include_column_names=True),
    )
    serialized = report.to_json()

    assert escape not in serialized
    assert bidi not in serialized
    assert "⟦U+001B⟧" in serialized
    assert "⟦U+202E⟧" in serialized


def test_plain_label_other_sentinel_does_not_overwrite_real_class(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    path.write_text("label\n__other__\n__other__\nx\n", encoding="utf-8")
    report = profile_path(
        path,
        config=_config(
            tmp_path,
            label_column="label",
            include_label_values=True,
            max_label_values=1,
        ),
    )

    assert report.label_distribution == {
        "value:__other__": 2,
        "__other__": 1,
    }


def test_plain_label_values_escape_controls_and_limit_report_key_length(tmp_path: Path) -> None:
    value = f"private\x1b\u202e{'x' * 5_000}"
    path = tmp_path / "labels.csv"
    path.write_text(f"label\n{value}\n", encoding="utf-8")

    report = profile_path(
        path,
        config=_config(
            tmp_path,
            label_column="label",
            include_label_values=True,
        ),
    )
    key = next(iter(report.label_distribution))

    assert "\x1b" not in key
    assert "\u202e" not in key
    assert "⟦U+001B⟧" in key
    assert "⟦U+202E⟧" in key
    assert len(key) <= 4_096


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"seed": 2**63}, "signed 64-bit"),
        ({"sample_size": 100_001}, "sample_size"),
        ({"max_records": 100_000_001}, "max_records"),
        ({"max_files": 100_001}, "max_files"),
        ({"max_total_bytes": 64 * 1024**3 + 1}, "max_total_bytes"),
        ({"sample_size": 10, "max_label_values": 11}, "max_label_values"),
        ({"max_columns": 100_001}, "max_columns"),
        ({"max_column_name_length": 1_025}, "max_column_name_length"),
    ],
)
def test_config_rejects_unsafe_hard_limits(
    tmp_path: Path,
    overrides: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        _config(tmp_path, **overrides)


def test_rejects_excessive_header_width_and_name_length(tmp_path: Path) -> None:
    too_many = tmp_path / "too-many.csv"
    too_many.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="열 수"):
        profile_path(too_many, config=_config(tmp_path, max_columns=2))

    too_long = tmp_path / "too-long.csv"
    too_long.write_text(f"{'x' * 33}\nvalue\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="열 이름 길이"):
        profile_path(
            too_long,
            config=_config(tmp_path, max_column_name_length=32),
        )


def test_unknown_home_path_becomes_profile_error(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="사용자 홈"):
        profile_path(
            Path("~kodfc-user-that-does-not-exist/data.csv"),
            config=_config(tmp_path),
        )


@pytest.mark.parametrize(("encoding", "label"), [("cp949", "CP949"), ("utf-16", "UTF-16")])
def test_korean_encodings_give_the_same_statistics_as_utf8(
    tmp_path: Path, encoding: str, label: str
) -> None:
    text = "이름,label\n똠방각하,서울\n라마바,부산\n라마바,부산\n"
    reports = {}
    for name in ("utf-8", encoding):
        root = tmp_path / name
        root.mkdir()
        (root / "data.csv").write_text(text, encoding=name)
        config = ProfileConfig(allowed_root=root, include_column_names=True)
        reports[name] = profile_path(Path("data.csv"), config=config)
    plain, converted = reports["utf-8"], reports[encoding]
    assert converted.files[0].columns == ("이름", "label")
    assert (converted.columns, converted.label_distribution, converted.duplicate_signal) == (
        plain.columns,
        plain.label_distribution,
        plain.duplicate_signal,
    )
    notice = f"UTF-8이 아닌 파일을 변환해 읽었습니다({label} 1개)."
    assert notice in converted.warnings and not any("변환" in item for item in plain.warnings)


def test_undecodable_file_is_rejected_with_a_reason(tmp_path: Path) -> None:
    (tmp_path / "broken.csv").write_bytes(b"name\ncaf\xe9 au lait\n")
    with pytest.raises(ProfileError) as raised:
        profile_path(Path("broken.csv"), config=ProfileConfig(allowed_root=tmp_path))
    assert raised.value.code == "UNSUPPORTED_ENCODING" and "broken.csv" in raised.value.detail
    assert "UNSUPPORTED_ENCODING" in _NEXT_ACTIONS
