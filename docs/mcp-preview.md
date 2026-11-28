# KODFC MCP 읽기 전용 실험판

KODFC MCP는 카탈로그와 Fitness Card를 AI 개발 도구에서 안전하게 조회할 수 있는지
검증하기 위한 로컬 실험판입니다. 운영형 데이터 서비스나 자동 품질 판정기는 아닙니다.

공식 공개 목록의 로컬 snapshot과 기존 서버를 연결한 실행 예제는
[공개 목록 수집·에이전트 PoC](public-inventory-poc.md)를 참고하세요.

> **2026-11-24 이후.** 실시간 검색·내려받기·분석·공개와 에이전트 스킬은
> [에이전트 워크벤치](redesign-2026-11.md)의 별도 도구 묶음으로 들어왔습니다(`--workspace`로 켬).
> 이 문서는 그와 별개로 유지되는 **읽기 전용 카탈로그 도구 6개**의 계약을 설명하며, 아래 도구들은
> 지금도 쓰기·네트워크 기능을 갖지 않습니다.

주기적 변경 확인을 포함한 원래 방향은 [MCP 제품 로드맵 조정안](mcp-workflow-roadmap.md)에
정리했습니다. 별도 [로컬 작업 CLI·에이전트](local-workflow.md)는 입력 계약을 확인한 프로파일과
고정 CPU 작업만 실행합니다.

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

### 여러 수집 보고서 조회

확보한 로컬 snapshot은 `scripts/poc_catalog_agent.py`에서 `--inventory-report`를 반복해
함께 조회합니다. `--source`는 입력한 보고서 전체에서 출처를 선택하며, 생략하면 모두 선택합니다.
같은 snapshot의 중복 선택이나 manifest·카탈로그 지문 불일치는 MCP 실행 전에 거부합니다.
기존 단일 보고서 명령도 그대로 사용할 수 있습니다.

```bash
uv run python scripts/poc_catalog_agent.py \
  --inventory-report reports/inventory/2026-10-05-58.json \
  --inventory-report reports/inventory/2026-10-05-kpdc-science-services.json \
  --inventory-report reports/inventory/2026-10-05-kpdc-kvh-catalog.json \
  --inventory-report reports/inventory/2026-10-05-kpdc-kaos-catalog.json \
  --source kpdc-research-data \
  --source kopri-antagen-projects --source kopri-meteorite-references \
  --source kopri-rock-references --source kopri-kvh-specimens \
  --source kopri-kaos-query-references --query ""
```

빈 검색어는 선택한 목록 전체의 건수와 snapshot별 상세 예시 최대 3개를 반환합니다.
각 목록의 출처·검증 범위를 따로 유지하며, 표본·관측자료 참조를 독립 데이터셋으로 합산하지 않습니다.
로컬 `data/`의 수집 결과가 필요하고, 서버는 원천 다운로드나 모델 실행을 수행하지 않습니다.

### 단일 서버에서 수집 목록 검색

여러 snapshot을 한 서버에서 조회하려면 별도 준비 명령으로 로컬 SQLite 색인을 만듭니다.
Python 표준 라이브러리를 사용하며 추가 서비스나 패키지는 필요하지 않습니다.

```bash
uv run python -m kodfc.inventory_index \
  --project-root . \
  --inventory-report reports/inventory/2026-10-11-17.json \
  --output data/preview/2026-10-11/inventory-index-all-v3

uv run kodfc mcp serve \
  --inventory-index data/preview/2026-10-11/inventory-index-all-v3
```

