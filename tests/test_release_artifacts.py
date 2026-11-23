from __future__ import annotations

import hashlib
import io
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

import kodfc.release_artifacts as release_artifacts

SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "release_artifacts.py"

MANIFEST_FILENAME = release_artifacts.MANIFEST_FILENAME
ReleaseArtifactError = release_artifacts.ReleaseArtifactError
inspect_sdist = release_artifacts.inspect_sdist
inspect_wheels = release_artifacts.inspect_wheels
main = release_artifacts.main
verify_checksums = release_artifacts.verify_checksums
write_checksums = release_artifacts.write_checksums

INTEGRATED_SDIST_REQUIRED = {
    "docs/program-evidence.md",
    "docs/end-to-end-tutorial.md",
    "docs/release-evidence.md",
    "docs/roadmap-readiness.md",
    "examples/end-to-end/nia-aihub-catalog.synthetic.csv",
    "evidence/program/README.md",
    "schemas/adapter-approval-record.schema.json",
    "schemas/external-user-session.schema.json",
    "schemas/monthly-gate-manifest.schema.json",
    "schemas/pytorch-run-report.schema.json",
    "schemas/release-publication-record.schema.json",
    "schemas/remote-ci-matrix-record.schema.json",
    "schemas/analysis-candidate-record.schema.json",
    "schemas/local-input.schema.json",
    "schemas/cpu-baseline.schema.json",
    "docs/local-input-contract.md",
    "docs/local-workflow.md",
    "scripts/poc_workflow_agent.py",
    "src/kodfc/local_input.py",
    "src/kodfc/local_workflow.py",
    "src/kodfc/cpu_baseline.py",
    "src/kodfc/release_artifacts.py",
    "src/kodfc/program/release_evidence.py",
    "src/kodfc/program/evidence_references.py",
    "src/kodfc/program/git_evidence.py",
    "src/kodfc/json_safety.py",
    "src/kodfc/program/remote_ci.py",
    "src/kodfc/program/roadmap_readiness.py",
    "src/kodfc/timestamps.py",
}
SDIST_REQUIRED = {
    "CHANGELOG.md",
    "PKG-INFO",
    "README.md",
    "SECURITY.md",
    "pyproject.toml",
    "acceptance/README.md",
    "acceptance/records.jsonl",
    "cards/README.md",
    "catalog/README.md",
    "catalog/datasets.jsonl",
    "catalog/sources.yaml",
    "catalog/taxonomy.yaml",
    "examples/pytorch/README.md",
    "docs/known-limitations.md",
    "docs/maintenance-security-policy.md",
    "docs/release-checklist.md",
    "reports/README.md",
    "schemas/acceptance-record.schema.json",
    "schemas/dataset-catalog.schema.json",
    "schemas/fitness-card.schema.json",
    "schemas/profile-report.schema.json",
    "scripts/release_artifacts.py",
    "scripts/smoke_installed_mcp.py",
} | INTEGRATED_SDIST_REQUIRED
INTEGRATED_WHEEL_REQUIRED = {
    "kodfc/program/execution_evidence.py",
    "kodfc/program/evidence_references.py",
    "kodfc/program/git_evidence.py",
    "kodfc/json_safety.py",
    "kodfc/program/program_evidence.py",
    "kodfc/pytorch_run_invariants.py",
    "kodfc/release_artifacts.py",
    "kodfc/program/release_evidence.py",
    "kodfc/program/remote_ci.py",
    "kodfc/program/roadmap_readiness.py",
    "kodfc/timestamps.py",
    "kodfc/schemas/adapter-approval-record.schema.json",
    "kodfc/schemas/external-user-session.schema.json",
    "kodfc/schemas/monthly-gate-manifest.schema.json",
    "kodfc/schemas/pytorch-run-report.schema.json",
    "kodfc/schemas/release-publication-record.schema.json",
    "kodfc/schemas/remote-ci-matrix-record.schema.json",
    "kodfc/schemas/analysis-candidate-record.schema.json",
    "kodfc/schemas/local-input.schema.json",
    "kodfc/schemas/cpu-baseline.schema.json",
    "kodfc/local_input.py",
    "kodfc/local_workflow.py",
    "kodfc/cpu_baseline.py",
}
WHEEL_REQUIRED = {
    "kodfc/__init__.py",
    "kodfc/cli.py",
    "kodfc/catalog_links.py",
    "kodfc/mcp_server.py",
    "kodfc/schemas/acceptance-record.schema.json",
    "kodfc/schemas/dataset-catalog.schema.json",
    "kodfc/schemas/fitness-card.schema.json",
    "kodfc/schemas/profile-report.schema.json",
    "kodfc-0.1.0.dist-info/METADATA",
    "kodfc-0.1.0.dist-info/RECORD",
    "kodfc-0.1.0.dist-info/WHEEL",
    "kodfc-0.1.0.dist-info/entry_points.txt",
} | INTEGRATED_WHEEL_REQUIRED


