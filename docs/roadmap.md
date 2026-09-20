# KODFC v0.1 개발 목표와 로드맵

> 2026-09-16 재설계 검토: 주기적 변경 확인·다운로드·분석·메타데이터 갱신과
> 문제별 Fitness 분석과 에이전트용 MCP·스킬을 포함한 [제품 로드맵 조정안](mcp-workflow-roadmap.md)을
> 별도로 작성했습니다. 아래는 기존 지원사업의 범위·일정·수락 기준입니다. 조정안에서
> 실행형 MCP를 핵심으로 올리려면 정책·스키마·CI와 수락 기준을 함께 전환해야 하며,
> 새 제안 기능이 현재 구현되었거나 기존 gate가 수락되었다는 의미는 아닙니다.

KODFC는 2026년 7월 1일부터 11월 30일까지 한국 공공 AI 데이터셋을 실제 프로젝트에
사용하기 전에 필요한 접근 조건, 근거, 검토 범위와 재현 가능한 로컬 분석 결과를 제공하는
`v0.1.0`을 완성합니다.

지원기간의 결과물은 데이터셋 순위나 자동 추천 서비스가 아닙니다. 공식 출처가 연결된
카탈로그, 사람이 검토한 Fitness Card, 텍스트·표 형식의 안전한 로컬 프로파일링과 CPU
PyTorch 로딩 검증을 함께 제공하는 공개 검토 기반입니다.

## v0.1 성공 기준

`v0.1.0`은 다음 핵심 결과가 모두 수락될 때 완료됩니다.

| 결과 | 릴리스 최소 기준 | 11월 목표 범위 | 수락 증거 |
|---|---:|---:|---|
| 공개 대상 카탈로그 | 100건 | 100~150건 | 스키마·의미 검증, 공식 출처, 확인일, `indexed` 또는 `reviewed` 상태 |
| 공개 Fitness Card | 12건 | 12~20건 | `published`, 사람 reviewer, 근거·한계·검토 범위 |
| 실제 로컬 분석 카드 | 3건 | 3~5건 | `review.level`이 `local_profile` 또는 `baseline`, `local_profile` 근거와 검증된 공개 보고서 |
| CPU PyTorch 예제 | 2건 | 2~3건 | `Dataset`·`DataLoader`, CPU smoke test, 카드의 `loader_verified` 기록 |
| 공식 제공처 adapter | 1개 | 1~2개 | 공식 형식의 고정 fixture, 결정적 정규화와 오류 테스트 |
| MCP 실험판 | 1개 | 1개 | 로컬 stdio 읽기 전용 6개 조회 기능과 프로토콜 회귀 테스트 |
| 외부 검증과 공개 | 2회·1 release | 2회·1 release | 사용자/커뮤니티 검증 2회, `v0.1.0` tag, 배포물과 유지보수 정책 |

수량보다 근거와 검토 품질을 우선합니다. 수량을 충족해도 사람 검토, 실제 분석 또는 재현
증거가 빠지면 해당 gate는 수락하지 않습니다.

## 상태와 수량 해석

- **핵심 gate**는 `v0.1.0` 공개에 반드시 필요합니다.
- **확장 목표**는 선행 월의 핵심 gate가 수락되고 다음 gate에 위험이 없을 때만 추진하며
  핵심 gate를 대신하지 않습니다.
- 월별 수량은 누적 최소값입니다. 한 번 달성한 최소값은 이후 gate에서 감소할 수 없습니다.
- gate는 코드가 존재하는 것만으로 완료되지 않습니다. 담당 역할, 검증 날짜, commit SHA와
  재현 가능한 증거를 `docs/roadmap-status.md`에 기록해야 **수락**됩니다.
- 상태는 `계획`, `진행 중`, `차단`, `수락`을 사용합니다. 로컬 구현과 원격 acceptance는
  별도로 기록합니다.

카탈로그 목표 수량에는 다음 조건을 모두 충족한 항목만 포함합니다.

