from __future__ import annotations

import shutil
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def repository_root(tmp_path: Path) -> Path:
    """검증된 가상 데이터 한 건을 가진 임시 KODFC 저장소."""

    catalog_dir = tmp_path / "catalog"
    cards_dir = tmp_path / "cards" / "community"
    catalog_dir.mkdir()
    cards_dir.mkdir(parents=True)

    shutil.copyfile(FIXTURES / "catalog-valid.jsonl", catalog_dir / "datasets.jsonl")
    shutil.copyfile(PROJECT_ROOT / "catalog" / "sources.yaml", catalog_dir / "sources.yaml")
    shutil.copyfile(PROJECT_ROOT / "catalog" / "taxonomy.yaml", catalog_dir / "taxonomy.yaml")
    shutil.copyfile(
        FIXTURES / "card-valid.yaml",
        cards_dir / "example-korean-text.yaml",
    )
    return tmp_path
