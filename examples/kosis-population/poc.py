"""KOSIS 고정 통계표의 MCP 출처 조회와 로컬 CPU 추세 모델 예제."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import re
import statistics
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client

from kodfc.cli_parser import KoreanArgumentParser
from kodfc.secure_io import read_repository_file

DATASET_ID = "kosis-101-dt_1b040a3-6ad2db19d9f3"
PERIODS = [f"{year}.{month:02}" for year in range(2023, 2026) for month in range(1, 13)]
ITEMS = [
    f"{code} {name} (14STD04553 명)"
    for code, name in [("T20", "총인구수"), ("T21", "남자인구수"), ("T22", "여자인구수")]
]


def load_population(allowed_root: Path, input_path: Path, sha256: str) -> tuple[list[int], int]:
    """고정 기간·단위·전국 행을 확인하고 전체 입력 지문을 대조한다."""
    if input_path.is_absolute() or not input_path.parts or ".." in input_path.parts:
        raise ValueError("입력은 allowed_root 안의 상대경로여야 합니다.")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("입력 SHA-256 형식이 올바르지 않습니다.")
    _, content, error = read_repository_file(allowed_root, input_path.parts, max_bytes=1024 * 1024)
    if error or content is None:
        raise ValueError(error or "입력 파일이 없습니다.")
    if hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError("입력 SHA-256이 수집 기록과 일치하지 않습니다.")
    try:
        rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True))
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("UTF-8 CSV를 읽을 수 없습니다.") from exc
    # shortcut: 이 표의 36개월 공식 CSV만 지원한다. 다른 표는 별도 계약을 확인한 뒤 추가한다.
    headers = ["A 행정구역(시군구)별"]
    time_header = headers + [
        f"M{period.replace('.', '')} {period}" for period in PERIODS for _ in ITEMS
    ]
    item_header = headers + ITEMS * len(PERIODS)
    if len(rows) < 3 or rows[:2] != [time_header, item_header]:
        raise ValueError("2023~2025 월별 통계표의 기간·항목·단위와 일치하지 않습니다.")
    if any(len(row) != len(time_header) for row in rows):
        raise ValueError("CSV 행의 열 수가 일치하지 않습니다.")
    labels = [row[0] for row in rows[2:]]
    if len(labels) != len(set(labels)) or labels.count("00 전국") != 1:
        raise ValueError("전국 행이 없거나 지역 행이 중복됐습니다.")
    values = rows[2 + labels.index("00 전국")][1:]
    if any(not re.fullmatch(r"[0-9]{1,10}", value) for value in values):
        raise ValueError("전국 행에 결측·통계부호 또는 정수가 아닌 값이 있습니다.")
    numbers = [int(value) for value in values]
    for total, male, female in zip(numbers[::3], numbers[1::3], numbers[2::3], strict=True):
        if total <= 0 or total != male + female:
            raise ValueError("전국 총인구와 성별 합계가 일치하지 않습니다.")
    return numbers[::3], len(content)


def evaluate_trend(values: list[int]) -> dict[str, object]:
    """처음 24개월만 학습하고 이후 12개월의 MAE를 계산한다."""
    if len(values) != 36 or any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("36개월의 양의 정수 입력이 필요합니다.")
    slope, intercept = statistics.linear_regression(range(24), values[:24])
    errors = [abs(intercept + slope * index - values[index]) for index in range(24, 36)]
    return {
        "model": "ordinary_least_squares_time_trend",
        "device": "cpu",
        "training_period": [PERIODS[0], PERIODS[23]],
        "evaluation_period": [PERIODS[24], PERIODS[35]],
        "training_rows": 24,
        "evaluation_rows": 12,
        "fit_uses_evaluation_rows": False,
        "randomness": "none",
        "slope_persons_per_month": slope,
        "intercept_persons": intercept,
        "mae_persons": statistics.mean(errors),
        "fitness": "not_assessed",
        "limitations": (
            "하나의 시계열·고정 분할 실행 예제입니다. "
            "운영 예측 적합성이나 전체 품질 점수가 아닙니다."
        ),
    }


async def catalog_source(repository_root: Path) -> dict[str, object]:
    """기존 읽기 전용 MCP에서 출처를 확인한다. 원천 행은 전달하지 않는다."""
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "kodfc.mcp_server", "--repository-root", str(repository_root)],
    )
    async with Client(stdio_client(parameters)) as client:
        tools = (await client.list_tools()).tools
        if len(tools) != 6 or any(
            not tool.annotations or not tool.annotations.read_only_hint for tool in tools
        ):
            raise ValueError("읽기 전용 MCP 도구 집합과 일치하지 않습니다.")
        result = await client.call_tool("get_dataset", {"dataset_id": DATASET_ID})
        entry = result.structured_content
        if result.is_error or not entry or entry.get("dataset_id") != DATASET_ID:
            raise ValueError("MCP에서 대상 통계표를 확인하지 못했습니다.")
        source = entry.get("source")
        if (
            not isinstance(source, dict)
            or source.get("id") != "kosis"
            or source.get("source_dataset_id") != "101:DT_1B040A3"
        ):
            raise ValueError("MCP의 원 출처 식별자가 일치하지 않습니다.")
        url = source.get("dataset_url")
        if not isinstance(url, str):
            raise ValueError("공식 통계표 주소가 없습니다.")
        parsed = urlsplit(url)
        query = parse_qs(parsed.query)
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.hostname != "kosis.kr"
            or parsed.path != "/statHtml/statHtml.do"
            or query.get("orgId") != ["101"]
            or query.get("tblId") != ["DT_1B040A3"]
        ):
            raise ValueError("MCP의 공식 통계표 주소가 일치하지 않습니다.")
        return {"dataset_id": DATASET_ID, "source_url": url, "tool_count": 6, "read_only": True}


def main() -> None:
    parser = KoreanArgumentParser(description="KOSIS CSV와 로컬 CPU 모델 연결을 검증합니다.")
    parser.add_argument("--repository-root", type=Path, required=True, help="KOSIS 목록 저장소")
    parser.add_argument("--allowed-root", type=Path, required=True, help="입력 허용 디렉터리")
    parser.add_argument("--input", type=Path, required=True, help="허용 디렉터리 안의 CSV 상대경로")
    parser.add_argument("--sha256", required=True, help="공식 다운로드에서 확인한 파일 지문")
    args = parser.parse_args()
    try:
        values, size = load_population(args.allowed_root, args.input, args.sha256)
        source = asyncio.run(
            asyncio.wait_for(catalog_source(args.repository_root.resolve()), timeout=60)
        )
        result = {
            "format_version": "0.1.0",
            "status": "executed",
            "source": source,
            "input_sha256": args.sha256,
            "input_bytes": size,
            "input_origin": "caller_supplied_csv_and_sha256",
            "source_authenticity_proven_by_csv": False,
            "model_execution": evaluate_trend(values),
            "LLM_calls": 0,
            "network_data_requests": 0,
            "raw_rows_sent_to_MCP": 0,
        }
    except (ValueError, OSError, TimeoutError) as exc:
        parser.exit(1, f"오류: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