- 카탈로그 스키마와 저장소 의미 검증을 통과합니다.
- 공식 1차 출처 URL과 `provenance.last_verified_at`을 기록합니다.
- 출처·taxonomy·카드 연결에 무결성 문제가 없습니다.
- 불명확한 접근·라이선스 조건은 `unknown` 또는 `null`로 유지합니다.
- `status`가 `indexed` 또는 `reviewed`입니다. `draft`는 현황에는 표시하지만 목표 수량에는
  포함하지 않습니다.
- catalog owner가 공식 출처와 확인 날짜를 대조하고 승격 근거를 acceptance record에
  기록합니다. adapter 출력 상태만으로는 목표 수량에 포함하지 않습니다.

Fitness Card 목표 수량에는 다음 조건을 모두 충족한 카드만 포함합니다.

- 카드 스키마와 저장소 연결 검증을 통과합니다.
- 자동화 작성자 외 실제 사람 reviewer의 식별자와 검토 날짜를 기록합니다.
- 검토 범위, 공식 근거, 한계와 미확인 항목을 기록합니다.
- 8~10월 중간 gate에서는 `in_review` 또는 `published`, 최종 릴리스에서는 `published`입니다.

`codex-assisted-draft`처럼 자동화 도구만 reviewer로 기록된 `draft`는 초안 수량으로는
보고할 수 있지만 사람 검토 목표에는 포함하지 않습니다.

8월 gate부터는 `repository status`의 구조 수치와 별도로
`kodfc repository audit --repository-root .`가 목표 인정 항목 ID와 수량을 결정적으로
읽기 전용 집계해야 합니다. 출력에는 인정·제외 ID, 제외 사유와 카테고리별 수량이 포함됩니다.
자동 집계 결과는 담당 owner가 공식 근거와 실제 사람 reviewer 기록을 대조해 승인하며,
명령 출력과 승인 기록을 함께 보존합니다.

월별 gate와 최종 공개 판정은 `kodfc evidence readiness --repository-root .`로 다시
교차 검증합니다. monthly manifest의 수량만 신뢰하지 않고 인정 ID snapshot과 현재
`repository audit` SHA-256, 실행 증거 교집합, adapter·외부 session ledger, 같은 commit의
Linux/macOS x Python 3.12/3.13 원격 CI matrix를 대조합니다. 선행 월 하나가 준비되지 않으면
후속 gate도 수락하지 않으며 11월에는 같은 commit의 release publication record를 추가로
요구합니다. 고정 evidence가 없으면 0건이고 로컬 로그나 합성 fixture로 대신하지 않습니다.
한 월의 자동화 종료 코드가 필요하면 `--month YYYY-MM`을 지정합니다. 옵션을 생략한 기존
명령은 계속 11월 최종 `v0.1` readiness를 판정합니다.

## 책임 역할

한 사람이 여러 역할을 맡을 수 있습니다. 실제 담당자의 GitHub ID 또는 이름은 작업을
시작할 때 `docs/roadmap-status.md`에 기록합니다.

| 역할 | 책임 |
|---|---|
| release owner | 일정, 원격 CI, 패키지, 최종 감사와 공개 릴리스 |
| catalog owner | 카탈로그와 taxonomy, 공식 출처 대조 |
| provider adapter owner | 공식 제공처 오프라인 adapter, 고정 fixture와 adapter 승인 record |
| card review owner | 사람 reviewer 배정, 카드 근거와 출판 상태 |
| profiling owner | 로컬 프로파일러, 공개 profile report와 연결 검증 |
| pytorch owner | CPU `Dataset`·`DataLoader` 예제와 실행 테스트 |
| MCP owner | 읽기 전용 범위와 프로토콜 회귀 테스트 |
| community owner | 사용자 테스트, 리뷰 세션과 기여 절차 |

owner는 모든 작업을 직접 수행하는 사람이 아니라 gate의 증거와 미해결 항목을 끝까지
확인하는 책임자입니다.

## v0.1 지원 범위

지원기간의 핵심 개발 범위는 다음과 같습니다.