def _write_dist_artifacts(dist_dir: Path) -> tuple[Path, Path]:
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    sdist = dist_dir / "kodfc-0.1.0.tar.gz"
    wheel.write_bytes(b"deterministic wheel\n")
    sdist.write_bytes(b"deterministic sdist\n")
    return wheel, sdist


def _tar_entry(name: str, content: bytes = b"fixture\n") -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.size = len(content)
    info.mode = 0o644
    return info, content


def _write_sdist(
    path: Path,
    *,
    extra_entries: tuple[tuple[tarfile.TarInfo, bytes | None], ...] = (),
    omit: frozenset[str] = frozenset(),
) -> None:
    with tarfile.open(path, mode="w:gz", format=tarfile.PAX_FORMAT) as archive:
        for relative_path in sorted(SDIST_REQUIRED - omit):
            content = (
                b"Metadata-Version: 2.4\nName: kodfc\nVersion: 0.1.0\n\n"
                if relative_path == "PKG-INFO"
                else b"fixture\n"
            )
            info, content = _tar_entry(f"kodfc-0.1.0/{relative_path}", content)
            archive.addfile(info, io.BytesIO(content))
        for info, content in extra_entries:
            archive.addfile(info, None if content is None else io.BytesIO(content))


def _write_wheel(
    path: Path,
    *,
    extra_entries: tuple[tuple[zipfile.ZipInfo | str, bytes], ...] = (),
    omit: frozenset[str] = frozenset(),
) -> None:
    with zipfile.ZipFile(path, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(WHEEL_REQUIRED - omit):
            content = (
                b"Metadata-Version: 2.4\nName: kodfc\nVersion: 0.1.0\n\n"
                if name == "kodfc-0.1.0.dist-info/METADATA"
                else b"fixture\n"
            )
            archive.writestr(name, content)
        for name, content in extra_entries:
            archive.writestr(name, content)


def test_checksum_manifest_is_deterministic_and_excludes_itself(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    wheel, sdist = _write_dist_artifacts(dist_dir)

    manifest = write_checksums(dist_dir)
    first = manifest.read_text(encoding="ascii")
    write_checksums(dist_dir)

    assert manifest.read_text(encoding="ascii") == first
    assert first == "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in sorted((wheel, sdist), key=lambda item: item.name)
    )
    assert MANIFEST_FILENAME not in first
    verify_checksums(dist_dir)


def test_checksum_writer_allows_only_the_exact_uv_dist_marker(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    _write_dist_artifacts(dist_dir)
    marker = dist_dir / ".gitignore"
    marker.write_bytes(b"*")

    write_checksums(dist_dir)
    verify_checksums(dist_dir)

    marker.write_bytes(b"*\n")
    with pytest.raises(ReleaseArtifactError, match="내용이 예상값과 다릅니다"):
        verify_checksums(dist_dir)


def test_checksum_verification_rejects_changed_artifact(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    wheel, _ = _write_dist_artifacts(dist_dir)
    write_checksums(dist_dir)

    wheel.write_bytes(b"changed wheel\n")

    with pytest.raises(ReleaseArtifactError, match="SHA-256 불일치"):
        verify_checksums(dist_dir)


def test_checksum_verification_rejects_unrecorded_artifact(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    _write_dist_artifacts(dist_dir)
    write_checksums(dist_dir)
    (dist_dir / "kodfc-0.1.0-py2-none-any.whl").write_bytes(b"another wheel")

    with pytest.raises(ReleaseArtifactError, match="SHA256SUMS에 없는 아티팩트"):
        verify_checksums(dist_dir)


@pytest.mark.parametrize(
    "line",
    [
        f"{'0' * 64}  ../kodfc-0.1.0.tar.gz\n",
        f"{'0' * 64}  /kodfc-0.1.0.tar.gz\n",
        f"{'0' * 64}  kodfc-0.1.0.tar.gz\n{'1' * 64}  kodfc-0.1.0.tar.gz\n",
        f"{'0' * 64} *kodfc-0.1.0.tar.gz\n",
    ],
)
def test_checksum_verification_rejects_unsafe_or_duplicate_manifest_names(
    tmp_path: Path, line: str
) -> None:
    dist_dir = tmp_path / "dist"
    _write_dist_artifacts(dist_dir)
    (dist_dir / MANIFEST_FILENAME).write_text(line, encoding="ascii")

    with pytest.raises(ReleaseArtifactError):
        verify_checksums(dist_dir)


def test_checksum_writer_rejects_dist_pollution(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    _write_dist_artifacts(dist_dir)
    (dist_dir / "release-notes.txt").write_text("not an artifact", encoding="utf-8")

    with pytest.raises(ReleaseArtifactError, match=r"wheel, sdist, uv \.gitignore"):
        write_checksums(dist_dir)


def test_checksum_writer_rejects_artifact_symlink(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    _, sdist = _write_dist_artifacts(dist_dir)
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    wheel.unlink()
    wheel.symlink_to(sdist)

    with pytest.raises(ReleaseArtifactError, match="일반 파일"):
        write_checksums(dist_dir)


def test_checksum_writer_rejects_oversized_physical_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist_dir = tmp_path / "dist"
    wheel, sdist = _write_dist_artifacts(dist_dir)
    wheel.write_bytes(wheel.read_bytes() + b"trailing bytes")
    monkeypatch.setattr(
        release_artifacts,
        "MAX_ARCHIVE_PHYSICAL_BYTES",
        sdist.stat().st_size,
    )

    with pytest.raises(ReleaseArtifactError, match="실제 크기"):
        write_checksums(dist_dir)


def test_sdist_inspection_and_safe_extraction(tmp_path: Path) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    _write_sdist(sdist)

    extracted_root = inspect_sdist(sdist, extract_to=tmp_path / "unpacked")

    assert extracted_root == tmp_path / "unpacked" / "kodfc-0.1.0"
    assert extracted_root is not None
    assert (extracted_root / "reports" / "README.md").read_bytes() == b"fixture\n"
    assert (extracted_root / "acceptance" / "records.jsonl").is_file()


def test_sdist_inspection_rejects_missing_package_content(tmp_path: Path) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    _write_sdist(sdist, omit=frozenset({"reports/README.md"}))

    with pytest.raises(ReleaseArtifactError, match="sdist 필수 파일"):
        inspect_sdist(sdist)


@pytest.mark.parametrize(
    "metadata",
    [
        b"Metadata-Version: 2.4\nName: other\nVersion: 0.1.0\n\n",
        b"Metadata-Version: 2.4\nName: kodfc\nVersion: 9.9.9\n\n",
    ],
)
def test_sdist_inspection_binds_pkg_info_to_filename(
    tmp_path: Path,
    metadata: bytes,
) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    pkg_info, content = _tar_entry("kodfc-0.1.0/PKG-INFO", metadata)
    _write_sdist(
        sdist,
        omit=frozenset({"PKG-INFO"}),
        extra_entries=((pkg_info, content),),
    )

    with pytest.raises(ReleaseArtifactError, match="metadata"):
        inspect_sdist(sdist)


@pytest.mark.parametrize("required_path", sorted(INTEGRATED_SDIST_REQUIRED))
def test_sdist_inspection_requires_integrated_evidence_content(
    tmp_path: Path, required_path: str
) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    _write_sdist(sdist, omit=frozenset({required_path}))

    with pytest.raises(ReleaseArtifactError, match="sdist 필수 파일"):
        inspect_sdist(sdist)


def test_sdist_inspection_rejects_traversal_member(tmp_path: Path) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    traversal, content = _tar_entry("kodfc-0.1.0/../outside.txt")
    _write_sdist(sdist, extra_entries=((traversal, content),))

    with pytest.raises(ReleaseArtifactError, match="경로 이탈"):
        inspect_sdist(sdist, extract_to=tmp_path / "unpacked")
    assert not (tmp_path / "outside.txt").exists()


def test_sdist_inspection_rejects_link_and_duplicate_members(tmp_path: Path) -> None:
    symlink_sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    link = tarfile.TarInfo("kodfc-0.1.0/reports/link")
    link.type = tarfile.SYMTYPE
    link.linkname = "../../outside"
    _write_sdist(symlink_sdist, extra_entries=((link, None),))

    with pytest.raises(ReleaseArtifactError, match="일반 파일과 디렉터리"):
        inspect_sdist(symlink_sdist)

    duplicate_sdist = tmp_path / "other" / "kodfc-0.1.0.tar.gz"
    duplicate_sdist.parent.mkdir()
    duplicate, content = _tar_entry("kodfc-0.1.0/reports/README.md", b"duplicate")
    _write_sdist(duplicate_sdist, extra_entries=((duplicate, content),))

    with pytest.raises(ReleaseArtifactError, match="중복 경로"):
        inspect_sdist(duplicate_sdist)


def test_sdist_inspection_rejects_physical_trailing_data_over_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    _write_sdist(sdist)
    original_size = sdist.stat().st_size
    with sdist.open("ab") as stream:
        stream.write(b"trailing-data-that-is-not-a-member")
    monkeypatch.setattr(release_artifacts, "MAX_ARCHIVE_PHYSICAL_BYTES", original_size)

    with pytest.raises(ReleaseArtifactError, match="실제 크기"):
        inspect_sdist(sdist)


def test_sdist_inspection_rechecks_physical_size_after_safe_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    _write_sdist(sdist)
    monkeypatch.setattr(release_artifacts, "_precheck_archive_path", lambda _: None)
    monkeypatch.setattr(
        release_artifacts,
        "MAX_ARCHIVE_PHYSICAL_BYTES",
        sdist.stat().st_size - 1,
    )

    with pytest.raises(ReleaseArtifactError, match="실제 크기"):
        inspect_sdist(sdist)


def test_sdist_inspection_rejects_casefold_directory_collision(tmp_path: Path) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    first, first_content = _tar_entry("kodfc-0.1.0/CaseDir/first.txt")
    second, second_content = _tar_entry("kodfc-0.1.0/casedir/second.txt")
    _write_sdist(
        sdist,
        extra_entries=((first, first_content), (second, second_content)),
    )

    with pytest.raises(ReleaseArtifactError, match="대소문자 비구분"):
        inspect_sdist(sdist)


def test_sdist_extraction_ignores_member_modes_and_uses_fixed_safe_modes(
    tmp_path: Path,
) -> None:
    sdist = tmp_path / "kodfc-0.1.0.tar.gz"
    directory = tarfile.TarInfo("kodfc-0.1.0/mode-dir")
    directory.type = tarfile.DIRTYPE
    directory.mode = 0o777
    executable, content = _tar_entry("kodfc-0.1.0/mode-dir/executable.sh")
    executable.mode = 0o777
    extract_to = tmp_path / "unpacked"
    _write_sdist(
        sdist,
        extra_entries=((directory, None), (executable, content)),
    )

    extracted_root = inspect_sdist(sdist, extract_to=extract_to)

    assert extracted_root is not None
    assert stat.S_IMODE(extract_to.stat().st_mode) == 0o755
    assert stat.S_IMODE(extracted_root.stat().st_mode) == 0o755
    assert stat.S_IMODE((extracted_root / "mode-dir").stat().st_mode) == 0o755
    assert stat.S_IMODE((extracted_root / "mode-dir" / "executable.sh").stat().st_mode) == 0o644


def test_wheel_inspection_checks_package_schemas_and_metadata(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    sdist = dist_dir / "kodfc-0.1.0.tar.gz"
    _write_wheel(wheel)
    sdist.write_bytes(b"sdist placeholder")

    assert inspect_wheels(dist_dir) == (wheel,)


def test_wheel_inspection_rejects_missing_schema(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(wheel, omit=frozenset({"kodfc/schemas/profile-report.schema.json"}))
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")

    with pytest.raises(ReleaseArtifactError, match="wheel 필수 파일"):
        inspect_wheels(dist_dir)


@pytest.mark.parametrize(
    "metadata",
    [
        b"Metadata-Version: 2.4\nName: other\nVersion: 0.1.0\n\n",
        b"Metadata-Version: 2.4\nName: kodfc\nVersion: 9.9.9\n\n",
    ],
)
def test_wheel_inspection_binds_metadata_to_filename(
    tmp_path: Path,
    metadata: bytes,
) -> None:
    wheel = tmp_path / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(
        wheel,
        omit=frozenset({"kodfc-0.1.0.dist-info/METADATA"}),
        extra_entries=(("kodfc-0.1.0.dist-info/METADATA", metadata),),
    )

    with pytest.raises(ReleaseArtifactError, match="metadata"):
        release_artifacts.inspect_wheel(wheel)


@pytest.mark.parametrize("kind", ["wheel", "sdist"])
def test_archive_inspection_rejects_plaintext_files(tmp_path: Path, kind: str) -> None:
    if kind == "wheel":
        path = tmp_path / "kodfc-0.1.0-py3-none-any.whl"
    else:
        path = tmp_path / "kodfc-0.1.0.tar.gz"
    path.write_bytes(b"plain text with a plausible filename")

    with pytest.raises(ReleaseArtifactError):
        if kind == "wheel":
            release_artifacts.inspect_wheel(path)
        else:
            inspect_sdist(path)


def test_archive_hash_and_layout_share_one_descriptor_during_path_swap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wheel = tmp_path / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(wheel)
    expected_digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    replacement = tmp_path / "replacement.whl"
    replacement.write_bytes(b"plain text replacement")
    held = tmp_path / "held.whl"
    original_inspect = release_artifacts._inspect_wheel_stream

    def swap_around_inspection(
        stream: object,
        *,
        filename: str,
        version: str,
    ) -> None:
        wheel.rename(held)
        replacement.rename(wheel)
        try:
            original_inspect(stream, filename=filename, version=version)
        finally:
            wheel.rename(replacement)
            held.rename(wheel)

    monkeypatch.setattr(release_artifacts, "_inspect_wheel_stream", swap_around_inspection)

    with pytest.raises(ReleaseArtifactError, match="변경"):
        release_artifacts.inspect_and_hash_artifact(wheel)

    assert hashlib.sha256(wheel.read_bytes()).hexdigest() == expected_digest
    assert replacement.read_bytes() == b"plain text replacement"


@pytest.mark.parametrize("required_path", sorted(INTEGRATED_WHEEL_REQUIRED))
def test_wheel_inspection_requires_integrated_evidence_content(
    tmp_path: Path, required_path: str
) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(wheel, omit=frozenset({required_path}))
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")

    with pytest.raises(ReleaseArtifactError, match="wheel 필수 파일"):
        inspect_wheels(dist_dir)


@pytest.mark.parametrize("unsafe_name", ["../outside", "/absolute", "kodfc\\outside"])
def test_wheel_inspection_rejects_unsafe_paths(tmp_path: Path, unsafe_name: str) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(wheel, extra_entries=((unsafe_name, b"unsafe"),))
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")

    with pytest.raises(ReleaseArtifactError, match="아카이브 경로"):
        inspect_wheels(dist_dir)


def test_wheel_inspection_rejects_symlink_member(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    link = zipfile.ZipInfo("kodfc/link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    _write_wheel(wheel, extra_entries=((link, b"../outside"),))
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")

    with pytest.raises(ReleaseArtifactError, match="일반 파일과 디렉터리"):
        inspect_wheels(dist_dir)


def test_wheel_inspection_rejects_duplicate_member(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    with pytest.warns(UserWarning, match="Duplicate name"):
        _write_wheel(
            wheel,
            extra_entries=(("kodfc/schemas/profile-report.schema.json", b"duplicate"),),
        )
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")

    with pytest.raises(ReleaseArtifactError, match="중복 경로"):
        inspect_wheels(dist_dir)


def test_wheel_inspection_rejects_physical_trailing_data_over_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(wheel)
    original_size = wheel.stat().st_size
    with wheel.open("ab") as stream:
        stream.write(b"trailing-data-after-central-directory")
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")
    monkeypatch.setattr(release_artifacts, "MAX_ARCHIVE_PHYSICAL_BYTES", original_size)

    with pytest.raises(ReleaseArtifactError, match="실제 크기"):
        inspect_wheels(dist_dir)


def test_wheel_inspection_rechecks_physical_size_after_safe_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wheel = tmp_path / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(wheel)
    monkeypatch.setattr(release_artifacts, "_precheck_archive_path", lambda _: None)
    monkeypatch.setattr(
        release_artifacts,
        "MAX_ARCHIVE_PHYSICAL_BYTES",
        wheel.stat().st_size - 1,
    )

    with pytest.raises(ReleaseArtifactError, match="실제 크기"):
        release_artifacts.inspect_wheel(wheel)


def test_wheel_inspection_rejects_casefold_directory_collision(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    wheel = dist_dir / "kodfc-0.1.0-py3-none-any.whl"
    _write_wheel(
        wheel,
        extra_entries=(
            ("kodfc/CaseDir/first.py", b"first"),
            ("kodfc/casedir/second.py", b"second"),
        ),
    )
    (dist_dir / "kodfc-0.1.0.tar.gz").write_bytes(b"sdist placeholder")

    with pytest.raises(ReleaseArtifactError, match="대소문자 비구분"):
        inspect_wheels(dist_dir)


def test_release_artifact_cli_writes_and_verifies_checksums(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dist_dir = tmp_path / "dist"
    _write_dist_artifacts(dist_dir)

    assert main(["checksums", "write", "--dist-dir", str(dist_dir)]) == 0
    assert main(["checksums", "verify", "--dist-dir", str(dist_dir)]) == 0
    assert "검증 완료" in capsys.readouterr().out


def test_release_artifact_cli_returns_nonzero_for_invalid_dist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()

    assert main(["checksums", "write", "--dist-dir", str(dist_dir)]) == 2
    assert "오류:" in capsys.readouterr().err


def test_release_artifact_script_bootstraps_source_tree_from_unrelated_cwd(
    tmp_path: Path,
) -> None:
    completed = subprocess.run(
        (sys.executable, "-I", str(SCRIPT_PATH), "--help"),
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        env={"PATH": str(Path(sys.executable).parent)},
        timeout=10,
    )

    assert completed.returncode == 0, completed.stderr
    assert "checksum" in completed.stdout
