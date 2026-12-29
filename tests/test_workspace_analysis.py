from __future__ import annotations

import os
from pathlib import Path

import pytest

from kodfc.analysis import load_report, preview_location, profile_location
from kodfc.errors import KODFCError
from kodfc.providers.base import ProviderDataset, SavedFile
from kodfc.workspace import DataRoot, Workspace, parse_data_root


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    private = tmp_path / "private"
    shared = tmp_path / "shared"
    private.mkdir()
    shared.mkdir()
    (private / "labels.csv").write_text(
        "text,label\n좋아요,pos\n별로예요,neg\n좋아요,pos\n", encoding="utf-8"
    )
    (shared / "rows.jsonl").write_text(
        '{"id": 1, "date": "2026-01-02", "text": "가"}\n{"id": 2, "date": "2026-01-03"}\n',
        encoding="utf-8",
    )
    return Workspace(
        tmp_path / "ws",
        {
            "private": DataRoot("private", private.resolve()),
            "shared": DataRoot("shared", shared.resolve(), preview=True),
        },
    )


def _download(workspace: Workspace) -> str:
    directory, location = workspace.download_dir("kosis", "101:DT_SYN")
    (directory / "data.csv").write_text("PRD_DE,DT\n2024,10\n2025,11\n", encoding="utf-8")
    dataset = ProviderDataset(
        "kosis", "101:DT_SYN", "합성 통계", "https://kosis.kr/x", access_type="api_key"
    )
    workspace.record_source(directory, dataset, [SavedFile("data.csv", 27, "0" * 64)])
    return location


@pytest.mark.parametrize(
    "location",
    [
        "/etc/passwd",
        "~/x",
        "downloads/../..",
        "reports/x",
        "@private/../x",
        "",
        "a\\b",
        "@nope",
        "@private/.env",
        "@shared/.git/config",
    ],
)
def test_locations_outside_roots_are_rejected(workspace: Workspace, location: str) -> None:
    with pytest.raises(KODFCError) as raised:
        workspace.resolve(location)
    assert raised.value.code in {"INVALID_LOCATION", "LOCATION_NOT_FOUND"}


def test_symlink_inside_root_is_rejected(workspace: Workspace, tmp_path: Path) -> None:
    secret = tmp_path / "secret.csv"
    secret.write_text("a\n1\n", encoding="utf-8")
    os.symlink(secret, workspace.data_roots["shared"].path / "link.csv")
    with pytest.raises(KODFCError, match="INVALID_LOCATION"):
        workspace.resolve("@shared/link.csv")
    listed = workspace.list_files("@shared")["files"]
    assert [item["path"] for item in listed] == ["rows.jsonl"]


def test_data_root_argument_parsing(tmp_path: Path) -> None:
    root = parse_data_root(f"mine={tmp_path}:preview")
    assert (root.name, root.preview, root.path) == ("mine", True, tmp_path.resolve())
    assert parse_data_root(f"mine={tmp_path}").preview is False
    for bad in ("mine", "BAD NAME=/tmp", f"x={tmp_path}/missing"):
        with pytest.raises(KODFCError, match="INVALID_DATA_ROOT"):
            parse_data_root(bad)
    with pytest.raises(KODFCError, match="INVALID_DATA_ROOT"):
        Workspace(tmp_path / "ws", {"up": DataRoot("up", tmp_path.resolve())})


def test_download_manifest_and_overview(workspace: Workspace) -> None:
    location = _download(workspace)
    assert location == "downloads/kosis/101_DT_SYN"
    overview = workspace.overview()
    assert overview["downloads"][0]["ref"] == "kosis:101:DT_SYN"
    assert {"location": "@shared", "preview_allowed": True} in overview["data_roots"]
    source = workspace.source_of(workspace.resolve(location + "/data.csv"))
    assert source is not None and source["title"] == "합성 통계"
    assert workspace.list_files(location)["files"] == [{"path": "data.csv", "size_bytes": 26}]


def test_profile_hides_names_and_values_unless_preview_allowed(workspace: Workspace) -> None:
    hidden = profile_location(workspace, "@private/labels.csv", label_column="label")
    assert hidden["record_count"] == 3 and hidden["raw_values_visible"] is False
    assert hidden["column_name_mode"] == "sha256"
    assert "label" not in str(hidden["columns"]) and "pos" not in str(hidden)
    assert hidden["duplicate_signal"]["duplicate_record_count"] == 1
    with pytest.raises(KODFCError, match="PREVIEW_NOT_ALLOWED"):
        profile_location(workspace, "@private/labels.csv", include_label_values=True)

    location = _download(workspace)
    shown = profile_location(workspace, location)
    assert sorted(column["name"] for column in shown["columns"]) == ["DT", "PRD_DE"]
    saved = load_report(workspace, shown["report_id"])
    assert saved["location"] == location and saved["report"]["record_count"] == 2
    with pytest.raises(KODFCError, match="INVALID_REPORT_ID"):
        load_report(workspace, "../x")