- 공식 출처와 확인 날짜가 있는 메타데이터 카탈로그
- 사람이 검토하고 근거와 한계를 기록한 Fitness Card
- 사용자가 이미 확보한 공식 JSON·CSV 메타데이터를 처리하는 오프라인 제공처 adapter
- JSONL·CSV·TSV·TXT용 로컬 읽기 전용 프로파일러
- 결정적 샘플링, 정확 중복 신호, 파일·레코드·누락·라벨·열 통계
- JSON·YAML·한국어 Markdown profile report
- 명시적인 `allowed_root`와 원본·라벨 값·열 이름 보호
- CPU에서 검증하는 PyTorch `Dataset`·`DataLoader` 예제
- 검증·검색 CLI, Repository API와 저장소 단위 무결성 검사
- 로컬 stdio 기반 읽기 전용 MCP 검색·조회 실험판
- 작성·검토·기여·데이터 이용·유지보수 문서와 자동화 테스트

공식 제공처 adapter는 라이브 수집기가 아닙니다. 제공처가 배포하거나 문서화한 메타데이터
파일 또는 응답 형식을 고정 fixture로 보존하고, 네트워크·로그인·API 키 없이 정규화 과정을
재현할 수 있어야 합니다.

PyTorch는 예제와 전용 테스트 환경의 선택 의존성으로 유지합니다. 기본 카탈로그·검증 CLI,
로컬 프로파일러와 MCP 설치가 `torch`를 요구하거나 불러오지 않아야 합니다.

최소 설치 버전은 Python 3.12입니다. `v0.1`의 원격 tested matrix는 CPython 3.12·3.13과
Linux·macOS이며, 각 조합의 CI 증거를 남깁니다. 그보다 높은 Python 버전과 Windows는 설치
가능성을 보장하지 않는 미검증 범위이며, 지원을 선언하기 전에 같은 gate를 추가합니다.

다음 원칙은 버전과 관계없이 유지합니다.

- 원본 데이터, 승인받은 샘플, 개인정보와 제한된 파생 데이터를 커밋하지 않습니다.
- 불명확한 라이선스, 재배포, 상업 이용과 접근 조건을 추정하지 않습니다.
- 제한 데이터를 외부 LLM API로 보내지 않습니다.
- 단일 종합 품질 점수나 데이터셋 순위를 제공하지 않습니다.

## 증거 보존 규칙

모든 gate에는 다음 증거를 남깁니다.

- 검증 대상 commit SHA, 날짜와 작업 트리 상태
- 책임 owner
- 실행한 명령과 결과
- CI, 릴리스, 리뷰 기록의 URL 또는 저장소 상대경로
- 실패하거나 생략한 항목과 후속 조치

첫 실제 분석을 수락하기 전에 `profile-report` 스키마와 생성기에 `execution_environment`를
추가하고, 저장소 기여용 선택 필드로 `dataset_id`를 연결할 수 있게 합니다. 스키마 변경은
fixtures, tests, 문서와 compatibility note를 함께 갱신합니다. 이 변경 전의 실제 보고서는
도구 검증 자료로는 사용할 수 있지만 로드맵 수량에는 포함하지 않습니다. 저장소에 기여하는
보고서는 `dataset_id`를 반드시 기록합니다.

공개 가능한 profile report는 `reports/profiles/<dataset-id>/` 아래에 저장하고
`profile-report` 스키마로 검증합니다. 보고서에는 원본 레코드를 넣지 않고 입력 지문, 상대
입력 범위, 적용 제한, 결정적 샘플링 조건, 도구·Python·플랫폼 버전과 재현 명령을 보존합니다.
카드는 해당 보고서를 `local_profile` 근거로 연결해야 합니다.

acceptance audit는 보고서 링크가 저장소 내부의 안전한 상대경로인지, 파일이 존재하고
schema-valid인지, symlink나 경로 이탈이 없는지, 보고서의 `dataset_id`가 카드와 일치하는지
확인합니다. 같은 보고서를 여러 카드 수량에 중복 산정하지 않습니다.