2026-10-13 [국가포털9월 월간98,738개](../reports/inventory/2026-10-13-national-monthly-export-20260930.json)를 [별도5개 서버](../data/preview/2026-10-13/national-monthly-20260930/mcp-host.example.json)에서 전체 객체 검증했다. [주15개 서버](../data/inventory/2026-10-13/national-monthly-export-recheck/integration/mcp-host.with-inventory-index.example.json)는 신규3개를 포함한1,311,579개 등록이다. [조회 범위 안내](public-inventory-poc.md#공공데이터포털-2026년9월-월간-목록)를 참고한다. 광주 관계55,000개와 별도 월간98,738개는 주 합계에서 제외한다. 원천·모델 실행·전국 현재 전수는 미검증이다.

이전 [전체 인덱스 검증](../reports/inventory/2026-10-11-inventory-index-refresh.json)은 **451개 snapshot·141개 활성 출처의 1,296,487개 목록 항목**을 단일 서버에 연결한다. 원본1,296,487개 JSON 객체와 모든 검색 필드를 대조했다. MCP에서는 전체 건수·141개 출처 건수, 각 snapshot 첫·마지막 상세, 통합 검색 페이지와 공개 CLI 실행을 검증했다. 전국 현재 전수성과 원천 자료의 동일성·모델 적합성을 검증한 것은 아니다.

현재 전체 인덱스는 약2.30GiB다. 이번 로컬 관측에서 서버 기동12.6초, 전체 부분문자열 검색은 페이지당15.2~32.3초였다. 실행 시간은 검색어·필터와 로컬 환경에 따라 달라진다.

완성된 색인은 기존 에이전트 예제에서도 조회할 수 있다.

```bash
uv run python scripts/poc_catalog_agent.py \
  --inventory-index data/preview/2026-10-11/inventory-index-all-v3 \
  --query '한국어'

uv run python scripts/poc_catalog_agent.py \
  --inventory-index data/preview/2026-10-11/inventory-index-all-v3 \
  --source chungbuk-bigdata \
  --query 'tdw_road_mlrd_trfc_acdnt_anls_rgn_cb_whol'
```

색인 모드는 `input_index`에 완료 manifest·DB 지문과 입력 건수, `matches_in_index`에 필터 적용 결과 건수를 반환한다. `--source`는 하나까지 지정하며 생략하면 전체 출처를 검색한다. 기존 `--repository-root`·`--inventory-report` 모드와 `matches_in_shard`는 유지한다. `--card-repository-root`는 색인에서도 같은 출처·원본 ID가 일치하는 별도 카드를 참조하며 입력 버전이나 모델 적합성을 검증된 상태로 바꾸지 않는다. 색인 manifest가 조회 도중 바뀌면 결과를 거부한다.

`kodfc-mcp --inventory-index ...`도 같은 서버를 실행합니다. `--repository-root`와
`--inventory-index`는 동시에 지정할 수 없습니다. 기존 저장소 방식은 그대로 지원합니다.
색인 생성의 `--inventory-report`와 `--source`는 여러 번 지정할 수 있습니다.

색인 생성은 보고서·manifest·카탈로그 지문, 카탈로그 스키마·분류체계, 카드의 구조·연결을
검사합니다. 중복 dataset ID와 현재 등록부에 없는 출처 또는 다른 주소·종류는 오류로 처리합니다.
조회용 출처 사전은 project root의 현재 등록부를 사용합니다. 같은 출처의 과거 이름은
manifest의 `source_name_variants`에 기록하고 개별 카탈로그 레코드의 원래 표기는 보존합니다.
완료 manifest를 마지막에 쓰며 기존 디렉터리를 덮어쓰지 않습니다. 실패한 디렉터리는
완료 색인으로 사용할 수 없으므로 원인을 해결한 뒤 새 출력 디렉터리로 생성합니다.

서버는 시작할 때 DB 전체 SHA-256을 확인하고 읽기 전용으로 엽니다. 조회 중 파일의
교체·크기·수정 시각·링크 수 변경을 감지하면 반환을 거부합니다. 색인은 생성 시점에 검증한
카탈로그·카드 문서를 보존합니다. 원래 snapshot이 바뀌어도 자동 반영하지 않으며,
갱신하려면 새 색인을 만들고 서버를 재시작합니다. 색인과 manifest는 신뢰하는 로컬
준비 명령으로 생성해야 하며, 지문 일치는 제공처의 최신성이나 진위를 대신하지 않습니다.

여섯 도구, 리소스와 prompt, 검색 필터·응답 형식·최대 반환 수는 기존 방식과 같습니다.
검색 순서는 보고서에 나열된 snapshot 순서와 각 카탈로그의 행 순서입니다. `offset`은
이 합쳐진 순서에서 적용됩니다. 검색어는 기존과 같은 대소문자 무시 부분 문자열이며,
관련도 순위나 추천 점수는 생성하지 않습니다. 색인 생성만 로컬 파일을 쓰고 MCP 조회는
파일·원격 서비스·모델 실행을 변경하지 않습니다.

```mermaid
flowchart LR
    A[수집 보고서와 고정 snapshot] --> B[스키마·참조·지문 검사]
    B --> C[로컬 검색 색인과 완료 manifest]
    C --> D[stdio 서버 하나]
    D --> E[agent: 기존 여섯 조회 도구]
```

공통 카탈로그·카드 스키마 버전은 바뀌지 않습니다. 색인의 내부 형식은 `0.1.0`이며
DB만 복사하지 말고 완료 manifest와 함께 보관합니다. 실제 원천 행, 프로파일링과 모델
학습은 이 색인의 대상이 아닙니다.

## Codex 프로젝트 호스트 적용

**2026-10-15 단일 서버 전환.** F02 완료 보고서의 516개 snapshot을 카탈로그 0.2.0
`inventory` 계층으로 변환하고 FTS5 검색 표를 포함한 색인 하나
(`data/preview/2026-10-15/inventory-index-v0.2`, 1,311,959개 항목)를 만들어, 프로젝트
`.codex/config.toml`의 17개 서버를 `kodfc-inventory` 서버 하나로 바꿨다. 이전 17개 서버가
제공하던 항목을 모두 대조해 누락 0건·합계 일치를 확인했고, 이전 설정은
`data/preview/2026-10-15/codex-config.17-servers.bak.toml`에 보존했다. 같은 stdio 명령으로
도구 6개, 상태 1,311,959개, 검색·상세·`tier` 필터·로컬 입력 템플릿을 확인했다. 3자 이상
검색어는 FTS5로 0.06~0.7초, 2자 검색어와 `tier`·분류 필터만 쓰는 질의는 전체 스캔으로 약
7~8초다. Codex Desktop 앱 안에서의 호스트 재검증은 아직 하지 않았으며, 앱을 다시 시작해야
새 설정이 적용된다. 아래 기록은 전환 전 상태다.

2026-10-14에 이 컴퓨터의 프로젝트 `.codex/config.toml`에 F01 완료 주 조회본의
16개 서버를 적용했다. 당시 합계는 **1,311,581개 항목·515개 snapshot**이었다.
이후 [F02 공식 ID 대조·통합](../reports/workflows/2026-10-14-f02-completion.json)을 완료하고
신규 지역 ID 378개를 추가한 **17개 서버·1,311,959개 항목·516개 snapshot**을 적용했다.
기존 SQLite 색인 2개와 추가 snapshot 서버 15개를 참조하며, 별도 관계·월간 조회본을
주 합계에 중복 가산하지 않는다. 컴퓨터별 절대경로가 담긴 설정은 Git에서 제외한다.

[OpenAI의 MCP 설정 문서](https://developers.openai.com/codex/extend/mcp)에 따라
신뢰된 프로젝트의 `.codex/config.toml`을 사용했다. 명령은 이 저장소의 Python 환경에서
`-m kodfc.mcp_server`를 실행하며, `enabled_tools`는 아래 여섯 조회 도구로 제한한다.
색인 시작 지문 검사에 필요한 시간을 고려해 `startup_timeout_sec = 120`,
`tool_timeout_sec = 60`으로 설정했다. 전역 설정과 승인 정책은 변경하지 않았다.

[F01 시점 실제 호스트 검증 요약](../reports/workflows/2026-10-14-f12-host-verification.json)은
설치된 **Codex Desktop app-server 0.162.0-alpha.17.2**의 별도 stdio 프로세스에서 얻었다.
프로젝트 설정을 읽는 임시 thread를 만들고 각 서버의 도구 발견·읽기 전용 annotation·상태·
검색·상세 조회를 검증했다. 서버별 첫 객체 16개의 검색·상세·고정 원본 지문을 대조했고,
전체 건수 합계도 확인했다. 이 실행에서 전체 1,311,581개 객체를 다시 대조한 것은 아니다.
모델 `turn/start`는 호출하지 않았고 임시 thread 구독과 검증용 호스트는 정상 종료했다.

실행 중인 GUI 앱의 기본 제어 소켓이 없어 최초 연결 시도가 실패한 기록과 별도 호스트 검증은
그대로 보존한다. 이후 [F01 시점 현재 Codex Desktop 대화의 직접 호출 검증](../reports/workflows/2026-10-14-current-thread-mcp-verification.json)에서
설정과 일치하는 **16개 서버·96개 도구**가 실제 노출됨을 확인했다. 서버마다 상태·첫 검색·
동일 ID 상세를 호출한 48개 응답을 보존하고, 첫 원본 객체 16개와 검색·상세 응답의 완전 일치 및
상태 건수 합계 1,311,581개를 확인했다. GUI 클릭, 전체 객체, 카드·스키마·분류체계 도구 호출은
이 직접 호출 검증에 포함하지 않는다.

[F02 최종 호스트 검증](../reports/workflows/2026-10-14-f02-final-host-verification.json)은 별도
bundled Codex app-server에서 **17개 서버·102개 읽기 전용 도구**의 발견, 상태·검색·상세,
서버별 첫 원본 객체 17개와 합계 1,311,959개·516 snapshot을 확인했다. 임시 thread 정리와
호스트 종료 코드 0도 확인했다. 2026-10-14 검증 당시 새 F02 서버는 해당 대화에 아직
노출되지 않았으므로 앞선 16개 서버 직접 호출 기록과 구분한다. 최종 호스트 실행에서도 GUI 클릭·전체 객체 재대조·
카드·스키마·분류체계 도구 호출은 검증하지 않았다.
원격 CI·공개 릴리스·운영 담당자 수락도 완료로 표시하지 않는다.

아래 명령은 이 컴퓨터의 로컬 데이터·프로젝트 설정·보존 증빙을 이용해 F02 최종
17개 서버 호스트 검증을 재현한다. 2026-10-15 단일 서버 전환 뒤에는 보존한 이전 설정을
기준으로 해야 한다. 실행·설정 근거는 위 최종 호스트 검증 요약에 보존한다.

```bash
uv run --offline python -B data/inventory/2026-10-14/f12-host-after-f02/after_f02.py verify
```

## Claude Code·Claude Desktop 적용

같은 stdio 서버를 Claude Desktop과 Claude Code에서 그대로 씁니다. 경로는 컴퓨터마다 다르므로
아래 예시의 `/absolute/path/to/KoDFC`를 바꿔 씁니다. 두 앱 모두 서버를 띄울 때 터미널의 `PATH`와
작업 디렉터리를 물려받지 않을 수 있으므로 `uv`나 상대경로 대신 절대경로를 씁니다.

### Claude Desktop 확장(.mcpb)

`integrations/claude-desktop`은 Claude Desktop 확장 묶음의 원본입니다. 의존성을 넣지 않고,
사용자가 고른 KoDFC 저장소의 `.venv/bin/python`으로 서버를 실행합니다(macOS·Linux).

```bash
uv run python scripts/build_claude_desktop_extension.py --output dist/kodfc.mcpb
```

만든 `kodfc.mcpb`를 열면 Claude Desktop의 설치 창이 뜹니다. 설정은 두 가지입니다.

- **KoDFC 저장소**: `uv sync`로 `.venv`를 만든 체크아웃 폴더
- **조회할 카탈로그(선택)**: 수집 색인 폴더(`manifest.json`, `catalog.sqlite`) 또는 저장소 루트.
  비우면 KoDFC 저장소의 `catalog/`를 조회합니다.

`--kodfc-root`·`--catalog-path`에 절대경로를 주면 그 값을 설정 기본값으로 넣은 파일을 만듭니다.
이 파일에는 그 컴퓨터의 경로가 들어가므로 공유하지 않습니다. 실행 스크립트
`server/launch.sh`는 폴더 안 파일을 보고 `--inventory-index`와 `--repository-root` 중 하나를
고르며, 비어 있는 설정·`${HOME}`·`~/`도 처리합니다. 오류 메시지에는 경로를 넣지 않습니다.

확장 대신 `claude_desktop_config.json`(macOS는 `~/Library/Application Support/Claude/`)의
`mcpServers`에 아래 Claude Code 예시와 같은 `command`·`args`를 직접 넣어도 됩니다. 이때는 앱을
다시 시작해야 합니다.

### Claude Code

이 컴퓨터에만 둘 때는 local 범위로 추가합니다. `~/.claude.json`에 저장되어 Git에 들어가지
않습니다.

```bash
claude mcp add -s local kodfc-inventory -- \
  /absolute/path/to/KoDFC/.venv/bin/python -m kodfc.mcp_server \
  --inventory-index /absolute/path/to/KoDFC/data/preview/2026-10-15/inventory-index-v0.2
claude mcp list   # kodfc-inventory: ... - Connected
```

저장소 루트의 `.mcp.json`도 읽습니다. 절대경로가 들어가므로 `.gitignore`에서 제외했고,
처음 열 때 한 번 승인해야 연결됩니다.

```json
{
  "mcpServers": {
    "kodfc-inventory": {
      "type": "stdio",
      "command": "/absolute/path/to/KoDFC/.venv/bin/python",
      "args": ["-m", "kodfc.mcp_server", "--inventory-index",
               "/absolute/path/to/KoDFC/data/preview/2026-10-15/inventory-index-v0.2"]
    }
  }
}
```

색인 서버는 시작할 때 DB 전체 SHA-256을 확인합니다. 3.5GB 색인의 기동 시간은 로컬 디스크의
Linux에서 4~5초, 이 Mac의 공유 폴더를 거치는 Linux VM에서 21~35초였습니다. macOS에서 직접
잰 값은 아직 없습니다(검증 요약의 `not_verified`). Claude Code에서
연결이 시간 초과로 실패하면 `MCP_TIMEOUT=120000 claude`처럼 시작 대기 시간(밀리초)을 늘립니다.

### 2026-10-16 검증

[검증 요약](../reports/workflows/2026-10-16-claude-code-mcp-verification.json)

**Claude Desktop(이 Mac, 실제 색인)**: 확장을 설치하자 Claude Desktop이 이 Mac에서 서버를 직접
띄웠고, 같은 앱에 연결된 Claude 세션에 도구 6개가 노출됐습니다. 그 도구로 다음을 확인했습니다.

- 상태 1,311,959건, `교통사고` 검색 2,030건
- 1.5MB 항목(`kamis-open-api-15`)이 생략 표시로 줄어 반환되고, 그 `pointer`로 코드표 시트 8개를
  나눠 받음
- `CARD_NOT_AVAILABLE` 오류 JSON, `full` 검색의 `size_limited`

**Claude Code 2.1.301(모델 claude-sonnet-5-5, `claude -p`)**: 이 Mac의 실제 색인 전체를 압축
전송해 지문(SHA-256)이 manifest와 같은지 확인한 뒤 local 범위 서버로 연결했습니다. 모델이 상태
1,311,959건, `교통사고` 2,030건, `kamis-open-api-15`의 생략 표시를 따라 코드표 시트 8개 이름,
`CARD_NOT_AVAILABLE`, `full` 검색의 `size_limited`를 도구 결과 그대로 보고했습니다. 이 Mac의
Linux VM에 있는 `claude`는 호스트 설정으로 막혀 있어(`claude is not enabled in this environment`)
CLI는 클라우드 Linux에서 실행했습니다. 그 밖에 실제 수집 snapshot 3개(55건)로 만든 0.2.0 색인,
저장소 curated 카탈로그 3건, 나눠 보기용 합성 코드북 항목으로 다음을 확인했습니다.

- `claude mcp list` 연결, 도구 6개 노출, 상태·검색·상세·카드·스키마 값 일치
- `next_offset` 페이지 이동, `tier`·`has_card`·`view` 필터, 오류 JSON의 `code`·`next_action` 해석
- 수정 전에는 798,812자·111,394자 항목의 `get_dataset` 결과가 상한 초과로 대화에 들어가지 않음.
  수정 후 각각 8,118자·5,005자로 정상 반환
- 모델이 따로 설명을 받지 않고 생략 표시의 `pointer`와 `offset`을 써서 600행 중 450번 행과
  68,000자 문서의 끝부분을 찾음

**실제 색인 전수 검사**: 1,311,959건 모두 `get_dataset` 응답이 상한 안이었습니다. 상한 이하인
1,310,754건은 바뀌지 않았습니다. 상한을 넘는 1,205건은 생략 표시 1,912개와 2,028쪽을 모두
따라가 상한 안에서 원래 `provider_metadata`(인라인 `data:` URI 표시 처리 후)로 다시 맞춰졌습니다.
큰 항목이 든 위치와 출처별 첫 페이지 1,569개의 검색 응답도 상한 안이었습니다.

### Claude Code에서 알아 둘 점

- 도구는 지연 로딩되어 모델이 ToolSearch로 불러온 뒤 호출합니다. 서버 instructions와 도구
  설명이 찾는 근거가 됩니다.
- `ListMcpResourcesTool`은 고정 리소스만 보여 주고 URI 템플릿은 보여 주지 않습니다. 그래서
  템플릿을 instructions와 고정 리소스 `kodfc://guide`에 적었습니다. 검증에서는 모델이 URI를
  따로 듣지 않고도 `kodfc://cards/aihub-569`를 바로 읽었습니다.
- 리소스 없음 오류(`-32602`, MCP 명세)는 Claude Code가 자체 문구("Resource not found ...")로
  바꿉니다. 명세를 지키려고 오류 코드는 바꾸지 않았습니다. 대신 카드 리소스 설명과 guide에
  `get_fitness_card` 도구 오류로 이유를 확인하라고 적었고, 검증에서 모델이 그렇게 해서
  `CARD_NOT_AVAILABLE`과 `next_action`을 얻었습니다.
- Claude Code는 prompt 인자를 공백으로 나눠 앞에서부터 넘기고 나머지는 버립니다. 따옴표로
  묶어도 마찬가지입니다. 그래서 `plan_dataset_selection`의 인자를 모두 선택으로 바꾸고, 명령과
  함께 쓴 문장 전체를 목표·제약으로 해석하라고 prompt에 적었습니다. 검증에서 여러 단어 목표를
  그대로 반영했고, 인자 없이 실행하면 목표를 먼저 물었습니다.
- 프로젝트 `.mcp.json` 서버는 승인 전까지 `claude mcp list`에 "Pending approval"로 표시됩니다.
- `get_catalog_status`의 `schema_version`(`0.1.0`)은 상태 응답 형식의 버전입니다. 모델이 이를
  카탈로그 스키마 버전과 혼동한 적이 있어 도구 설명에 구분을 적었습니다.

## Tools

| 이름 | 역할 |
|---|---|
| `search_datasets` | 검색어, 출처, 모달리티, 태스크, 언어, 접근 조건으로 검색 |
| `get_dataset` | `dataset_id`로 카탈로그 항목 조회. `pointer`·`offset`으로 생략된 `provider_metadata`를 나눠 조회 |
| `get_fitness_card` | 안전하게 연결되고 구조·무결성 검사를 통과한 카드 조회 |
| `get_catalog_status` | 항목 수, 카드 연결·검증 수와 무결성 문제 조회 |
| `get_schema` | 이름과 버전(생략 시 최신)으로 KODFC JSON Schema 조회 |
| `get_taxonomy` | 제공처와 도메인·모달리티·태스크 분류체계 조회 |

검색은 `limit`을 생략하면 20개와 서버 최대 결과 수 중 작은 값만큼 반환하며, 지정한 `limit`은
서버 최대 결과 수를 넘을 수 없습니다. 최대 결과 수는 `kodfc mcp serve`(또는 `kodfc-mcp`)의
`--max-results` 옵션으로 지정하며, 기본값은 50개이고 1 이상 100 이하에서만 설정할 수 있습니다.
`search_datasets`의 입력 스키마는 `limit`의 `minimum`·`maximum`과 `offset`의 `minimum`을
서버 설정에 맞춰 알립니다. 범위 밖 값은 `INVALID_LIMIT`·`INVALID_OFFSET`으로 거부합니다.

### 응답 계약 v0.2

도구 6개와 읽기 전용 경계는 그대로이며, MCP 경계의 응답 형태만 바뀝니다. 서비스 계층과
CLI(`kodfc repository search` 등) 출력은 v0.1과 같습니다. 구현은 `kodfc.mcp_contract`에 있습니다.

- **입력 스키마**: 모든 인자에 설명이 있습니다. `source`·`modality`·`task`는 서버가 연
  분류체계의 값을, `access_type`은 catalog 스키마의 `access.type` 값을, `get_schema`의 `name`은
  지원 스키마 이름을 `enum`으로 알립니다. `dataset_id`에는 허용 `pattern`이 있습니다.
- **검색 응답**: `contract_version`, `view`, `items`, `total`, `offset`, `limit`,
  `next_offset`, `has_more`입니다. 다음 페이지는 `next_offset`을 `offset`으로 넘기고,
  `has_more`가 `false`(`next_offset`이 `null`)면 끝입니다.
- **요약 보기**: `view`의 기본값은 `summary`이며 항목마다 `dataset_id`, `name`, `source`
  (`id`·`name`·`provider`), `status`, `tier`, `access_type`, `license_name`, `domains`,
  `modalities`, `tasks`, `languages`, `updated_at`, `has_card`만 돌려줍니다. 값은 원 항목에서
  그대로 옮기며 없으면 `null`·빈 배열입니다. 전체 항목이 필요하면 `view: "full"`을 쓰거나
  `get_dataset`을 호출합니다. 2026-10-11 전체 색인 기준 20건 응답은 17.4KB에서 9.2KB로 줍니다.
- **필터 검증**: 분류체계에 없는 `source`·`modality`·`task`·`domain`·`access_type`·`status`는
  v0.1처럼 0건을 돌려주지 않고 `INVALID_FILTER`로 거부하며 허용 값(최대 20개)을 알려 줍니다.
  빈 문자열과 `null`은 필터 없음입니다.
- **카탈로그 0.2.0**: `tier`(`inventory`·`curated`) 필터와 요약의 `tier` 필드가 있습니다.
  0.1.0 항목은 `tier`가 `null`이며 `tier` 필터에 걸리지 않습니다. `get_schema`는 `version`
  인자(생략 시 최신)로 0.1.0 스키마도 돌려주며, 0.2.0 카드가 현재 카탈로그 항목과 다르면
  `get_fitness_card`는 `CARD_STALE` 오류를 냅니다. 자세한 규칙은
  [스키마 버전 정책](schema-versioning.md)을 봅니다.
- **추가 필터**: `domain`, `status`(`draft`·`indexed`·`reviewed`·`deprecated`),
  `has_card`(`true`면 카드가 연결된 항목만, `false`면 없는 항목만)를 받습니다. 저장소와 수집
  색인이 같은 결과를 냅니다. CLI `kodfc repository search`도 `--domain`, `--status`,
  `--has-card`/`--no-has-card`를 받습니다.
- **수집 색인 검색**: 새로 만드는 색인(`python -m kodfc.inventory_index`)은 FTS5 trigram 표를
  함께 만들고, 3자 이상 검색어는 이 표로 찾습니다. 결과는 기존 부분 문자열 검색과 같고
  2자 이하 검색어와 이전 색인은 기존 전체 스캔을 씁니다. 실제 색인 40만 건 표본에서
  검색은 0.12초에서 0.01초 이하로 줄고 DB 크기는 약 21% 늘었습니다. 이 SQLite가
  trigram을 지원하지 않으면 표 없이 만듭니다. 이미 만든 색인을 바꾸려면 새로 만들어야 합니다.
- **출력 스키마**: `search_datasets`, `get_catalog_status`, `get_taxonomy`는 고정 필드의
  `outputSchema`를 가집니다. `get_catalog_status`에는 `contract_version`이 추가됩니다.
  `get_dataset`·`get_fitness_card`·`get_schema`는 각각 `catalog`·`fitness-card` 스키마나 JSON
  Schema 문서 자체를 그대로 반환합니다. 단, `get_dataset`은 응답 크기 상한을 넘을 때
  `provider_metadata`만 아래처럼 줄이며, `search_datasets` 페이지에는 `size_limited`가 있습니다.
- **응답 크기 상한**: 모든 검색·상세 응답은 압축 JSON 기준 추정 16,000토큰, 40,000자 이하로
  맞춥니다(`kodfc.mcp_budget.RESPONSE_TOKEN_BUDGET`·`RESPONSE_CHAR_BUDGET`). 토큰은 ASCII 3자를
  1토큰, 한글 등 그 밖의 문자 1자를 1토큰으로 추정합니다. Claude Code는 도구 결과가 기본
  25,000토큰(`MAX_MCP_OUTPUT_TOKENS`) 또는 50,000자를 넘으면 대화에 넣지 않고 파일로만
  남기므로 여유를 둡니다. 상한 이하인 항목은 바꾸지 않습니다.
- **`provider_metadata` 생략 표시**: 항목이 상한을 넘으면 `provider_metadata` 안만 줄입니다.
  먼저 긴 인라인 `data:` URI(base64 이미지)를 `[kodfc_omitted: inline data URI image/png, N chars]`로
  바꾸고, 그래도 크면 큰 하위 값을 아래 표시로 바꿉니다. `license`·`access`·`source` 등 다른
  필드와 판단 근거는 줄이지 않습니다. `full` 검색 항목과 `kodfc://datasets/{dataset_id}`도 같습니다.

```json
{"kodfc_omitted": {"pointer": "/provider_metadata/official_codebook/sheets",
                   "type": "array", "length": 12, "approx_tokens": 567000}}
```

- **나눠 보기**: `get_dataset`에 같은 `dataset_id`와 표시의 `pointer`(RFC 6901 JSON Pointer,
  `/provider_metadata` 아래만)를 넘기면 `{contract_version, dataset_id, pointer, type, value,
  total, offset, next_offset, has_more}`를 돌려줍니다. 배열과 객체는 `offset`이 0이면 먼저 큰
  하위 값 몇 개만 표시로 바꾼 개요를 주고, 그렇게 맞지 않으면 배열 원소·객체 키 순서로
  나눕니다. 문자열은 글자 단위로 나누며, 이때 `offset`·`total`은 인라인 `data:` URI를 표시로
  바꾼 뒤의 글자 수입니다. 다음 부분은 `next_offset`을 `offset`으로 넘깁니다.
- **검색 페이지 크기**: 상한에 닿으면 `limit`보다 적게 담고 `size_limited`를 `true`로 둡니다.
  남은 항목은 `next_offset`으로 이어 봅니다. 2026-10-16 실제 색인에서 항목 JSON이 4만 자를
  넘는 항목은 약 1,200건, 10만 자를 넘는 항목은 47건(최대 약 1.5MB)이었고 크기 대부분은
  `provider_metadata`였습니다.
- **오류**: 도구 오류는 `isError: true`이고 본문은 아래 JSON입니다. MCP SDK가 앞에
  `Error executing tool <이름>:`을 붙이므로 클라이언트는 첫 `{`부터 해석하거나
  `kodfc.mcp_contract.parse_tool_error`를 씁니다. 경로와 원문 값은 넣지 않습니다.

```json
{"error": {"code": "DATASET_NOT_FOUND", "message": "데이터셋을 찾을 수 없습니다: x",
           "retryable": false, "next_action": "search_datasets로 dataset_id를 다시 확인하세요."}}
```

주요 오류 코드는 `INVALID_LIMIT`, `INVALID_OFFSET`, `INVALID_QUERY`, `INVALID_FILTER`,
`INVALID_DATASET_ID`, `INVALID_POINTER`, `DATASET_NOT_FOUND`, `CARD_NOT_AVAILABLE`, `CARD_INVALID`, `CARD_STALE`,
`SCHEMA_NOT_FOUND`, `SCHEMA_VERSION_UNSUPPORTED`, `INDEX_INVALID`입니다. 코드가 없는 내부 메시지는 `KODFC_ERROR`로 표시합니다.

**v0.1에서 바뀌는 점**: 검색 항목의 기본 형태가 요약이고, 페이지 필드가 늘었으며, 등록되지
않은 필터 값이 오류가 됩니다. 검색 결과에서 `dataset_id`만 쓰고 상세를 `get_dataset`으로
보는 기존 PoC 스크립트는 그대로 동작합니다. 이미 떠 있는 MCP 서버는 다시 시작해야 적용됩니다.

## Resources와 Prompt

- `kodfc://status`
- `kodfc://guide` (도구 순서, URI 템플릿, 응답 크기 상한, 오류 형식 안내)
- `kodfc://schemas/catalog`
- `kodfc://schemas/fitness-card`
- `kodfc://schemas/profile-report`
- `kodfc://taxonomy`
- `kodfc://datasets/{dataset_id}`
- `kodfc://cards/{dataset_id}`
- `kodfc://datasets/{dataset_id}/local-input-template`
- `plan_dataset_selection` prompt

`local-input-template`은 카탈로그 항목의 `dataset_id`와 출처 식별 필드(`source.id`,
`source_dataset_id`, `dataset_url`)만 채운 [로컬 입력 계약](local-input-contract.md) 템플릿과
채울 칸(`fill_in`), 허용 작업, 카탈로그에 없어 계획이 거부될 필드(`missing_catalog_fields`,
`plannable`)를 돌려줍니다. 버전·파일·허용 작업·권리 근거 URL은 비워 두며 카탈로그에서
추정하지 않습니다. 이 리소스는 읽기 전용이며 파일을 읽거나 작업을 실행하지 않습니다.
에이전트는 이를 채운 뒤 사용자 승인 아래 MCP 밖의 `kodfc workflow` CLI로 계획·실행합니다.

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

## 기능 문서 조회 에이전트 PoC

공식 기능 문서를 보존한 카드에서는 데이터셋 ID와 기능 ID를 지정해 입력·출력 항목
정의를 구조화된 JSON으로 조회할 수 있습니다. 수집한 로컬 카드 저장소가 필요합니다.

```bash
uv run python scripts/poc_operation_agent.py \
  --repository-root data/preview/2026-10-07/ulsan-api-operation-cards-after-346 \
  --dataset-id data-go-kr-15099676 --operation-sequence 42558
```

이 클라이언트는 기존 `get_dataset`과 `get_fitness_card`만 호출합니다. MCP 도구 수는
6개로 유지하며, 서비스 API 주소를 열거나 모델을 실행하지 않습니다. 반환값의
`scope`는 `documentation_only`이고 적합성·모델 입력 매핑은 `not_assessed`입니다.
요청주소의 빈 표시, 항목크기, 필수 여부 표기는 출처 문자열 그대로 반환합니다.

카드와 카탈로그의 ID, 문서의 원본 ID·출처 URL, 기능 ID의 유일성, 근거 참조와 표의
구조를 확인합니다. 문서가 없거나 검증에 실패하면 추정 결과 대신 오류를 반환합니다.
`official_operation_documentation` 관측을 읽는 별도 PoC이며 기존 카탈로그·카드
스키마와 MCP 응답은 바꾸지 않습니다. 새 클라이언트의 JSON 형식 버전은 `0.1.0`입니다.

## 표준데이터 항목 정의 조회 PoC

표준 상세의 요청변수·출력결과 문서를 보존한 카드에서는 다음 명령으로 항목 표시와
설명을 JSON으로 조회합니다. 해당 로컬 카드 저장소가 필요합니다.

```bash
uv run python scripts/poc_standard_agent.py \
  --repository-root data/preview/2026-10-09/standard-api-parameter-cards-after-346 \
  --dataset-id data-go-kr-15114136
```

기존 `get_dataset`, `get_fitness_card`만 사용하며 MCP 도구는 6개를 유지합니다.
문서의 출처 ID·URL, 요청·출력 구역 제목, 허용 열, 근거 참조를 확인합니다.
문서가 없거나 다른 데이터셋의 문서이면 오류를 반환합니다.

출처 열 제목이 `항목명(국문)`이어도 실제 값은 영문 식별자 형식일 수 있어
`item_display`로 그대로 반환합니다. 샘플 값은 포함하지 않으며 타입·필수 여부나
모델 입력 호환성을 추정하지 않습니다. `scope`는 `documentation_only`이고
서비스·모델 실행은 `not_executed`입니다. 이 별도 클라이언트의 형식 버전은
`0.1.0`이며 기존 카탈로그·카드 스키마와 MCP 응답은 변경하지 않습니다.

## 공개 통계와 로컬 CPU 실행 연결 예제

[KOSIS 인구 통계 예제](../examples/kosis-population/README.md)는 기존 `get_dataset`으로
고정 통계표의 출처를 확인하고, 별도로 확보한 CSV를 명시한 `allowed_root` 내부에서
검사한 뒤 로컬 CPU 회귀 모델을 학습·평가합니다. 입력 지문·기간·단위·집계 관계를
확인하고 평가 구간을 학습에서 제외합니다.

CSV 원천 행은 MCP에 전달하지 않습니다. 다운로드·모델 실행은 별도 예제 프로그램의
작업이며 MCP 서버는 읽기 전용 도구 6개를 유지합니다. 새로운 MCP 실행 도구,
외부 LLM·GPU·원격 전송, 추천·비교 기능은 추가하지 않습니다.
