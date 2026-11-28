# KODFC 기여 가이드

KODFC에 관심을 가져 주셔서 감사합니다. 이 문서는 처음 기여하는 사람이 **무엇을 기여할 수
있는지, 어떤 순서로 하면 되는지, 어떤 규칙을 지켜야 하는지, PR이 어떻게 검토되는지**를
설명합니다.

프로젝트가 무엇인지는 [README](README.md)와 [프로젝트 소개](docs/project-overview.md), 지금 어떤
일이 필요한지는 [현재 작업](docs/current-work.md)을 먼저 보면 좋습니다. 문서 전체 목차는
[문서 안내](docs/README.md)에 있습니다. 모든 참여자는 [행동강령](CODE_OF_CONDUCT.md)을 따릅니다.

| 절 | 내용 |
|---|---|
| [1. 시작하기 전에](#1-시작하기-전에-알아-둘-것) | 현재 상태, 모든 기여의 전제 |
| [2. 무엇을 기여할 수 있나](#2-무엇을-기여할-수-있나) | 기여 종류, 처음 하기 좋은 일, 먼저 논의할 일 |
| [3. 첫 기여 순서](#3-첫-기여-순서) | 이슈 → 환경 → 브랜치 → 검사 → PR |
| [4. 개발 환경](#4-개발-환경) | 설치, 검사, 개발 중인 MCP 서버 띄우기 |
| [5. 코드 기여](#5-코드-기여) | 구조, 코드·워크벤치·테스트 규칙 |
| [6. 문서 기여](#6-문서-기여) | 문서 위치와 작성 규칙 |
| [7~11. 데이터와 검토](#7-데이터셋-등록) | 카탈로그, Fitness Card, 승인 기록, 프로파일, PyTorch 예제 |
| [12. Pull Request](#12-pull-request) | 커밋, 제출, 검토, AI 도구 사용 |
| [13. 보안 문제와 연락](#13-보안-문제와-연락) | 공개하면 안 되는 것, 연락 채널 상태 |

## 1. 시작하기 전에 알아 둘 것

### 프로젝트의 현재 상태

- KODFC는 **개발 snapshot**입니다. 게시된 릴리스가 없습니다.
- 2026-11-24에 [에이전트 워크벤치 재설계](docs/redesign-2026-11.md)를 채택했습니다. 실시간 제공처
  검색, 적합성 검토, 로컬 분석, Hugging Face 공개가 MCP 도구로 들어왔습니다.
- **가장 도움이 되는 기여는 제공처 커넥터의 실제 호출 확인입니다.** 2026-11-25에 키 없는 호출로
  일부 응답 형식을 확인했지만, 인증키를 쓴 호출은 아직 하지 못했습니다. 본인 키로 써 보고 결과를
  알려 주세요([확인 절차](docs/providers.md#실제-호출-확인-절차)). 잘 동작했다는 보고도 검증
  표를 채우는 데 쓰입니다.
- 저장소는 [PyTorchKR/KoDFC](https://github.com/PyTorchKR/KoDFC)이며 **현재 비공개**입니다.
  이슈와 PR은 접근 권한이 있는 사람만 쓸 수 있고, 공개로 바뀌면 이 문서의 절차를 그대로 씁니다.
- 담당 owner와 비공개 보안 채널은 **아직 지정되지 않았습니다.** 지정되면 이 문서와
  [유지보수·보안 정책](docs/maintenance-security-policy.md)을 함께 갱신합니다.
- 저장소의 카탈로그와 Fitness Card는 모두 자동화 보조 `draft`이고, 사람 검토 콘텐츠가
  부족합니다. 현재 수량은 `uv run kodfc repository audit --repository-root .`로 확인합니다.

### 지켜야 할 다섯 가지

KODFC는 데이터셋을 평가절하하거나 순위를 매기는 프로젝트가 아닙니다. 모든 기여는 아래를
전제로 합니다.

1. **원본과 키를 올리지 않습니다.** 원본 데이터, 승인받은 샘플, 개인정보, API 키, 제한 파생물,
   실제 제공처 응답을 녹화한 파일은 커밋하지 않습니다. 스크린샷과 로그도 마찬가지입니다.
2. **추정하지 않습니다.** 확인하지 못한 라이선스·재배포·상업 이용·접근 조건은 `unknown` 또는
   `null`, 확인하지 않은 품질은 `not_assessed`로 남깁니다.
3. **근거를 붙입니다.** 제공기관의 공식 페이지 같은 1차 출처나 재현 가능한 분석 결과를 연결합니다.
4. **점수를 매기지 않습니다.** 단일 종합 점수, 순위, "좋은/나쁜 데이터셋" 같은 표현 대신 "어떤
   목적에 적합하거나 제한적인지"를 씁니다.
5. **자동화 결과를 사람 검토로 표시하지 않습니다.** 수집기·초안 생성기·LLM이 만든 내용은
   `draft`이며, 사람이 공식 근거와 대조한 뒤에만 승격을 제안할 수 있습니다.

## 2. 무엇을 기여할 수 있나

| 기여 유형 | 필요한 것 | 난이도 | 로드맵 수량 인정 |
|---|---|---|---|
| 제공처 커넥터 실제 호출 확인 | 본인 인증키 | 쉬움 | — |
| 에이전트 호스트 연결 확인과 사용 후기 | Claude Code, Codex 등 | 쉬움 | 기록된 외부 세션이면 인정 가능 |
| 튜토리얼 따라 하기와 피드백 | 로컬 Python 환경 | 쉬움 | 기록된 외부 세션이면 인정 가능 |
| 문서 개선·오류 수정 | 없음 | 쉬움 | — |
| 스킬·도구 설명 개선 | 에이전트 호스트 | 쉬움 | — |
| 카탈로그 `draft` 항목 추가 | 공식 출처 URL | 쉬움 | 사람 대조·승인 후 인정 |
| 새 제공처 커넥터 | 공식 API 문서, 합성 테스트 | 보통 | — |
| 프로파일 형식 확대(Parquet·Excel·JSON) | Python 3.12+, uv | 보통 | — |
| Fitness Card 초안·근거 보강 | 공식 문서 검토 | 보통 | 사람 reviewer·승인 후 인정 |
| 코드·테스트 (검증, CLI, 수집기, 프로파일러) | Python 3.12+, uv | 보통~어려움 | — |
| 로컬 프로파일링 결과 | **해당 데이터의 적법한 이용 권한** | 보통 | 공개 보고서·카드 연결·승인 후 인정 |
| CPU PyTorch 예제 | PyTorch, 합성 fixture | 보통 | 승인된 실행 증거와 함께 인정 |
| 사람 reviewer 참여 | 공식 근거 대조 역량 | 보통 | 검토한 카드가 인정 대상이 됨 |

지금 남은 일은 [현재 작업 0절](docs/current-work.md#0-워크벤치-남은-일-2026-11-24)(워크벤치)과
[7절](docs/current-work.md#7-외부-기여자가-지금-가져갈-수-있는-일-기여-환영)(바로 가져갈 수 있는 일)에
있습니다.

### 처음이라면

코드를 깊이 알지 않아도 되는 일부터 시작하면 좋습니다.

- **써 보고 알려 주기.** [README의 빠른 시작](README.md#빠른-시작)대로 설치해 에이전트에 연결하고,
  막힌 곳과 오류 메시지를 "사용 경험·환경 보고" 이슈로 남깁니다.
- **문서 고치기.** 문서와 실제 명령 출력이 다르면 고칩니다. 수치는 명령으로 다시 확인합니다.
- **한국어 오류 메시지 다듬기.** 사용자에게 보이는 문구가 어색하거나 다음 행동이 불분명한 곳을
  고칩니다(테스트 포함).

### 먼저 논의가 필요한 기여

다음은 구현 PR보다 먼저 **기능 제안** 이슈에서 데이터 이용 조건, 보안 경계, 유지보수 비용을
논의해 주세요.

- 새 MCP 도구, 도구의 인자·결과·오류 코드 변경, 새 권한(capability)
- 스키마 필드 추가·변경 ([스키마 버전 정책](docs/schema-versioning.md))
- 이미지·오디오·비디오 프로파일러, 개인정보 점검 방식 변경
- core 의존성 추가

다음은 [재설계안 6절](docs/redesign-2026-11.md#6-이번-범위에서-하지-않는-것)과 `AGENTS.md`에서
**범위 밖**으로 정했습니다. 범위를 바꾸자는 제안은 이슈로 받지만 구현 PR은 받지 않습니다.

- 원격(HTTP) MCP transport, 서버 안의 LLM 호출, GPU 작업
- 자동 추천·순위·종합 점수
- 임의 경로 접근(도구가 절대경로를 받는 것)
- 워크벤치 기능의 CLI 명령(셸을 쓰는 에이전트가 권한과 공개 확인을 우회할 수 있음)
- 카탈로그 조회 도구에 쓰기·evidence 기능 추가
- 승인 신청 자동화, 화면 스크래핑

## 3. 첫 기여 순서

1. **이슈를 확인하거나 만듭니다.** 작은 오타 수정이 아니라면 먼저 이슈로 무엇을 왜 바꿀지
   적습니다. 아래 템플릿 중 맞는 것을 고릅니다.
2. **개발 환경을 준비합니다.** [4절](#4-개발-환경)대로 `uv sync --all-groups` 후 검사가 통과하는지
   먼저 확인합니다.
3. **브랜치를 만듭니다.** `feature/<짧은-설명>`, `fix/<짧은-설명>`, `docs/<짧은-설명>`처럼 바꾸는
   내용이 드러나게 짓습니다.
4. **작게 커밋하고 검사합니다.** 커밋 하나에는 한 가지 변경만 담고, 커밋마다 네 가지 검사가
   통과하게 합니다([12절](#12-pull-request)).
5. **PR을 엽니다.** PR 템플릿을 채우고, 바꾼 데이터 파일의 검증 결과를 적습니다.

| 이슈 템플릿 | 이럴 때 |
|---|---|
| 버그 신고 | CLI·MCP 도구·문서가 기대와 다르게 동작함 |
| 제공처 커넥터 제안·확인 결과 | 새 제공처 제안, 커넥터 응답이 실제와 다름, 실제 호출 확인 결과(정상 포함) |
| 사용 경험·환경 보고 | 설치·연결·튜토리얼을 해 본 결과, 미검증 환경(Windows 등)에서의 동작 |
| 데이터셋 등록 제안 | 카탈로그나 Fitness Card에 넣을 데이터셋 |
| 기능 제안 | 새 기능, 도구·스키마 변경, 범위 조정 제안 |

## 4. 개발 환경

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)를 사용합니다. 목표 tested matrix는 CPython
3.12·3.13 × Linux·macOS이며, 그 밖의 환경은 미검증입니다.

```bash
uv sync --all-groups
```

PR을 내기 전에 네 가지 검사를 모두 통과해야 합니다. 전체 테스트는 1~2분 걸립니다.

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

한 파일이나 한 테스트만 돌릴 때는 `uv run pytest tests/test_fit.py -k license`처럼 씁니다.
CI는 추가로 branch coverage 80% 이상을 요구합니다(`--cov=kodfc --cov-branch --cov-fail-under=80`).

데이터 파일(`catalog/`, `cards/`, `acceptance/`, `evidence/`)을 바꿨다면 저장소 검사도 실행합니다.

```bash
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .
```

`pyproject.toml`의 의존성을 바꿨다면 `uv.lock`도 갱신하고 `uv lock --check`로 확인합니다.

### 개발 중인 MCP 서버 띄워 보기

고친 코드를 에이전트에서 확인하려면 저장소의 환경으로 서버를 띄웁니다. 작업공간은 평소 쓰는
것과 분리합니다.

```bash
claude mcp add kodfc-dev -- uv run --directory /path/to/KoDFC kodfc-mcp \
  --workspace /tmp/kodfc-dev-workspace \
  --enable network
```

저장소의 `.venv`는 `src/`를 직접 읽으므로, 코드를 고치는 동안 이 서버는 편집 중인 코드를
그대로 실행합니다. 평소에 쓰는 서버는 `uv tool install ".[hf]"`로 따로 설치한 `kodfc-mcp`를
쓰세요([재설계안 운영 메모](docs/redesign-2026-11.md#51-2026-11-24-mcp-구조-재점검)).

### 테스트에서 제공처 흉내 내기

테스트는 실제 제공처를 부르지 않습니다. `tests/conftest.py`가 기본 HTTP opener를 막아, 실제
호출이 일어나면 그 테스트가 바로 실패합니다. 커넥터와 워크벤치 테스트는
`tests/provider_fakes.py`의 가짜 opener에 합성 응답을 넣어 씁니다.

## 5. 코드 기여

### 구조 한눈에 보기

| 위치 | 내용 |
|---|---|
| `src/kodfc/providers/` | 제공처 커넥터. 추가 방법은 [제공처 커넥터 안내](docs/providers.md#3-새-제공처-커넥터-추가) |
| `src/kodfc/secrets.py`, `http.py` | 인증키 보관, 허용 호스트만 호출하는 HTTP 클라이언트 |
| `src/kodfc/workspace.py`, `analysis.py`, `jobs.py` | 작업공간 경로 경계, 프로파일·미리보기, 오래 걸리는 작업 |
| `src/kodfc/fit.py`, `publish.py` | 문제별 적합성 대조, 공개 전 점검과 업로드 |
| `src/kodfc/workbench.py`, `mcp_workbench.py` | 서비스와 MCP 도구 등록. 도구는 얇게, 검사는 서비스에 |
| `src/kodfc/mcp_server.py`, `repository.py`, `inventory_index.py` | 카탈로그 조회 MCP와 백엔드 |
| `src/kodfc/validation.py`, `profilers/`, `collectors/` | 스키마·의미 검증, 로컬 프로파일러, 오프라인 수집 |
| `src/kodfc/program/` | 지원사업 gate의 수락·증거·릴리스 검증 |
| `skills/kodfc/` | 에이전트 스킬. 도구 계약이 바뀌면 함께 고칩니다 |
| `schemas/`, `catalog/`, `cards/` | 스키마와 카탈로그·Fitness Card 데이터 |
| `tests/` | 테스트. `repository_root` fixture가 임시 저장소를 만듭니다 |

더 자세한 설명은 [CLAUDE.md](CLAUDE.md)의 Architecture 절과
[재설계안](docs/redesign-2026-11.md)에 있습니다.

### 코드 규칙

- **언어:** 사용자에게 보이는 CLI 출력·오류·문서는 한국어, 코드 식별자·스키마 필드·명령 이름·
  공개 API는 영어입니다.
- **오류 처리:** 사용자 메시지로 바꿀 예외는 `KODFCError`만 씁니다(종료 코드 2). argparse 오류
  메시지는 사용자 입력이나 절대경로를 다시 출력하지 않으며, 새 parser 오류는
  `cli_parser.KoreanArgumentParser`의 허용 목록에 추가해야 합니다.
- **CLI 시작 속도:** handler는 구현 모듈을 함수 안에서 import합니다.
- **공개 API:** `kodfc/__init__.py`에 새 이름을 추가하려면 `TYPE_CHECKING` import, `__all__`,
  `_LAZY_EXPORTS` 세 곳을 고치고 `tests/test_public_api_surface.py`의 snapshot을 갱신합니다.
- **파일 접근:** 저장소 콘텐츠는 `Path.read_text` 대신 `repository.py`·`secure_io.py`의
  no-follow helper로 읽습니다.
- **중복 구현 금지:** JSONL은 `json_safety.iter_jsonl_lines`(`str.splitlines()` 금지), 사람·자동화
  식별자는 `identities.py`, URL은 `urls.py`, 시각은 `timestamps.py`, 로드맵 수치는
  `roadmap_plan.py`, 버전은 `kodfc.__version__`을 씁니다.
- **네트워크·쓰기 금지:** 검증기·카탈로그 서비스·읽기 전용 카탈로그 MCP 도구는 네트워크에
  접속하지 않고, 검증 대상 저장소 트리에 쓰지 않습니다. 네트워크 호출은 워크벤치만
  `http.HttpClient`로 하며, 쓰기는 작업공간 안에서만 합니다.
- **MCP 범위:** 카탈로그 도구 6개에 프로파일링, evidence, 쓰기 기능을 추가하지 않습니다. 부수
  효과가 있는 기능은 워크벤치 도구에 둡니다.
- **선택 의존성:** `torch`는 core 의존성에 넣지 않습니다.
- **릴리스 도구:** `src/kodfc/release_artifacts.py`는 표준 라이브러리만 쓰고 `kodfc`를 import하지
  않습니다.

### 워크벤치·커넥터 규칙

- MCP 도구는 절대경로와 인증키를 받지 않습니다. 새 도구 인자가 파일을 가리키면
  `Workspace.resolve()`를 거치게 합니다.
- 네트워크 호출·내려받기·업로드는 `Workbench._require()`의 권한 검사를 지나야 합니다. 도구
  annotation이나 스킬 문구를 접근 제어로 쓰지 않습니다.
- 키가 응답·오류·manifest·로그에 들어가지 않는지 테스트로 확인합니다.
- 새 오류 코드에는 `_NEXT_ACTIONS` 안내를 함께 넣습니다. 빠지면 `tests/test_error_contract.py`가
  실패합니다.
- 이용조건을 추정하는 코드를 넣지 않습니다. `fit.classify_license`에 라이선스를 더할 때는 그
  라이선스의 공식 조건을 PR에 적습니다.
- 적합성 결과에 종합 점수·순위를 넣지 않습니다.
- 도구 계약이 바뀌면 `skills/kodfc/SKILL.md`와 `skills/kodfc/references/`를 같은 PR에서 고칩니다.

### 테스트 규칙

- 공개 동작을 바꾸면 테스트를 추가합니다.
- 테스트는 실제 제공처를 부르지 않습니다. 커넥터 테스트는 합성 응답만 씁니다(4절).
- fixture는 직접 만든 합성 데이터만 씁니다. adapter fixture 파일명에는 `.synthetic.`을 넣습니다.
- 서비스·CLI·MCP 테스트는 실제 저장소 대신 `repository_root` fixture를 씁니다.
- 실제 저장소를 읽는 테스트는 **현재 수량을 고정하지 않고 불변식만** 검사합니다.
- PyTorch 테스트는 `tests/pytorch/`에 두며 `torch`가 없으면 skip됩니다.

```bash
uv sync --all-groups --extra pytorch
uv run --extra pytorch pytest tests/pytorch
```

### 스키마를 바꿀 때

스키마 변경은 fixture, 테스트, [스키마 문서](docs/schema-v0.1.md), 호환성 기록을 **같은 PR**에서
함께 고칩니다. 게시한 버전 파일은 고정이므로, 호환되지 않는 변경은 새 버전 파일로 냅니다
([스키마 버전 정책](docs/schema-versioning.md)). 기존 스키마는 임의 필드를 받지 않으므로, 필드
추가는 먼저 이슈에서 논의합니다.

### 성능

검증 경로의 성능을 바꾸면 같은 머신에서 변경 전후로 벤치마크를 실행하고 결과 JSON의 중앙값과
처리량을 PR에 적습니다.

```bash
uv run python benchmarks/benchmark_validation.py
```

`--catalog-size`, `--card-count`, `--rounds`로 입력 크기와 반복 횟수를 바꿀 수 있습니다.

## 6. 문서 기여

### 어디에 쓰나

| 독자 | 위치 |
|---|---|
| 처음 보는 사람, 사용자 | `README.md`, `docs/` (목차는 `docs/README.md`) |
| 에이전트(스킬로 읽음) | `skills/kodfc/SKILL.md`, `skills/kodfc/references/` |
| 기여자 | `CONTRIBUTING.md`, `docs/current-work.md` |
| AI 코딩 에이전트 | `AGENTS.md`(규칙의 기준), `CLAUDE.md`(명령과 구조) |
| 사용자에게 보이는 변경 | `CHANGELOG.md` |

### 작성 규칙

- 사용자 문서는 한국어 합니다체로 씁니다. 스킬 문서는 에이전트가 읽으므로 짧은 해라체로 씁니다.
- 명령, 코드 식별자, 필드 이름, 오류 코드는 영어 그대로 백틱으로 감쌉니다.
- 날짜는 `2026-11-26`처럼 절대 날짜로 씁니다. "최근", "지금" 대신 기준일을 적습니다.
- 수치는 명령 결과로 확인하고 기준일과 함께 적습니다.
- 확인하지 않은 것을 단정하지 않습니다. 실제로 실행해 확인한 것과 문서로만 확인한 것을 나눠
  적습니다.
- 링크는 저장소 상대경로로 겁니다. 절 링크(`#3-…`)가 걸린 제목을 바꾸면 링크도 고칩니다.
- 새 문서를 더하면 [문서 안내](docs/README.md)에 넣습니다. 지난 작업 기록은 지우지 않고 기록
  절로 옮깁니다.
- 공식 페이지의 소개문을 길게 옮기지 않고 자체 문장으로 요약합니다
  ([권리 검토](docs/dataset-rights-review.md)).
- 예시 값은 합성으로 만듭니다. 실제 키, 개인정보, 원문 데이터를 예시에 쓰지 않습니다.

## 7. 데이터셋 등록

1. **데이터셋 등록 제안** 이슈를 작성합니다.
2. `catalog/datasets.jsonl`에 스키마를 만족하는 항목을 추가합니다. `status`는 `draft`로 둡니다.
3. 제공기관의 공식 데이터셋 페이지와 문서를 `provenance.source_urls`에 기록합니다.
4. 확인하지 못한 이용 조건은 `unknown`으로 둡니다. 공식 페이지의 소개문·이미지를 그대로 복사하지
   말고 자체 작성한 짧은 사실 설명을 씁니다([권리 검토](docs/dataset-rights-review.md)).
5. 검사합니다.

```bash
uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc repository status --repository-root .
```

`dataset_id`는 소문자 영문, 숫자, `.`, `_`, `-`만 쓰며 한 번 정하면 바꾸지 않습니다. 데이터셋
이름이 바뀌어도 기존 ID를 다른 데이터셋에 재사용하지 않습니다.

제공처 메타데이터 파일을 반복해서 정규화하려면 [수집 가이드](docs/collection-guide.md)를 따릅니다.
수집 결과는 기존 카탈로그에 바로 덮어쓰지 않고, 출력 JSONL을 검토한 뒤 별도 PR로 제출합니다.

```bash
uv run kodfc catalog collect metadata.json \
  --config mapping.yaml \
  --collected-at YYYY-MM-DD \
  --existing-catalog catalog/datasets.jsonl \
  --output collected.jsonl
```

## 8. Fitness Card 작성

1. `tests/fixtures/card-valid.yaml`과 [스키마 문서](docs/schema-v0.1.md)를 참고합니다.
2. 카탈로그 값으로 `metadata` 수준 초안을 만듭니다.

   ```bash
   uv run kodfc card init --repository-root . --dataset-id <dataset-id> --reviewer <contributor-id>
   ```

3. 카드를 `cards/<source>/<dataset-id>.yaml`에 두고, 카탈로그 항목에
   `card_path: cards/<source>/<dataset-id>.yaml`을 연결합니다. 연결되지 않은 카드가 있으면
   `repository status`가 실패합니다.
4. 실제로 확인한 범위와 근거를 `review.level`, `review.evidence`에 적습니다. 확인하지 않은 품질은
   단정하지 말고 `not_assessed`나 한계로 기록합니다.
5. 검사합니다.

   ```bash
   uv run kodfc card validate cards/<source>/<dataset-id>.yaml
   uv run kodfc repository status --repository-root .
   ```

`card init` 초안은 카탈로그 값을 옮긴 것뿐입니다. 자동 생성 초안을 사람 검토 없이 `published`로
바꾸거나 문서·품질·PyTorch 검증을 주장하면 안 됩니다.

## 9. 상태 승격과 acceptance record

로드맵 수량으로 인정받으려면 상태 승격과 승인 기록이 **같은 PR**에 있어야 합니다.

| 대상 | 승격 | 조건 |
|---|---|---|
| 카탈로그 | `draft` → `indexed`/`reviewed` | 사람이 공식 1차 출처를 대조하고 `last_verified_at`과 승격 근거를 기록 |
| 카드 | `draft` → `in_review` | 사람 reviewer가 공식 근거와 한계 대조를 시작 |
| 카드 | `in_review` → `published` | card review owner가 증거·미확인 상태·표현을 승인 |

승격하는 PR은 `acceptance/records.jsonl`에 scope별 record를 추가합니다. 카탈로그 record에는 공식
URL·확인일·사람 reviewer를, 카드 record에는 카드에 실제로 적힌 사람 reviewer·검토일을 **현재 값과
똑같이** 적고, `provenance`에 책임 owner, 승인 시각, 해당 PR URL을 적습니다.

```bash
uv run kodfc schema show acceptance-record
uv run kodfc repository audit --repository-root .
```

- `codex-assisted-draft`, `claude`, `github-actions`, `ci` 같은 자동화 식별자는 reviewer·owner로
  인정되지 않습니다.
- 상태값만 바꾼 항목, 중복 record, 현재 값과 다른 record는 audit에서 제외됩니다.
- acceptance record와 `evidence/program/` ledger는 **사람이 PR에서 검토하는 선언**입니다. gate를
  통과시키려고 생성하거나, 로컬 로그·예시 URL·합성 값으로 채우지 마세요.

자세한 규칙은 [acceptance audit](docs/acceptance-audit.md)와
[program evidence](docs/program-evidence.md)를 봅니다.

## 10. 로컬 프로파일링 결과

프로파일링은 **해당 데이터를 적법하게 이용할 권한이 있는 로컬 환경**에서만 실행합니다. 로컬에서
실행한다는 사실만으로 이용 허가가 생기지 않습니다. 공개 보고서는 라벨 값과 열 이름을 해시로
바꾸는 기본 설정을 유지합니다.

```bash
uv run kodfc profile <relative-input> \
  --allowed-root <approved-local-root> \
  --dataset-id <dataset-id> \
  --output-format json \
  --output /tmp/profile-report.json
uv run kodfc schema show profile-report
```

- PR에는 입력 데이터가 아니라 입력 범위, 접근 권한, `input_fingerprint`, 샘플링 설정, 실행 환경,
  재현 명령을 적습니다.
- `--dataset-id`는 카탈로그 ID와 정확히 같아야 하고, 생성된 `execution_environment`를 고치지
  않습니다.
- 수량으로 인정받을 보고서는 `reports/profiles/<dataset-id>/`에 두고, 카드의 `review.evidence`에서
  저장소 상대경로로 연결하며 `review.level`을 `local_profile` 또는 `baseline`으로 적습니다.
- 집계 보고서도 공개 가능 여부를 따로 검토해야 합니다. 해시 치환이 익명성이나 공개 권한을
  보장하지 않습니다.

자세한 내용은 [프로파일링 가이드](docs/profiling-guide.md)를 봅니다.

## 11. PyTorch 예제

CPU `Dataset`·`DataLoader` 예제는 `examples/pytorch/<dataset-id>/`에 두고 카드의
`pytorch.artifacts`에서 저장소 상대경로로 연결합니다. 저장소 테스트는 합성 또는 재배포 가능한
fixture로 한 batch의 shape, dtype, label mapping을 검증합니다. 실제 데이터 실행은 승인된 로컬
환경에서 하고, Python·PyTorch·장치·명령·결과를 실행 record에 남깁니다. 합성 fixture 통과는 실제
데이터 실행으로 인정되지 않습니다.

## 12. Pull Request

### 커밋과 PR 제목

[Conventional Commits](https://www.conventionalcommits.org/ko/v1.0.0/) 접두어를 씁니다.

| 접두어 | 쓰는 때 | 예 |
|---|---|---|
| `feat` | 새 기능 | `feat(providers): add Seoul open data connector` |
| `fix` | 버그 수정 | `fix(kosis): handle tables without classification levels` |
| `docs` | 문서만 | `docs: explain data root preview flag` |
| `refactor` | 동작이 같은 구조 변경 | `refactor: split catalog tool registration` |
| `test` | 테스트만 | `test(fit): cover KOGL type 3` |
| `chore` | 빌드·설정·의존성 | `chore: bump huggingface_hub` |

CI 설정만 바꾸면 `ci`, 성능 개선이면 `perf`도 씁니다. 범위(`(providers)` 등)는 선택입니다.
제목은 영어 명령형으로 짧게 쓰고, 본문에 무엇을 왜 바꿨는지 적습니다. 한 커밋에는 한 가지
변경을 담고, 커밋마다 네 가지 검사(ruff check, ruff format, mypy, pytest)가 통과하게 합니다.
PR 제목도 같은 접두어로 시작합니다.

### 제출

- 하나의 PR에는 하나의 논리적 변경만 담습니다.
- PR 템플릿의 체크리스트를 채우고, 바꾼 카탈로그·카드의 검증 결과를 적습니다.
- 사용자에게 보이는 변경은 [CHANGELOG.md](CHANGELOG.md)의 개발 중 버전 아래, 날짜와 주제로 묶은
  절에 한 줄씩 남깁니다. 고친 문제는 "…하던 문제"처럼 증상을 함께 적습니다.

### 검토

maintainer는 다음을 봅니다.

| 관점 | 확인하는 것 |
|---|---|
| 사실 | 주장이 공식 출처나 재현 가능한 분석과 일치하는가 |
| 출처 품질 | 1차 출처인가, 확인일이 있는가 |
| 표현 | 중립적인가, 점수·순위·단정이 없는가 |
| 재현성 | 명령·환경·지문으로 다시 확인할 수 있는가 |
| 데이터 이용 조건 | 원본·제한 데이터가 없는가, 권리를 추정하지 않았는가 |
| 보안 경계 | 키·경로·권한 검사를 우회하는 길이 생기지 않았는가 |
| 코드 | 네 가지 검사와 테스트를 통과하는가, 위 코드 규칙을 지켰는가 |

추가 근거나 표현 수정을 요청할 수 있습니다. 승인 record가 있는 PR은 병합하는 maintainer가 출처,
reviewer, owner, PR URL이 실제 검토와 일치하는지 최종 확인합니다. owner가 정해지지 않아 검토
응답 시간은 아직 약속하지 않습니다.

### LLM·AI 도구를 쓴 기여

AI 도구로 코드나 초안을 만들어도 됩니다. 다만 다음을 지켜 주세요.

- 제출 전에 사람이 내용과 근거를 확인합니다.
- 자동화 도구 이름을 사람 reviewer나 owner로 적지 않습니다.
- 제한 데이터나 원문을 외부 LLM에 보내지 않습니다.
- AI 코딩 에이전트(Claude Code, Codex 등)로 작업하면 에이전트가 저장소의 `AGENTS.md`를 규칙으로
  읽습니다. `CLAUDE.md`는 명령과 구조를 더합니다. 이 가이드와 규칙이 같으며, 어긋나면
  `AGENTS.md`를 기준으로 하고 이슈로 알려 주세요.

### 릴리스 관련 변경

[릴리스 체크리스트](docs/release-checklist.md)의 같은 commit 검증과 아티팩트 checksum·내용 검사를
포함해야 합니다.

## 13. 보안 문제와 연락

취약점 세부 정보, secret, 개인정보, 제한 데이터는 **공개 이슈에 올리지 마세요.** 비공개 보안
채널은 아직 지정되지 않았으며, 지정되기 전에는 민감한 재현 자료를 프로젝트에 보내지 않아야
합니다. 무엇을 보안 문제로 보는지와 현재 상태는 [SECURITY.md](SECURITY.md)를 봅니다.

일반 질문과 제안은 [저장소 이슈](https://github.com/PyTorchKR/KoDFC/issues)로 받습니다(저장소가
비공개인 동안은 접근 권한이 있는 사람만 쓸 수 있습니다). 그 밖의 연락 채널이 정해지면
[유지보수·보안 정책](docs/maintenance-security-policy.md)과 이 절을 함께 갱신합니다.
