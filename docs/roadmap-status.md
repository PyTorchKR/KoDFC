# KODFC 로드맵 구현 상태

기준일: **2026-07-30**

이 문서는 `docs/roadmap.md`의 목표와 현재 저장소 코드를 대조한 상태 기록이다. 완료 표시는
코드와 로컬 자동화 테스트 기준이며, 공개 릴리스나 운영 준비 완료를 뜻하지 않는다.

## 요약

| 구간 | 상태 | 현재 구현 및 근거 | 남은 범위 |
|---|---|---|---|
| 7월 기반·평가 기준 | 완료(코드 기준) | Python 3.12·uv 패키지, 카탈로그/Fitness Card 스키마 v0.1, 검증·검색 CLI, Repository API, 테스트, 기여 문서와 GitHub 템플릿이 있다. | 로컬 초기 커밋으로 추적 가능한 `HEAD`를 만들었으나 remote가 없고, GitHub Actions 파일은 있으나 실제 CI 실행 결과는 확인되지 않았다. |
| MCP 초기 범위 | 완료 | 로컬 stdio 읽기 전용 서버와 검색·데이터셋·카드·상태·스키마·분류체계 조회, 리소스·프롬프트 및 프로토콜 테스트가 구현되어 있다. | 원격 운영, 비교·추천, 로컬 프로파일링 호출과 LLM/GPU 연동은 현재 범위가 아니다. |
| 8월 수집 기반 | 부분 완료(선행 구현) | 일반 JSON/CSV 입력용 mapping adapter와 `catalog collect` CLI가 구현되어 있다. AIHub 공식 데이터 3건과 문서 수준 자동화 보조 카드 초안 2건이 golden slice로 검증된다. | 공식 제공처 전용 수집 adapter와 사람 검토가 필요하며, 목표인 카탈로그 30~50건·카드 5~8건에는 미달한다. |
| 9월 프로파일링 기반 | 부분 완료(선행 구현) | JSONL·CSV·TSV·TXT 로컬 프로파일러, 재현 가능한 샘플링, profile report 스키마, JSON/YAML/Markdown 출력과 CLI가 구현되어 있다. | 실제 공개 데이터셋 2건 이상을 대상으로 한 합법적 로컬 분석과 카드 반영은 없으며, PyTorch `Dataset`·`DataLoader` 예제도 미완료다. |
| GPU·PyTorch 검증 | 미완료 | 설계와 카드 필드는 있으나 실제 loader, baseline, GPU 임베딩·중복·이상치 검증 산출물은 없다. | 9월 이후 별도 acceptance gate를 통과해야 한다. |
| 10~11월 공개·커뮤니티 목표 | 미완료 | 기여 템플릿과 기본 문서는 준비되어 있다. | 실제 외부 기여 검증, 사용자 테스트, 리뷰 세션, 공개 릴리스와 최종 보고서는 아직 수행되지 않았다. |

현재 golden slice의 저장소 상태는 데이터셋 **3건**, 연결된 카드 **2건**, 유효한 카드
**2건**, 무결성 문제 **0건**이다. 두 카드는 원본이나 공개 샘플을 분석한 결과가 아니라
AIHub 공식 상세 페이지를 정리한 `codex-assisted-draft`이며, 사람과 maintainer의 검토가
필요하다.

## 다음 acceptance gate

1. **저장소·CI 증거:** 초기 커밋으로 추적 가능한 `HEAD`를 만들고 remote를 연결한 뒤,
   동일 커밋에서 Ruff, mypy, pytest가 통과한 GitHub Actions 실행 URL을 남긴다.
2. **공식 수집 경로:** AIHub 등 공식 제공처 한 곳의 메타데이터 형식에 맞춘 adapter와
   고정 fixture를 추가하고, 중복·부분 실패·출처 추적을 자동화 테스트로 검증한다.
3. **카탈로그·카드 수량:** 공식 출처 카탈로그 30~50건과 카드 5~8건을 확보하고, 모든
   카드에 자동화 초안과 구분되는 사람 reviewer, 근거, 한계와 확인일을 기록한다.
4. **실제 데이터 프로파일링:** 이용 조건을 확인하고 적법하게 받은 공개 데이터셋 2건
   이상에 동일 명령을 실행해 profile report, 샘플링 조건과 재현 명령을 보존하고 카드에
   분석 범위를 정확히 반영한다.
5. **PyTorch 검증:** 위 데이터 중 1~2건에 Python 3.12 기반 `Dataset`·`DataLoader`
   예제와 CPU 실행 테스트를 추가하고, PyTorch 버전·전처리·실행 조건을 카드에 기록한다.

MCP는 위 gate를 위해 기능 범위를 넓히지 않는다. 현재 읽기 전용 초기 범위를 유지하면서
카탈로그와 카드가 늘어날 때 검색·조회·오류 처리 회귀 테스트만 계속 수행한다.

## 재현 명령

저장소 루트(`pyproject.toml`이 있는 디렉터리)를 현재 디렉터리로 두고 다음 순서로
확인한다.

```bash
uv sync --all-groups

uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc card validate cards/aihub/aihub-71565.yaml
uv run kodfc card validate cards/aihub/aihub-569.yaml
uv run kodfc repository status --repository-root .

uv run kodfc catalog collect --help
uv run kodfc profile catalog/datasets.jsonl \
  --allowed-root . \
  --output-format json

uv run pytest tests/test_golden_repository.py tests/test_mcp_server.py
uv run pytest tests/test_collectors.py tests/test_collector_workflow.py tests/test_profilers.py
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

이 문서 작성 시 Python 3.12.13 환경에서 로컬 전체 테스트는 **193개 통과**했고,
branch coverage를 포함한 전체 coverage는 **82.88%**였으며 Ruff와 mypy도 통과했다.
wheel·sdist 빌드, 새 가상환경 wheel 설치, 설치본 CLI와 stdio MCP 호출도 확인했다.
이는 로컬 결과이며 원격 GitHub Actions 성공 증거는 아직 아니다.
