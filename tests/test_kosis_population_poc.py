"""실제 원천을 포함하지 않고 고정 CSV 계약과 시간 분할을 검사한다."""

import asyncio
import csv
import hashlib
import io
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

poc = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples/kosis-population/poc.py"))


def synthetic_csv() -> list[list[str]]:
    return [
        ["A 행정구역(시군구)별"]
        + [f"M{p.replace('.', '')} {p}" for p in poc["PERIODS"] for _ in range(3)],
        ["A 행정구역(시군구)별"] + poc["ITEMS"] * 36,
        ["00 전국"] + [str(v) for i in range(36) for v in [200 + i * 2, 100 + i, 100 + i]],
    ]


def save(tmp_path: Path, rows: list[list[str]]) -> tuple[Path, str]:
    stream = io.StringIO()
    csv.writer(stream).writerows(rows)
    data = stream.getvalue().encode()
    path = tmp_path / "input.csv"
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest()


def test_synthetic_csv_and_leak_free_model(tmp_path: Path) -> None:
    path, digest = save(tmp_path, synthetic_csv())
    values, size = poc["load_population"](tmp_path, Path(path.name), digest)
    assert size == path.stat().st_size
    result = poc["evaluate_trend"](values)
    assert result["slope_persons_per_month"] == 2
    assert result["intercept_persons"] == 200
    assert result["mae_persons"] == 0
    altered = poc["evaluate_trend"](values[:24] + [v + 100 for v in values[24:]])
    assert altered["slope_persons_per_month"] == 2
    assert altered["intercept_persons"] == 200
    assert altered["mae_persons"] == 100


@pytest.mark.parametrize("problem", ["period", "unit", "missing", "duplicate", "sum", "width"])
def test_changed_or_invalid_input_fails(tmp_path: Path, problem: str) -> None:
    rows = synthetic_csv()
    if problem == "period":
        rows[0][1] = "M202201 2022.01"
    elif problem == "unit":
        rows[1][1] = "T20 총인구수 (천 명)"
    elif problem == "missing":
        rows[2][1] = "-"
    elif problem == "duplicate":
        rows.append(rows[2].copy())
    elif problem == "sum":
        rows[2][1] = "201"
    else:
        rows[2].pop()
    path, digest = save(tmp_path, rows)
    with pytest.raises(ValueError):
        poc["load_population"](tmp_path, Path(path.name), digest)


def test_input_boundary_and_fingerprint(tmp_path: Path) -> None:
    path, digest = save(tmp_path, synthetic_csv())
    for invalid in [path, Path("../input.csv")]:
        with pytest.raises(ValueError, match="상대경로"):
            poc["load_population"](tmp_path, invalid, digest)
    with pytest.raises(ValueError, match="SHA-256"):
        poc["load_population"](tmp_path, Path(path.name), "0" * 64)
    (tmp_path / "link.csv").symlink_to(path)
    with pytest.raises(ValueError, match="안전하게"):
        poc["load_population"](tmp_path, Path("link.csv"), digest)


@pytest.mark.parametrize("wrong_source", [False, True])
def test_mcp_only_requests_fixed_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, wrong_source: bool
) -> None:
    calls = []
    source = {
        "id": "kosis",
        "source_dataset_id": "101:DT_1B040A3",
        "dataset_url": "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1B040A3",
    }
    if wrong_source:
        source["source_dataset_id"] = "101:another"

    class MetadataClient:
        def __init__(self, transport: object) -> None:
            pass

        async def __aenter__(self) -> "MetadataClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def list_tools(self) -> SimpleNamespace:
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(annotations=SimpleNamespace(read_only_hint=True))
                    for _ in range(6)
                ]
            )

        async def call_tool(self, name: str, args: dict[str, str]) -> SimpleNamespace:
            calls.append((name, args))
            return SimpleNamespace(
                is_error=False,
                structured_content={"dataset_id": poc["DATASET_ID"], "source": source},
            )

    monkeypatch.setitem(poc["catalog_source"].__globals__, "Client", MetadataClient)
    if wrong_source:
        with pytest.raises(ValueError, match="식별자"):
            asyncio.run(poc["catalog_source"](tmp_path))
    else:
        assert asyncio.run(poc["catalog_source"](tmp_path))["read_only"] is True
    assert calls == [("get_dataset", {"dataset_id": poc["DATASET_ID"]})]