PyTorch 예제는 `examples/pytorch/<dataset-id>/` 아래에 두고 연결된 카드의
`pytorch.artifacts`에서 참조합니다. 저장소 테스트에는 합성 또는 재배포 가능한 fixture만
사용합니다. acceptance audit는 artifact가 저장소 안의 안전한 상대경로이고 실제 존재하는지
확인하며 절대경로와 경로 이탈을 거부합니다.

## 운영 가정과 위험 관리

- 8~9월 수량 gate는 주당 공개 대상 카탈로그 8~12건과 사람 검토 카드 1~2건의 처리량,
  최소 한 명의 catalog owner와 별도 사람 reviewer가 있다는 가정에 기반합니다.
- 2026년 8월 첫째 주까지 owner와 주간 review 시간을 지정하지 못하면 gate 상태를
  `진행 중`으로 유지하고 일정 위험을 기록하며 확장 목표를 중단합니다. 수락 기준을 조용히
  낮추지 않습니다.
- 9월 실제 분석 후보와 공개 대체 후보는 8월 gate에서 이용 조건과 로컬 접근 가능성을
  확인합니다. 승인 지연 시 제한 데이터를 우회하지 않고 대체 후보로 전환합니다.
- remote가 없어도 로컬 개발은 계속할 수 있지만 7월 gate와 안정 릴리스는 원격 CI 증거가
  생길 때까지 수락하지 않습니다.
- 제공처 형식 변경은 고정 fixture와 source audit로 탐지하며, 라이브 scraping으로 우회하지
  않습니다.

## 7월 gate — 기반과 로컬 검증

**주요 책임 owner:** release owner, catalog owner, MCP owner

위 세 역할은 7월 산출물의 주요 책임자입니다. program 전체의 책임 공백을 초기에 드러내기
위해 monthly manifest에는 책임 역할 표의 여덟 역할을 모두 기록하며, 같은 사람이 여러 역할을
맡을 수 있습니다.

### 핵심 산출물

- Python 3.12 패키지, uv lockfile과 GitHub Actions workflow
- 카탈로그·Fitness Card·profile report 스키마 v0.1
- 검증·검색 CLI, Repository API와 자동화 테스트
- taxonomy, 기여 가이드, 데이터 이용 정책과 재현 예제
- 로컬 stdio 읽기 전용 MCP와 프로토콜 테스트

### 수락 기준

- Ruff lint·format, strict mypy와 전체 pytest가 통과합니다.
- branch coverage 80% 이상을 유지합니다.
- 실제 카탈로그와 카드의 `repository status`가 통과합니다.
- wheel·sdist 빌드와 새 환경 설치본 CLI·stdio MCP smoke test가 통과합니다.
- CPython 3.12·3.13과 Linux·macOS tested matrix가 원격 CI에서 통과합니다.
- `torch`가 없는 기본 설치에서 CLI·프로파일러·MCP import와 smoke test가 통과합니다.
- 동일 commit의 원격 CI 성공 URL을 기록합니다.

remote 또는 GitHub Actions를 사용할 수 없으면 로컬 구현 상태는 기록할 수 있지만 7월 gate를
`수락`으로 표시하지 않습니다. 로컬 로그는 원격 CI 증거를 대신하지 않으며 다음 달 최우선
항목으로 이관합니다.

## 8월 gate — 공식 수집 경로와 사람 검토

**owner:** catalog owner, card review owner, MCP owner

### 핵심 산출물

- 공식 제공처 한 곳 이상의 오프라인 metadata adapter와 비민감 고정 fixture
- 공개 목표 인정 항목을 구조 수치와 분리하는 `repository audit`와 owner 승인 기록
- 목표 조건을 만족하는 카탈로그 누적 30건 이상
- 사람 검토 Fitness Card 누적 5건 이상
- 카드 작성·검토 절차와 기여자 예제
- 실제 카탈로그 기반 MCP 검색·조회 회귀 테스트와 데모
- 9월에 분석할 실제 데이터셋 후보 2건과 접근·이용 조건 기록

### 수락 기준