def test_preview_requires_permission_and_infers_types(workspace: Workspace) -> None:
    with pytest.raises(KODFCError, match="PREVIEW_NOT_ALLOWED"):
        preview_location(workspace, "@private/labels.csv")
    preview = preview_location(workspace, "@shared/rows.jsonl", rows=2)
    assert preview["columns"] == ["id", "date", "text"]
    assert preview["rows"][1] == {"id": "2", "date": "2026-01-03", "text": "null"}
    assert preview["inferred_types"] == {"id": "integer", "date": "date_like", "text": "text"}
    csv_preview = preview_location(workspace, _download(workspace) + "/data.csv", rows=1)
    assert csv_preview["rows"] == [{"PRD_DE": "2024", "DT": "10"}]
    with pytest.raises(KODFCError, match="INVALID_LOCATION"):
        preview_location(workspace, "@shared")


def test_restricted_downloads_are_not_previewable_by_default(workspace: Workspace) -> None:
    directory, location = workspace.download_dir("aihub", "569")
    (directory / "data.csv").write_text("text,label\n가,a\n", encoding="utf-8")
    dataset = ProviderDataset(
        "aihub", "569", "합성", "https://aihub.or.kr/x", access_type="approval_required"
    )
    workspace.record_source(directory, dataset, [SavedFile("data.csv", 16, "0" * 64)])
    with pytest.raises(KODFCError, match="PREVIEW_NOT_ALLOWED"):
        preview_location(workspace, location + "/data.csv")
    assert profile_location(workspace, location)["column_name_mode"] == "sha256"
    # 출처 기록이 없는 폴더와 상위 폴더도 원문을 보여 주지 않는다.
    assert workspace.resolve("downloads").preview_allowed is False


def test_data_root_containing_the_key_folder_is_rejected(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".config" / "kodfc").mkdir(parents=True)
    with pytest.raises(KODFCError, match="INVALID_DATA_ROOT"):
        Workspace(
            tmp_path / "ws",
            {"home": DataRoot("home", home.resolve())},
            protected_dirs=[home / ".config" / "kodfc"],
        )


def test_slash_and_underscore_ids_get_different_folders(workspace: Workspace) -> None:
    _, first = workspace.download_dir("huggingface", "a_b/c")
    _, second = workspace.download_dir("huggingface", "a/b_c")
    assert first != second


def test_manifest_write_is_atomic_and_tolerates_broken_text(workspace: Workspace) -> None:
    import json

    location = _download(workspace)
    directory = workspace.resolve(location).path
    before = json.loads((directory / ".kodfc-source.json").read_text("utf-8"))
    broken = ProviderDataset(
        "kosis", "101:DT_SYN", "깨진 제목 \ud83d", "https://kosis.kr/x", access_type="api_key"
    )
    workspace.record_source(directory, broken, [SavedFile("more.csv", 1, "1" * 64)])
    after = json.loads((directory / ".kodfc-source.json").read_text("utf-8"))
    assert {item["path"] for item in after["files"]} == {"data.csv", "more.csv"}
    assert after["access_type"] == before["access_type"] == "api_key"
    assert [p.name for p in directory.iterdir() if p.name.endswith(".tmp")] == []


def test_preview_reads_cp949_and_reports_the_encoding(workspace: Workspace) -> None:
    root = workspace.data_roots["shared"].path
    (root / "cp949.csv").write_bytes("이름,지역\n가나다,서울\n".encode("cp949"))
    shown = preview_location(workspace, "@shared/cp949.csv")
    assert (shown["encoding"], shown["columns"]) == ("CP949", ["이름", "지역"])
    assert shown["rows"] == [{"이름": "가나다", "지역": "서울"}]

    # 앞부분만 읽으면 글자 가운데에서 잘릴 수 있다. 어디서 잘려도 CP949로 알아본다.
    for shift in range(12):
        body = "a" * shift + "\n" + "가나다,서울\n" * 30_000
        (root / "long.csv").write_bytes(("이름,지역\n" + body).encode("cp949"))
        shown = preview_location(workspace, "@shared/long.csv")
        assert shown["file_truncated"] is True and shown["encoding"] == "CP949"

    (root / "utf8.csv").write_text("이름\n가\n", encoding="utf-8")
    assert preview_location(workspace, "@shared/utf8.csv")["encoding"] == "UTF-8"
    (root / "broken.csv").write_bytes(b"name\ncaf\xe9 au lait\n")
    shown = preview_location(workspace, "@shared/broken.csv")
    assert shown["encoding"] == "unknown" and "깨져 보일 수" in shown["note"]
