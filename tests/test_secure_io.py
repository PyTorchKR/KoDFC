from __future__ import annotations

import os
from pathlib import Path

import pytest

import kodfc.secure_io as secure_io_module
from kodfc.secure_io import read_repository_file, stat_identity


def test_directory_identity_ignores_unrelated_new_entries(tmp_path: Path) -> None:
    before = stat_identity(tmp_path.lstat())
    (tmp_path / "unrelated.swp").write_text("x", encoding="utf-8")

    assert stat_identity(tmp_path.lstat()) == before


def test_directory_identity_detects_replacement(tmp_path: Path) -> None:
    target = tmp_path / "evidence"
    target.mkdir()
    before = stat_identity(target.lstat())
    target.rename(tmp_path / "evidence-original")
    target.mkdir()

    assert stat_identity(target.lstat()) != before


def test_file_identity_detects_content_change(tmp_path: Path) -> None:
    target = tmp_path / "ledger.jsonl"
    target.write_text("a\n", encoding="utf-8")
    before = stat_identity(target.lstat())
    target.write_text("changed\n", encoding="utf-8")

    assert stat_identity(target.lstat()) != before


def test_read_survives_sibling_created_during_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = tmp_path / "evidence" / "program"
    directory.mkdir(parents=True)
    (directory / "ledger.jsonl").write_text("{}\n", encoding="utf-8")
    original_read = secure_io_module.os.read
    created = False

    def create_sibling_after_read(file_descriptor: int, count: int) -> bytes:
        nonlocal created
        payload = original_read(file_descriptor, count)
        if not created:
            created = True
            (directory / "other-ledger.jsonl").write_text("{}\n", encoding="utf-8")
            (tmp_path / ".coverage").write_text("", encoding="utf-8")
        return payload

    monkeypatch.setattr(secure_io_module.os, "read", create_sibling_after_read)

    present, payload, message = read_repository_file(
        tmp_path,
        ("evidence", "program", "ledger.jsonl"),
        max_bytes=1024,
    )

    assert created
    assert (present, payload, message) == (True, b"{}\n", None)


def test_read_reports_missing_file_without_error(tmp_path: Path) -> None:
    assert read_repository_file(tmp_path, ("evidence", "missing.jsonl"), max_bytes=8) == (
        False,
        None,
        None,
    )


def test_read_rejects_symlink_hardlink_and_oversize_without_absolute_path(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real.jsonl"
    real.write_text("{}\n", encoding="utf-8")
    (tmp_path / "link.jsonl").symlink_to(real)
    os.link(real, tmp_path / "hard.jsonl")

    for name in ("link.jsonl", "hard.jsonl"):
        present, payload, message = read_repository_file(tmp_path, (name,), max_bytes=1024)
        assert payload is None
        assert message is not None
        assert str(tmp_path) not in message

    (tmp_path / "big.jsonl").write_text("x" * 32, encoding="utf-8")
    present, payload, message = read_repository_file(tmp_path, ("big.jsonl",), max_bytes=8)
    assert present
    assert payload is None
    assert message is not None and "8바이트" in message


def test_read_rejects_empty_parts(tmp_path: Path) -> None:
    present, payload, message = read_repository_file(tmp_path, (), max_bytes=8)

    assert (present, payload) == (False, None)
    assert message is not None
