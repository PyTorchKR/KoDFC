"""카탈로그와 Fitness Card 일괄 검증 성능을 재현한다."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import timeit
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import (
    parse_and_validate_card_content,
    parse_and_validate_catalog_content,
)

ROOT = Path(__file__).resolve().parents[1]


def _catalog_workload(size: int) -> Callable[[], None]:
    template = json.loads(
        (ROOT / "catalog/datasets.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    content = "\n".join(
        json.dumps(
            {**template, "dataset_id": f"benchmark-{index:06d}"},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        for index in range(size)
    )

    def run() -> None:
        entries, report = parse_and_validate_catalog_content(content)
        if len(entries) != size or not report.is_valid:
            raise RuntimeError("합성 카탈로그 검증 결과가 올바르지 않습니다.")

    return run


def _card_workload(count: int) -> Callable[[], None]:
    path = ROOT / "cards/aihub/aihub-569.yaml"
    content = path.read_text(encoding="utf-8")

    def run() -> None:
        for _ in range(count):
            document, report = parse_and_validate_card_content(content, suffix=path.suffix)
            if not isinstance(document, dict) or not report.is_valid:
                raise RuntimeError("Fitness Card 검증 결과가 올바르지 않습니다.")

    return run


def _repository_audit_workload() -> tuple[Callable[[], None], int]:
    service = DatasetCatalogService(RepositoryConfig(repository_root=ROOT))
    expected_count = sum(
        1
        for line in (ROOT / "catalog/datasets.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    )

    def run() -> None:
        report = service.audit_repository()
        if report.structural_status.dataset_count != expected_count:
            raise RuntimeError("저장소 audit 결과가 올바르지 않습니다.")

    return run, expected_count


def _subprocess_workload(*arguments: str) -> Callable[[], None]:
    command = (sys.executable, *arguments)

    def run() -> None:
        subprocess.run(
            command,
            cwd=ROOT,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    return run


def _measure(workload: Callable[[], None], *, items: int, rounds: int) -> dict[str, Any]:
    workload()
    samples = timeit.repeat(workload, number=1, repeat=rounds)
    median = statistics.median(samples)
    return {
        "items": items,
        "rounds": rounds,
        "median_seconds": median,
        "min_seconds": min(samples),
        "median_items_per_second": items / median,
        "samples_seconds": samples,
    }


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("1 이상의 정수여야 합니다.")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-size", type=_positive_int, default=250)
    parser.add_argument("--card-count", type=_positive_int, default=50)
    parser.add_argument("--rounds", type=_positive_int, default=7)
    args = parser.parse_args(argv)
    repository_audit, repository_items = _repository_audit_workload()

    result = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "benchmarks": {
            "python_startup": _measure(
                _subprocess_workload("-c", "pass"),
                items=1,
                rounds=args.rounds,
            ),
            "package_import": _measure(
                _subprocess_workload("-c", "import kodfc"),
                items=1,
                rounds=args.rounds,
            ),
            "schema_list_cli": _measure(
                _subprocess_workload("-m", "kodfc", "schema", "list"),
                items=1,
                rounds=args.rounds,
            ),
            "catalog_validation_cli": _measure(
                _subprocess_workload(
                    "-m",
                    "kodfc",
                    "catalog",
                    "validate",
                    "catalog/datasets.jsonl",
                ),
                items=1,
                rounds=args.rounds,
            ),
            "fitness_card_validation_cli": _measure(
                _subprocess_workload(
                    "-m",
                    "kodfc",
                    "card",
                    "validate",
                    "cards/aihub/aihub-569.yaml",
                ),
                items=1,
                rounds=args.rounds,
            ),
            "catalog_validation": _measure(
                _catalog_workload(args.catalog_size),
                items=args.catalog_size,
                rounds=args.rounds,
            ),
            "fitness_card_validation": _measure(
                _card_workload(args.card_count),
                items=args.card_count,
                rounds=args.rounds,
            ),
            "repository_audit": _measure(
                repository_audit,
                items=repository_items,
                rounds=args.rounds,
            ),
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