- adapter가 고정 fixture에서 결정적인 결과를 생성합니다.
- adapter 출력은 기본 `draft`이며 사람의 출처 대조와 승인 기록 없이 목표 수량에 포함되지
  않습니다.
- 중복 ID, 부분 실패, 출처 추적과 알 수 없는 이용 조건을 자동화 테스트로 검증합니다.
- acceptance audit와 owner 기록에서 카탈로그 30건과 카드 5건이 수량 산정 기준을
  충족합니다.
- audit는 비어 있는 reviewer·근거·한계, 자동화 reviewer만 있는 카드와 승인 기록 없는
  상태 승격을 목표 수량에서 제외하고 사유를 보고합니다.
- 모든 카탈로그·카드·MCP 회귀 테스트가 통과합니다.
- 분석 후보마다 적법한 로컬 접근 경로와 접근 지연 시 사용할 공개 대체 후보가 있습니다.

첫 제공처의 공식 형식이나 fixture를 확보하지 못하면 `catalog/sources.yaml`에 등록된 다른
공식 제공처를 선택합니다. 수동 입력 항목은 카탈로그 수량에 포함할 수 있지만 제공처 adapter
gate를 대신하지 않으며, 자동화 초안은 사람 검토 카드 수량에 포함하지 않습니다.

## 9월 gate — 실제 로컬 분석과 CPU PyTorch 검증

**owner:** profiling owner, pytorch owner, card review owner

### 핵심 산출물

- `execution_environment`와 저장소 기여용 `dataset_id` 연결을 갖춘 profile report 체계
- profile·PyTorch artifact의 안전한 상대경로와 존재·schema를 검사하는 acceptance audit
- 적법하게 확보한 실제 데이터셋 2건 이상의 로컬 분석
- CPU 기반 PyTorch `Dataset`·`DataLoader` 예제 1건 이상
- 목표 조건을 만족하는 카탈로그 누적 75건 이상
- 사람 검토 Fitness Card 누적 10건 이상

### 수락 기준

- 두 데이터셋의 profile report가 스키마를 통과하고 입력 지문, 분석 범위, 샘플링, 제한,
  실행 환경과 재현 명령을 보존합니다.
- 승인된 로컬 환경에서 같은 입력과 설정을 두 번 실행해 같은 집계 결과를 만들고, 명령,
  report hash, 환경, 날짜와 reviewer를 영구 acceptance record에 남깁니다. 중앙 CI는 원본
  대신 합성·비민감 fixture로 결정성과 validator를 검증합니다.
- 각 보고서가 카드의 `local_profile` 근거로 연결되고 분석 범위를 `local_sample` 또는
  `full_dataset`으로 정확히 기록하며 `review.level`은 `local_profile` 또는 `baseline`입니다.
- acceptance audit가 report와 카드의 ID·경로·schema 연결 및 중복 산정 방지를 검증합니다.
- Repository API와 MCP는 카드 안의 로컬 report·artifact 참조가 허용된 저장소 상대경로
  형식인지 검사하지만 대상 파일을 열거나 symlink를 따라가지 않습니다. 파일의 존재,
  symlink 이탈과 report schema는 별도 `repository audit`가 검사하며, 수락·출판 수량에는
  audit를 통과한 카드만 포함합니다.
- PyTorch 예제가 Python 3.12, 명시된 PyTorch 버전과 CPU에서 한 batch 이상을 로드하며
  shape·dtype·label mapping을 테스트합니다.
- 연결 카드의 `pytorch.status`가 `loader_verified`이고 실행 환경과 artifact 경로를
  기록합니다.
- 실제 데이터 batch 실행은 승인된 로컬 환경에 기록하고, 중앙 CI는 같은 loader를 합성 또는
  재배포 가능한 fixture로 실행합니다. 기본 설치에는 `torch`가 없어도 됩니다.
- acceptance audit와 owner 기록에서 카탈로그 75건, 사람 검토 카드 10건, 실제 profile 카드
  2건과 CPU PyTorch 예제 1건의 누적 최소값을 확인합니다.

