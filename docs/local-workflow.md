# MCP 조회와 로컬 처리 작업

2026-10-14 구현 기준, 2026-10-15 범위 정리. MCP는 여섯 개의 로컬 stdio 읽기 전용
도구를 유지한다. 에이전트가 조회한 출처 식별자를 로컬 입력 계약과 대조하고, 파일 처리는
별도 `kodfc workflow` CLI에서 실행한다. 의존성 추가나 기존 스키마 변환은 없다.
F09의 KOSIS 밖 실제 태스크 검증은 사용자 요청에 따라 추후 과제로 남겼으며,
완료 내용과 후속 조건은 [최종 분석 보고서](final-analysis-report.md)에 정리한다.

## 실행 경계

```mermaid
flowchart LR
    A[에이전트 호스트] -->|검색·근거 조회| B[stdio MCP · 여섯 조회 도구]
    B --> C[카탈로그·카드·스키마]
    A -->|출처 식별자 대조| D[로컬 입력 계약]
    D --> E[workflow plan]
    E -->|명시적 로컬 처리 허용| F[workflow run]
    F --> G[allowed_root · SHA-256 검증]
    G --> H[프로파일 또는 고정 CPU 모델]
    H --> I[비공개 결과·상태·감사 기록]
```

호스트가 권한과 작업 순서를 관리하고 서버는 조회에 집중한다. 이 분리는
[MCP 2025-11-25 아키텍처의 호스트·클라이언트·서버 역할](https://modelcontextprotocol.io/specification/2025-11-25/architecture)을
따른다. 현재 에이전트는 결정적인 Python 프로그램이며 LLM을 호출하지 않는다.
외부 설명, URL, 명령 예시를 코드나 권한으로 사용하지 않는다.

`scripts/poc_workflow_agent.py`는 실제 stdio 클라이언트로 도구 계약·카탈로그 상태를
검증하고 검색과 상세 조회를 수행한다. 입력 파일, 원문 행과 결과를 MCP에 보내지 않는다.
MCP 연결을 닫은 뒤 별도 로컬 처리를 수행한다.

## 입력과 실행

[로컬 입력 계약](local-input-contract.md)에 데이터셋·출처·원본 ID·URL·버전·파일 크기·
SHA-256·허용 작업을 선언한다. 계약 파일 자체에는 원천 데이터나 키를 넣지 않는다.
작업 폴더는 입력 루트 밖의 전용 `0700` 디렉터리다. 부모 폴더는 먼저 준비한다.

MCP 서버의 `kodfc://datasets/{dataset_id}/local-input-template` 리소스가 출처 식별 필드를 채운
템플릿을 주므로, 사용자는 버전·파일 지문·허용 작업·권리 근거만 채운다. 카탈로그 대조는
MCP와 같은 저장소(`--repository-root`)나 수집 색인(`--inventory-index`) 중 하나로 한다.

```bash
uv sync --all-groups
uv run kodfc workflow plan \
  --repository-root /path/to/catalog-repository \
  --contract /private/path/input-contract.json \
  --allowed-root /private/path/inputs \
  --job-root /private/path/jobs
```

계획 생성은 입력 파일을 읽지 않고 실행 권한을 부여하지 않는다. 반환된 작업 ID를 사용한다.

```bash
uv run kodfc workflow run --job-root /private/path/jobs \
  --job-id JOB_ID --allow-local-processing
uv run kodfc workflow status --job-root /private/path/jobs --job-id JOB_ID
uv run kodfc workflow cancel --job-root /private/path/jobs --job-id JOB_ID
uv run kodfc workflow retry --job-root /private/path/jobs --job-id JOB_ID
uv run kodfc workflow list --job-root /private/path/jobs
uv run kodfc workflow result --job-root /private/path/jobs --job-id JOB_ID
```

`plan`의 `--action profile|cpu_baseline`으로 작업을 명시할 수 있다. 생략하면 이전처럼 모델
계약이 있으면 `cpu_baseline`, 없으면 `profile`이며, 명시한 작업과 모델 계약 유무가 다르면
`WORKFLOW_ACTION_INVALID`다. 작업 종류는 `kodfc.local_workflow`의 실행기 표(`_ACTIONS`)와
local-input 스키마의 `permitted_actions`에 함께 추가한다.

모든 출력은 JSON이다. 상태 요약에는 `error`(실패 시 `{"code", "retryable"}`)와 `result`
(성공 시 비공개 결과 파일 이름과 SHA-256)가 있다. 실패 코드는 원문·경로가 섞이지 않는 고정
값이다: `LOCAL_INPUT_CHANGED`·`LOCAL_INPUT_UNREADABLE`(입력을 되돌린 뒤 재시도 가능),
`LOCAL_INPUT_INVALID`, `LOCAL_INPUT_SOURCE_MISMATCH`, `CPU_CONTRACT_INVALID`,
`CPU_INPUT_INVALID`, `PROFILE_INPUT_REJECTED`(지원하지 않는 형식·한도 초과 등),
`PROFILE_OUTPUT_*`, `PROFILE_REPORT_INVALID`, `LOCAL_PROCESSING_FAILED`(그 밖). `retry`는
`error`를 지운다. `list`는 작업 폴더의 모든 작업 요약을 갱신 순서로 주며 읽을 수 없는 기록은
`WORKFLOW_STATE_INVALID`로 표시한다. `result`는 성공한 작업의 결과 파일을 기록된 지문과
대조한 뒤 출력하며, 다르면 `WORKFLOW_RESULT_INVALID`다. 결과는 비공개 집계이며 공개하거나
카드 검토 상태를 승격하지 않는다.

`run`은 현재 프로세스에서 동기 실행한다. 취소는 실행 전 계획을 취소하거나 실행 중인
결과의 저장을 취소한다. 이미 진행 중인 파일 읽기·계산을 즉시 강제 종료하지 않는다.
프로파일은 기존 한도와 표본 규칙을 사용하며 입력 파일은 최대 64 MiB다.

실패·취소 작업은 `retry`로 다시 계획한 뒤 새로 실행한다. worker 잠금을 확보해야 재시도할
수 있으므로 살아 있는 작업과 중복 실행하지 않는다. 프로세스가 사라진 `running` 상태도
같은 잠금으로 복구한다. 실행은 최대 100회이며, 작업 기록은 이벤트 500개를 넘지 않는다.
새 실행 주기를 열 여유(재시도 4개, 실행 3개)가 없으면 기록을 바꾸지 않고
`WORKFLOW_RETRY_LIMIT`으로 거부하므로 새 계약과 계획을 만든다. 취소·재시도만 반복해도
같은 한도가 적용된다. 자동 재시도·스케줄러는 없다.
잠금은 POSIX `flock`을 사용하며 이번 로컬 검증 환경은 macOS다.

상태는 `planned → running → succeeded/failed`이며 취소 시 `cancel_requested → cancelled`로
전환한다. 상태 출력의 `worker_active`는 `running`·`cancel_requested` 작업의 worker 잠금이
실제로 잡혀 있는지 나타낸다. `false`이면 worker가 사라진 것이므로 `cancel`은 결과 없이 바로
`cancelled`로 종결하고(`worker_lost_cancelled`), `retry`는 다시 계획한다. `status`는 상태 잠금
아래에서 읽으므로 다른 프로세스가 기록을 저장하는 중에도 손상으로 오판하지 않는다.
비공개 `state.json`에는 계약·이력과 결과 지문을 보존한다. 상태 출력에는 경로·원문·
예외 문자열을 넣지 않는다. 실패 원인은 원문 유출을 막기 위해 일반화하며 결과 파일을
사람이 검토하기 전 공개하거나 Fitness Card의 검토 상태를 승격하지 않는다.

## 고정 CPU 모델 계약

`plan`에 `--model-contract /private/path/model-contract.json`을 추가하면
`cpu_baseline` 작업을 계획한다. 입력 계약도 그 작업을 허용해야 한다. 생략하면 프로파일이다.
모델 계약은 `cpu-baseline` 스키마를 따른다. 합성 예제는
`tests/fixtures/local-input/model.synthetic.json`에 있다.

지원 recipe는 `linear_time_trend` 하나다. UTF-8 CSV 두 열의 이름·단위·전체 행 수·학습 행 수를
고정하고 유한 수치, 시점의 엄격한 증가, 중복 열·결측·초과 행을 검사한다. 앞 구간으로
OLS 선형 추세를 학습하고 뒤 구간에서 MAE를 계산한다. 임의 명령·모듈·모델 URL은 받지 않는다.
단위는 선언값이며 실제 의미의 적합성까지 검증하지 않는다. 결과는 CPU 계산 실적이며
PyTorch 실행 gate나 운영 예측 적합성, 전체 데이터 품질 점수를 충족했다는 뜻이 아니다.

```bash
uv run python scripts/poc_workflow_agent.py \
  --repository-root /path/to/catalog-repository \
  --contract /private/path/input-contract.json \
  --model-contract /private/path/model-contract.json \
  --allowed-root /private/path/inputs --job-root /private/path/jobs \
  --allow-local-processing
```

마지막 허용 옵션을 생략하면 계획만 생성한다. CPU 결과에는 입력 지문·버전·모델 계약을 함께
보존한다. 재현은 같은 계약·입력으로 새 계획을 실행하며, 모든 원천·로컬 계약·결과는 Git에서 제외한다.

## 프로파일과 카드 연결

프로파일 결과는 기존 `profile-report` 스키마·표본 설정·입력 지문·재현 명령을 유지한다.
라벨 해시도 익명성을 보장하지 않으므로 공개 여부는 별도로 검토해야 한다. 검토 후 기존
`kodfc card init --profile-report` 흐름에 연결할 수 있다. 보고서는 저장소의
`reports/profiles/<dataset-id>/` 아래에 있어야 한다. 카드 초안은 계속 `draft`이며
`local_profile` 검토 범위만 연결한다. 합성 입력으로 workflow 결과와 기존 카드 연결을 함께 검증했다.

2026-10-14에는 기존 KOSIS 2023~2025년 전국 총인구 36개월 파생 입력의 실제 프로파일을
별도 비공개 preview 카드에 연결했다. [검증 요약](../reports/workflows/2026-10-14-f08-card-verification.json)에
프로파일 스키마·불변식, 카드·카탈로그·저장소 검사와 실제 stdio MCP의 카드 전체 객체 대조를
기록했다. 기존 프로파일을 그대로 재사용해 입력 지문·한도·표본·재현 명령을 보존했으며,
새 수집이나 프로파일·모델 재실행은 하지 않았다. 새 카드와 연결용 프로파일 사본은 Git에서 제외된
`data/inventory/2026-10-14/f08-card-verification/preview/`에만 보관한다.

이 카드는 자동 작성한 `draft/local_profile`이며 사람 검토·게시·권리 승인을 뜻하지 않는다.
이용권리·품질·PyTorch는 `not_assessed`, 재배포·상업 이용은 `unknown`으로 유지한다.
기존 2026-10-09 KOSIS 이용지침 기록은 해당 국내 집계표의 출처 표시·예외 안내에 한정해
연결했다. 이번에 웹에서 재확인하지 않았고 다른 통계나 제3자 자료에 같은 조건을 적용하지 않는다.

## 검증 범위와 이후 작업

합성 fixture로 입력 변경, 권한 누락, symlink·hardlink, 중복 JSON 키, 계약 불일치,
학습/평가 분리, 실패·취소·재시도·worker 복구와 실제 stdio 왕복을 검증한다.
기존에 확보한 KOSIS 2023~2025 전국 총인구 한 시계열은 같은 로컬 흐름으로 재실행한다.
KOSIS 재실행과 합성 검증만으로 원래 F09의 완료 조건을 충족하지는 않는다.
[원래 F09](deferred-work.md)의 KOSIS 밖 대표 태스크에 대한 실제 로컬 실행·평가·실패 사례와
적합성 근거는 미확보이며, 2026-10-15 사용자 요청으로 추후 과제로 전환했다. 이번 작업의
입력 대기 조건으로 두지 않는다. 이후 별도로 재개할 때 이미 확보하고 사용이 허용된 실제
입력의 경로·출처·버전·허용 범위와 목표 태스크를 확인한다. 메타데이터나 합성 자료로
실제 태스크 검증을 대신하지 않는다.

원격 전송·추천·비교·LLM·GPU·자동 다운로드는 후속 범위다.
[기존 MCP 로드맵 조정안](mcp-workflow-roadmap.md) 13절의 정책 변경 묶음은 미채택이며
이번 구현은 그 채택이나 외부 지원사업 acceptance 완료를 뜻하지 않는다.

배포 시에는 입력·작업 경로를 호스트별로 명시하고 전용 폴더의 접근 권한을 유지한다.
로컬 성공은 원격 CI·운영 배포·제공처 권리 승인과 분리해 기록한다.
