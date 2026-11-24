from __future__ import annotations

import shutil
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _no_live_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """테스트가 실제 제공처 주소를 부르면 바로 실패시킨다.

    ``HttpClient``는 연결 실패(``OSError``)를 ``PROVIDER_UNAVAILABLE``로 바꾸므로, 네트워크가
    막힌 환경에서는 실제 호출이 조용히 지나가고 열린 환경에서만 결과가 달라진다. 그래서
    ``HttpClient``가 잡지 않는 예외로 막는다. 제공처 테스트는 ``opener``에 가짜를 넣는다.
    """

    def blocked(request: object) -> None:
        raise AssertionError("테스트에서 실제 HTTP 호출이 일어났습니다. 가짜 opener를 쓰세요.")

    monkeypatch.setattr("kodfc.http.urllib_opener", blocked)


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