승인 지연이나 불명확한 이용 조건 때문에 선택한 데이터를 분석할 수 없으면 재이용 조건이
명확한 다른 공식 공개 데이터셋으로 교체합니다. 합성 fixture는 도구 테스트에는 사용할 수
있지만 실제 분석이나 `local_profile` 카드 수량을 대신하지 않습니다.

## 10월 gate — 규모와 외부 사용성

**owner:** profiling owner, pytorch owner, community owner

### 핵심 산출물

- 대용량 입력의 제한 기반 결정적 분석 검증
- 오류 메시지, 실행 로그와 결과 해석 문서
- 텍스트·표 데이터 튜토리얼과 clean-room 재현 예제
- 목표 조건을 만족하는 카탈로그 누적 90건 이상
- 사람 검토 Fitness Card 누적 12건 이상
- 실제 분석 카드 누적 3건 이상
- CPU PyTorch 로딩·검증 예제 누적 2건 이상
- 사용자 검증 세션 1회 이상

### 수락 기준

- 명시적으로 구현 상한 안에서 상향한 제한으로 1GiB 이상 또는 100만 레코드 이상의
  입력 한 건을 성공적으로 분석합니다. 별도 예약 로컬 job에서 사전에 정한 60분, 메모리
  8GiB, 임시 디스크 8GiB 예산 안에 완료하고 명령·환경·자원 사용량을 기록합니다.
- 같은 입력·설정으로 독립 실행 두 건을 남기고 별도 `large_profile_execution` acceptance와
  최종 목표 1건 교집합으로 판정합니다. 일반 실제 profile 카드 누적 목표 3건과 합산하지
  않습니다.
- 별도 자동화 테스트는 낮춘 제한을 넘는 입력이 원문 노출 없이 안전하게 거부되는지
  검증합니다. 성공 분석과 제한 거부를 같은 증거로 계산하지 않습니다.
- 같은 입력과 설정이 같은 지문과 결정적 샘플링 결과를 생성합니다.
- 경로 이탈, symlink, 파일·바이트·레코드 제한과 no-clobber 테스트가 통과합니다.
- 문서만 받은 독립 사용자가 새 환경에서 collect → validate → profile → card 연결 흐름을
  재현합니다.
- 실패 사례의 한국어 오류, 종료 코드와 공개 보고서의 비공개 기본값이 문서와 일치합니다.
- acceptance audit와 owner 기록에서 카탈로그 90건, 사람 검토 카드 12건, 실제 profile 카드
  3건, 제한 내 대규모 profile 실행 1건, CPU PyTorch 예제 2건과 사용자 검증 1회의 누적
  최소값을 확인합니다.

재배포 가능한 대용량 외부 데이터를 확보하지 못하면 결정적으로 생성한 로컬 합성 데이터로
규모 동작만 검증할 수 있습니다. 합성 데이터는 확장성 증거로만 사용하며 실제 분석 카드
수량에는 포함하지 않습니다. 체크포인트·재개형 장시간 분석 엔진은 v0.1 범위가 아닙니다.

## 11월 gate — 품질 감사와 v0.1.0 공개

**owner:** release owner, card review owner, community owner

### 핵심 산출물

- 목표 조건을 만족하는 카탈로그 누적 100건 이상
- `published` Fitness Card 누적 12건 이상
- 실제 분석을 포함한 `published` 카드 누적 3건 이상
- CPU PyTorch 로딩·검증 예제 누적 2건 이상
- 카드·분석·예제·리뷰 절차 최종 문서
- 사용자 테스트와 커뮤니티 리뷰·기여 세션 누적 2회
- 스키마·카탈로그·카드·공개 API 최종 감사
- `v0.1.0` 릴리스, 최종 보고서, 유지보수 정책과 다음 버전 계획

### 수락 기준

- 7~10월 핵심 gate가 모두 수락됩니다.
- acceptance audit와 owner 기록에서 카탈로그 100건, `published` 카드 12건, 실제 분석
  `published` 카드 3건, CPU PyTorch 예제 2건과 사용자 검증 2회의 최소값을 확인합니다.
