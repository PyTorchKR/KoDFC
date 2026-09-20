# KODFC MCP 읽기 전용 실험판

KODFC MCP는 카탈로그와 Fitness Card를 AI 개발 도구에서 안전하게 조회할 수 있는지
검증하기 위한 로컬 실험판입니다. 운영형 데이터 서비스나 자동 품질 판정기는 아닙니다.

주기적 변경 확인·허용된 다운로드·분석 작업과 에이전트용 스킬을 추가하는 방향은
[MCP 제품 로드맵 조정안](mcp-workflow-roadmap.md)에 정리했습니다. 해당 실행 기능은
아직 구현되지 않았으며, 이 문서는 현재의 읽기 전용 실험판 계약을 설명합니다.

## 실행 조건

- 최소 Python 3.12 (`v0.1` 목표 tested matrix: CPython 3.12·3.13, Linux·macOS)
- `uv sync --all-groups`로 동기화한 환경
- `catalog/datasets.jsonl`, `catalog/sources.yaml`, `catalog/taxonomy.yaml`,
  `cards/`가 있는 KODFC 저장소
- 명시적인 저장소 경로(호스트 설정에서는 절대경로 권장)

```bash
uv run kodfc mcp serve --repository-root /absolute/path/to/KoDFC
```

`kodfc-mcp` 전용 진입점이나 환경 변수도 사용할 수 있습니다.

```bash
KODFC_REPOSITORY_ROOT=/absolute/path/to/KoDFC uv run kodfc-mcp
```

기본 전송 방식은 stdio입니다. 서버 표준 출력은 MCP JSON-RPC 통신에만 사용합니다.

## Tools

| 이름 | 역할 |
|---|---|
| `search_datasets` | 검색어, 출처, 모달리티, 태스크, 언어, 접근 조건으로 검색 |
| `get_dataset` | `dataset_id`로 카탈로그 항목 조회 |
| `get_fitness_card` | 안전하게 연결되고 구조·무결성 검사를 통과한 카드 조회 |
| `get_catalog_status` | 항목 수, 카드 연결·검증 수와 무결성 문제 조회 |
| `get_schema` | 이름으로 KODFC v0.1 JSON Schema 조회 |
| `get_taxonomy` | 제공처와 도메인·모달리티·태스크 분류체계 조회 |

검색은 기본 20개를 반환하며 서버 설정의 최대 결과 수를 넘을 수 없습니다. 최대 결과 수는
`kodfc mcp serve`(또는 `kodfc-mcp`)의 `--max-results` 옵션으로 지정하며, 기본값은 50개이고
1 이상 100 이하에서만 설정할 수 있습니다.

## Resources와 Prompt

- `kodfc://status`
- `kodfc://schemas/catalog`
- `kodfc://schemas/fitness-card`
- `kodfc://schemas/profile-report`
- `kodfc://taxonomy`
- `kodfc://datasets/{dataset_id}`
- `kodfc://cards/{dataset_id}`
- `plan_dataset_selection` prompt

`get_schema`는 `catalog`, `fitness-card`, `profile-report`, `pytorch-run-report`,
`acceptance-record`, `adapter-approval-record`, `external-user-session`,
`monthly-gate-manifest`, `release-publication-record`, `remote-ci-matrix-record`를 지원합니다.
acceptance record는 tool로 조회할 수 있지만 별도 MCP resource URI는 제공하지 않습니다.
program evidence 스키마도 tool로만 조회할 수 있고 증거 ledger나 status는 MCP에 노출하지
않습니다.
`plan_dataset_selection`은 내부 LLM 추천 기능이 아니라, AI 클라이언트가 검색 결과의
출처·검토 수준·미확인 항목을 순서대로 확인하도록 안내하는 정적 절차입니다.

구조·무결성 검사를 통과했다는 것은 편집 검토나 출판이 완료됐다는 뜻이 아닙니다.
`review.status`, `review.level`, 근거와 한계를 별도로 확인해야 합니다.

## 보안 경계

- 모든 기능은 읽기 전용입니다.
- MCP 인자로 파일 경로나 URL을 받지 않습니다.
- 로컬 프로파일러와 프로파일 보고서 파일 쓰기를 MCP에서 호출하지 않습니다.
- 카드는 카탈로그의 `card_path`와 `dataset_id`가 일치할 때만 반환합니다.
- 절대경로, `..`, 역슬래시, 지원하지 않는 확장자와 `cards/` 밖으로 향하는 심볼릭
  링크를 거부합니다.
- 카드 반환 전에 `local_profile` URI와 PyTorch artifact가 해당 dataset의 고정 저장소
  상대경로인지 파일을 열지 않고 검증합니다.
- 카드에 기록된 artifact 파일이나 외부 URL은 MCP가 자동으로 열거나 요청하지 않습니다.
- API 키, 승인 데이터, 원본 데이터, LLM API 또는 원격 네트워크가 필요하지 않습니다.
- 찾을 수 없는 ID나 잘못된 입력의 오류에는 서버의 절대경로와 파일 내용을 포함하지
  않습니다.

## 이번 실험판에서 제외하는 기능

- 데이터셋 비교와 자동 추천
- 임의 로컬 경로의 데이터 프로파일링
- 원본 또는 공개 샘플 자동 다운로드
- API 키와 승인 데이터 접근
- LLM 기반 판단·요약·프로젝트 생성
- GPU 프로파일링과 장시간 작업
- Streamable HTTP 운영과 원격 공개

이 기능들은 실제 카탈로그와 카드, 로컬 프로파일링 인터페이스가 안정화된 이후 별도
보안·운영 설계와 함께 검토합니다.

## 테스트

고수준 MCP Client를 사용한 인메모리 프로토콜 테스트와 별도 stdio 프로세스 테스트를
모두 제공합니다.

```bash
uv run pytest tests/test_mcp_server.py
```

인메모리 테스트는 도구·리소스·프롬프트 목록, 구조화된 결과와 오류를 확인합니다.
stdio 테스트는 실제 `python -m kodfc.mcp_server` 프로세스를 시작하여 초기화와 도구
호출이 가능한지 확인합니다.
