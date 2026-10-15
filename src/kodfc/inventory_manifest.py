"""수집 보고서와 완료 snapshot의 경로·건수·지문 검증."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path
from typing import Any

from kodfc.json_safety import ensure_document_depth, loads_finite_json, unique_json_object
from kodfc.secure_io import read_repository_file

# 수집 shard 한 개의 최대 크기. 색인·MCP 경로가 수집기 모듈을 불러오지 않도록 여기에 둔다.
MAX_SHARD_BYTES = 32 * 1024 * 1024


def snapshot_scope(repository_root: Path) -> dict[str, Any]:
    """완료 manifest에 포함된 part만 읽고 입력 범위와 실제 카탈로그 지문을 반환한다."""
    _, raw, error = read_repository_file(
        repository_root.parent, ("manifest.json",), max_bytes=1024 * 1024
    )
    if error or raw is None:
        raise RuntimeError("완료 manifest를 읽을 수 없는 snapshot입니다.")
    try:
        manifest = loads_finite_json(raw, object_pairs_hook=unique_json_object)
        ensure_document_depth(manifest, max_depth=20)
        if not isinstance(manifest, dict) or manifest["format_version"] != "0.1.0":
            raise ValueError
        fields = ("expected_rows", "processed_count", "accepted_count", "rejected_count")
        if any(type(manifest[key]) is not int or manifest[key] < 0 for key in fields):
            raise ValueError
        if (
            manifest["expected_rows"] != manifest["processed_count"]
            or manifest["accepted_count"] + manifest["rejected_count"]
            != manifest["processed_count"]
            or manifest["status"]
            != ("partial" if manifest["rejected_count"] else "complete_for_input_snapshot")
            or not isinstance(manifest["source"], str)
            or not manifest["source"]
        ):
            raise ValueError
        date.fromisoformat(manifest["collected_at"])
        fingerprint = manifest["input_sha256"]
        if (
            not isinstance(fingerprint, str)
            or len(fingerprint) != 64
            or any(char not in "0123456789abcdef" for char in fingerprint)
        ):
            raise ValueError
        shards = manifest["shards"]
        if not isinstance(shards, list) or not shards:
            raise ValueError
        if (
            any(type(shard["count"]) is not int or shard["count"] < 1 for shard in shards)
            or sum(shard["count"] for shard in shards) != manifest["accepted_count"]
            or len({shard["repository_root"] for shard in shards}) != len(shards)
        ):
            raise ValueError
        matches = [shard for shard in shards if shard["repository_root"] == repository_root.name]
        if len(matches) != 1:
            raise ValueError
        shard = matches[0]
        _, content, error = read_repository_file(
            repository_root, ("catalog", "datasets.jsonl"), max_bytes=MAX_SHARD_BYTES
        )
        if (
            error
            or content is None
            or len(content) != shard["bytes"]
            or content.count(b"\n") != shard["count"]
            or hashlib.sha256(content).hexdigest() != shard["sha256"]
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise RuntimeError(
            "manifest 형식·건수·part 참조·카탈로그 지문이 일치하지 않습니다."
        ) from exc
    return {
        **{
            key: manifest[key]
            for key in (*fields, "source", "status", "collected_at", "input_sha256")
        },
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "catalog_sha256": shard["sha256"],
        "shard_count": shard["count"],
        "provider_catalog_coverage": "not_assessed",
    }


def report_snapshots(
    project_root: Path, report_path: Path | list[Path], sources: list[str] | None = None
) -> list[tuple[Path, dict[str, Any]]]:
    """보고서들의 선택 출처를 대조한다. 같은 snapshot을 중복 선택하면 거부한다."""

    def parts(value: Any) -> tuple[str, ...]:
        if not isinstance(value, str) or not value or "\\" in value:
            raise ValueError
        path = Path(value)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != value:
            raise ValueError
        return path.parts

    try:
        batches = []
        for path in [report_path] if isinstance(report_path, Path) else report_path:
            relative_report = path.absolute().relative_to(project_root)
            _, raw, error = read_repository_file(
                project_root, parts(relative_report.as_posix()), max_bytes=16 * 1024 * 1024
            )
            if error or raw is None:
                raise ValueError
            report = loads_finite_json(raw, object_pairs_hook=unique_json_object)
            ensure_document_depth(report, max_depth=40)
            if (
                not isinstance(report, dict)
                or report["format_version"] != "0.1.0"
                or not isinstance(report["sources"], list)
            ):
                raise ValueError
            batches.extend(report["sources"])
        known = {batch["source"] for batch in batches}
        if sources and not set(sources) <= known:
            raise ValueError
        selected = []
        seen = set()
        for batch in batches:
            if sources and batch["source"] not in sources:
                continue
            manifest_parts = parts(batch["manifest_path"])
            _, manifest_raw, error = read_repository_file(
                project_root, manifest_parts, max_bytes=1024 * 1024
            )
            if error or manifest_raw is None or manifest_parts[-1] != "manifest.json":
                raise ValueError
            manifest = loads_finite_json(manifest_raw, object_pairs_hook=unique_json_object)
            if not isinstance(manifest, dict):
                raise ValueError
            if not isinstance(batch["shards"], list) or not batch["shards"]:
                raise ValueError
            expected_shards = []
            for shard in batch["shards"]:
                if any(type(shard[key]) is not int for key in ("count", "bytes")):
                    raise ValueError
                root_parts = parts(shard["repository_root"])
                if root_parts in seen or root_parts[:-1] != manifest_parts[:-1]:
                    raise ValueError
                seen.add(root_parts)
                _, content, error = read_repository_file(
                    project_root,
                    (*root_parts, "catalog", "datasets.jsonl"),
                    max_bytes=MAX_SHARD_BYTES,
                )
                if error or content is None or len(content) != shard["bytes"]:
                    raise ValueError
                root = project_root.joinpath(*root_parts)
                scope = snapshot_scope(root)
                if (
                    scope["manifest_sha256"] != hashlib.sha256(manifest_raw).hexdigest()
                    or scope["catalog_sha256"] != shard["sha256"]
                    or scope["catalog_sha256"] != hashlib.sha256(content).hexdigest()
                    or scope["shard_count"] != shard["count"]
                    or any(
                        type(scope[key]) is not type(batch[key]) or scope[key] != batch[key]
                        for key in (
                            "source",
                            "collected_at",
                            "input_sha256",
                            "expected_rows",
                            "processed_count",
                            "accepted_count",
                            "rejected_count",
                            "status",
                        )
                    )
                ):
                    raise ValueError
                expected_shards.append({**shard, "repository_root": root_parts[-1]})
                selected.append((root, scope))
            if manifest["shards"] != expected_shards:
                raise ValueError
        if not selected:
            raise ValueError
        return selected
    except (KeyError, IndexError, TypeError, ValueError, RecursionError) as exc:
        raise RuntimeError("수집 보고서의 출처·경로·snapshot 지문이 일치하지 않습니다.") from exc