- 전체 lint·format·type·test·coverage·repository 검증이 동일 commit에서 통과합니다.
- wheel·sdist와 checksum을 만들고 새 환경의 설치본 CLI·stdio MCP smoke test가 통과합니다.
- 공개 profile report를 `reports/`와 함께 sdist에 포함하고 설치·압축 해제 환경에서도 카드
  evidence 링크와 report schema 검증이 유지됩니다.
- 각 사용자 세션에 maintainer 외 참여자가 있고 시나리오, 발견 이슈와 처리 결과를 영구
  기록합니다.
- `v0.1.0` tag, 릴리스 URL, changelog, 알려진 한계와 유지보수 책임을 공개합니다.

대면 세션을 열 수 없으면 원격 세션이나 구조화된 비동기 사용성 리뷰로 대체할 수 있습니다.
핵심 gate나 최소 수량이 충족되지 않으면 안정 `v0.1.0`을 공개하지 않고 release candidate
또는 개발 snapshot으로 상태를 명확히 표시합니다.

## 지원기간 확장 목표

다음 목표는 선행 월의 핵심 gate가 조기 수락되고, 다음 핵심 gate의 일정·reviewer·데이터
접근에 위험이 없으며 별도 작업 여력이 확인될 때만 같은 v0.1 범위 안에서 병행합니다. 핵심
gate가 지연되면 확장 작업을 즉시 중단합니다.

- 두 번째 공식 제공처 오프라인 adapter
- 카탈로그 누적 150~200건
- 사람 검토·공개 Fitness Card 누적 20~30건
- 실제 분석 카드 누적 5~8건
- CPU PyTorch 로딩 예제 누적 3~5건

확장 목표 미달은 `v0.1.0` 핵심 gate의 실패가 아닙니다. 새 데이터 유형, GPU 작업과 원격
서비스는 지원기간 확장 목표에도 포함하지 않습니다.

## MCP 지원기간 범위

지원기간에는 다음 로컬 stdio 읽기 전용 기능만 제공합니다.

- 조건과 결과 수 제한을 적용한 데이터셋 검색
- `dataset_id` 기반 데이터셋 조회
- 데이터셋에 안전하게 연결된 Fitness Card 조회
- 카탈로그 항목 수, 카드 수와 스키마 버전 등 상태 조회
- 번들 JSON Schema 조회
- 출처·모달리티·태스크·도메인 taxonomy 조회

MCP는 원본 데이터, 카드 artifact와 외부 URL을 열지 않으며 파일 경로나 API 키를 인자로
받지 않습니다. 프로파일러 실행, 파일 쓰기, 비교·추천, LLM 호출과 GPU 작업은 제공하지
않습니다. 현재 resources와 정적 `plan_dataset_selection` prompt는 같은 읽기 전용 데이터를
안전하게 확인하는 표현으로만 유지하며 추천 기능으로 확장하지 않습니다. 지원기간에는 위
6개 도구를 넘어서는 새 MCP capability를 추가하지 않습니다.

## 지원기간 이후

다음 항목은 `v0.2` 이후 별도 마일스톤으로 관리합니다.

- 이미지·오디오·비디오 프로파일러
- 선택적 GPU 임베딩, 근접 중복·이상치 후보 탐지
- 라이브 제공처 API·HTML 수집과 원본 자동 다운로드
- 검색 API와 Streamable HTTP 원격 MCP
- 근거 기반 데이터셋 비교와 요구조건 기반 추천
- MCP를 통한 허용된 로컬 경로의 프로파일링 작업 연동
- CPU/GPU PyTorch baseline과 평가 지표
- 선택적 LLM 기반 설명·계획 생성
- 인증, 접근 제어, 캐시, 관측성과 운영 배포

지원기간 이후에도 로컬 프로파일링은 임의 경로를 허용하지 않고 명시적인 `allowed_root`를
유지합니다. GPU·LLM·원격 기능은 별도 threat model, 데이터 전송 정책, 자원 제한과 운영
acceptance gate가 마련되기 전에는 구현 범위로 승격하지 않습니다.
