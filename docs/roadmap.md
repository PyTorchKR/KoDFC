# KODFC 로드맵

문서 갱신일: **2026-09-26**

이 문서는 KODFC가 어디로 가는지와 각 단계가 언제 "끝났다"고 말할 수 있는지를 정합니다.
프로젝트 배경은 [프로젝트 소개](project-overview.md), 현재 수치는
[로드맵 구현 상태](roadmap-status.md), 진행 중인 일은 [현재 작업](current-work.md)을 봅니다.

## 1. 한눈에 보기

KODFC의 계획은 성격이 다른 세 층으로 나뉩니다. 문서마다 어느 층을 말하는지 구분해 읽어야
합니다.

| 층 | 내용 | 상태 | 이 문서의 절 |
|---|---|---|---|
| **A. v0.1 지원기간 계획** | 2026-07-01~11-30, 카탈로그·사람 검토 카드·텍스트/표 로컬 분석·CPU PyTorch·읽기 전용 MCP | **채택, 유효.** 수락 기준과 `kodfc evidence readiness`가 이 층을 따름 | 2~5절 |
| **B. 제품 방향 조정안** | 문제별 Fitness 분석, 공개데이터 변경 확인·허가된 다운로드·재분석, 실행형 MCP와 에이전트 스킬 | **제안, 미채택.** 채택 전까지 A층과 `AGENTS.md` 규칙이 우선 | 7절 |
| **C. v0.2 이후** | 이미지·오디오·비디오, GPU, 라이브 수집, 원격 MCP, 비교·추천, LLM 연동 | **후속.** 지원기간 범위 밖 | 5.4절 |

### 월별 흐름과 현재 위치

| gate | 주제 | 누적 최소 수량 | 기한 | 현재 상태 (2026-09-26) |
|---|---|---|---|---|
| 7월 | 기반과 로컬 검증 | 수량 목표 없음, 원격 4조합 CI | 2026-07-31 | `차단` — 저장소 구현 완료, 원격 CI·owner 없음 |
| 8월 | 공식 수집 경로와 사람 검토 | 카탈로그 30, 카드 5, adapter 승인 1 | 2026-08-31 | `차단` — 기한 경과, 인정 0 |
| 9월 | 실제 로컬 분석과 CPU PyTorch | 카탈로그 75, 카드 10, profile 2, CPU 1 | 2026-09-30 | `차단` — 인정 0 |
| 10월 | 규모와 외부 사용성 | 카탈로그 90, 카드 12, profile 3, CPU 2, 대규모 1, 세션 1 | 2026-10-31 | `계획` — 선행 gate로 차단 예정 |
| 11월 | 품질 감사와 `v0.1.0` 공개 | 카탈로그 100, 카드 12 `published`, profile 3, CPU 2, 대규모 1, 세션 2, 릴리스 | 2026-11-30 | `계획` — 선행 gate로 차단 예정 |

**요약하면 도구는 7~11월 기능 대부분이 선행 구현되었지만, 사람 검토 콘텐츠·실제 데이터
실행·원격 CI·담당자가 없어 어떤 gate도 수락되지 않았습니다.** 기준을 조용히 낮추지 않으며,
일정·기준을 바꿀지는 6절의 결정 대기 항목에서 다룹니다.

## 2. v0.1 목표와 성공 기준

`v0.1.0`은 한국 공공 AI 데이터셋을 실제 프로젝트에 쓰기 전에 필요한 접근 조건, 근거, 검토
범위와 재현 가능한 로컬 분석 결과를 제공하는 **공개 검토 기반**입니다. 데이터셋 순위나 자동
추천 서비스가 아닙니다.

| 결과 | 릴리스 최소 기준 | 11월 목표 범위 | 수락 증거 |
|---|---:|---:|---|
| 공개 대상 카탈로그 | 100건 | 100~150건 | 스키마·의미 검증, 공식 출처, 확인일, `indexed` 또는 `reviewed` 상태 |
| 공개 Fitness Card | 12건 | 12~20건 | `published`, 사람 reviewer, 근거·한계·검토 범위 |
| 실제 로컬 분석 카드 | 3건 | 3~5건 | `review.level`이 `local_profile` 또는 `baseline`, 검증된 공개 보고서 |
| CPU PyTorch 예제 | 2건 | 2~3건 | `Dataset`·`DataLoader`, CPU smoke test, 카드의 `loader_verified` 기록 |
| 공식 제공처 adapter | 1개 | 1~2개 | 공식 형식의 고정 fixture, 결정적 정규화와 오류 테스트, owner 승인 |
| MCP 실험판 | 1개 | 1개 | 로컬 stdio 읽기 전용 6개 조회 기능과 프로토콜 회귀 테스트 |
| 외부 검증과 공개 | 2회·1 release | 2회·1 release | 사용자·커뮤니티 검증 2회, `v0.1.0` tag, 배포물과 유지보수 정책 |

수량보다 근거와 검토 품질을 우선합니다. 수량을 충족해도 사람 검토, 실제 분석 또는 재현 증거가
빠지면 해당 gate는 수락하지 않습니다. 월별 수치와 최종 목표는 코드의
[`kodfc.program.roadmap_plan`](../src/kodfc/program/roadmap_plan.py)과 같아야 합니다.

## 3. 운영 규칙

### 3.1 상태와 수량 해석

- **핵심 gate**는 `v0.1.0` 공개에 반드시 필요합니다. **확장 목표**는 선행 월의 핵심 gate가
  수락되고 다음 gate에 위험이 없을 때만 추진하며 핵심 gate를 대신하지 않습니다.
- 월별 수량은 **누적 최소값**입니다. 한 번 달성한 최소값은 이후 gate에서 줄어들 수 없습니다.
- gate는 코드가 존재하는 것만으로 완료되지 않습니다. 담당 역할, 검증 날짜, commit SHA와
  재현 가능한 증거를 [구현 상태](roadmap-status.md)에 기록해야 **수락**됩니다.
- 상태는 `계획`, `진행 중`, `차단`, `수락`만 사용합니다. 로컬 구현과 원격 acceptance는 따로
  기록합니다.
- 선행 월 하나가 준비되지 않으면 후속 gate도 수락하지 않습니다.

**카탈로그 수량**에는 다음을 모두 충족한 항목만 넣습니다.

- 카탈로그 스키마와 저장소 의미 검증 통과
- 공식 1차 출처 URL과 `provenance.last_verified_at` 기록
- 출처·taxonomy·카드 연결에 무결성 문제 없음
- 불명확한 접근·라이선스 조건은 `unknown` 또는 `null`로 유지
- `status`가 `indexed` 또는 `reviewed` (`draft`는 현황에만 표시)
- catalog owner가 공식 출처와 확인 날짜를 대조하고 acceptance record에 승격 근거를 기록

**Fitness Card 수량**에는 다음을 모두 충족한 카드만 넣습니다.

- 카드 스키마와 저장소 연결 검증 통과
- 자동화 작성자가 아닌 실제 사람 reviewer의 식별자와 검토 날짜
- 검토 범위, 공식 근거, 한계와 미확인 항목 기록
- 8~10월 중간 gate에서는 `in_review` 또는 `published`, 최종 릴리스에서는 `published`

`codex-assisted-draft`처럼 자동화 도구만 reviewer로 기록된 `draft`는 초안 수량으로 보고할 수
있지만 사람 검토 목표에는 포함하지 않습니다.

8월 gate부터 `kodfc repository audit --repository-root .`가 구조 수치와 별도로 목표 인정 ID와
수량, 제외 사유를 결정적으로 집계합니다. 월별 gate와 최종 공개는
`kodfc evidence readiness --repository-root . [--month YYYY-MM]`로 다시 교차 검증합니다.
readiness는 manifest의 선언 수량을 믿지 않고 인정 ID snapshot, 현재 audit SHA-256, 실행 증거
교집합, adapter·외부 세션 ledger, 같은 commit의 Linux/macOS × Python 3.12/3.13 원격 CI matrix를
대조하며, 11월에는 release publication record를 추가로 요구합니다. 고정 evidence 파일이 없으면
0건이고, 로컬 로그나 합성 fixture로 대신하지 않습니다. 계약 세부는
[readiness 문서](roadmap-readiness.md)를 봅니다.

### 3.2 책임 역할

한 사람이 여러 역할을 맡을 수 있지만, 독립 검토가 필요한 증거(예: 원격 matrix의 reviewer와
승인 owner)는 서로 다른 사람이어야 합니다. owner는 모든 작업을 직접 하는 사람이 아니라 gate의
증거와 미해결 항목을 끝까지 확인하는 책임자입니다. monthly manifest에는 여덟 역할을 모두
기록합니다.

| 역할 | 책임 | 현재 |
|---|---|---|
| release owner | 일정, 원격 CI, 패키지, 최종 감사와 공개 릴리스 | 미지정 |
| catalog owner | 카탈로그와 taxonomy, 공식 출처 대조 | 미지정 |
| provider adapter owner | 공식 제공처 오프라인 adapter, 고정 fixture, adapter 승인 record | 미지정 |
| card review owner | 사람 reviewer 배정, 카드 근거와 출판 상태 | 미지정 |
| profiling owner | 로컬 프로파일러, 공개 profile report와 연결 검증 | 미지정 |
| pytorch owner | CPU `Dataset`·`DataLoader` 예제와 실행 테스트 | 미지정 |
| MCP owner | 읽기 전용 범위와 프로토콜 회귀 테스트 | 미지정 |
| community owner | 사용자 테스트, 리뷰 세션과 기여 절차 | 미지정 |

### 3.3 증거 보존 규칙

모든 gate에는 다음을 남깁니다.

- 검증 대상 commit SHA, 날짜와 작업 트리 상태
- 책임 owner
- 실행한 명령과 결과
- CI, 릴리스, 리뷰 기록의 URL 또는 저장소 상대경로
- 실패하거나 생략한 항목과 후속 조치

공개 가능한 profile report는 `reports/profiles/<dataset-id>/`에 두고 `profile-report` 스키마로
검증합니다. 원본 레코드 없이 입력 지문, 상대 입력 범위, 적용 제한, 결정적 샘플링 조건, 도구·
Python·플랫폼 버전, 재현 명령과 `dataset_id`를 보존하며, 카드는 이를 `local_profile` 근거로
연결합니다. PyTorch 예제는 `examples/pytorch/<dataset-id>/`에 두고 카드의 `pytorch.artifacts`에서
참조합니다. acceptance audit는 두 종류의 artifact 모두 저장소 안의 안전한 상대경로인지, 존재하고
schema-valid인지, symlink·경로 이탈이 없는지, 같은 보고서를 여러 카드에 중복 산정하지 않는지
확인합니다.

### 3.4 운영 가정과 위험 관리

- 8~9월 수량은 주당 카탈로그 8~12건과 사람 검토 카드 1~2건의 처리량, 최소 한 명의 catalog
  owner와 별도 사람 reviewer가 있다는 가정에 기반합니다. **2026-09-26 현재 이 가정은 충족되지
  않았습니다.**
- 2026년 8월 첫째 주까지 owner와 주간 review 시간을 지정하지 못하면 gate를 `진행 중` 이하로
  유지하고 일정 위험을 기록하며 확장 목표를 중단합니다. 이 조건이 발생해 확장 목표는 중단
  상태입니다. 수락 기준은 조용히 낮추지 않습니다.
- 분석 후보가 승인 지연으로 막히면 제한 데이터를 우회하지 않고 공개 대체 후보로 바꿉니다.
- remote가 없어도 로컬 개발은 계속할 수 있지만, 원격 CI 증거가 생기기 전에는 7월 gate와 안정
  릴리스를 수락하지 않습니다.
- 제공처 형식 변경은 고정 fixture와 source audit로 탐지하며, 라이브 scraping으로 우회하지 않습니다.

## 4. 월별 gate

### 4.1 7월 gate — 기반과 로컬 검증

**주요 owner:** release, catalog, MCP

**핵심 산출물**

- Python 3.12 패키지, uv lockfile과 GitHub Actions workflow
- 카탈로그·Fitness Card·profile report 스키마 v0.1
- 검증·검색 CLI, Repository API와 자동화 테스트
- taxonomy, 기여 가이드, 데이터 이용 정책과 재현 예제
- 로컬 stdio 읽기 전용 MCP와 프로토콜 테스트

**수락 기준**

- Ruff lint·format, strict mypy와 전체 pytest 통과, branch coverage 80% 이상
- 실제 카탈로그와 카드의 `repository status` 통과
- wheel·sdist 빌드와 새 환경 설치본 CLI·stdio MCP smoke test 통과
- `torch`가 없는 기본 설치에서 CLI·프로파일러·MCP import와 smoke test 통과
- CPython 3.12·3.13 × Linux·macOS matrix가 원격 CI에서 통과하고, 같은 commit의 원격 CI 성공
  URL을 기록

원격 CI를 쓸 수 없으면 로컬 구현 상태는 기록하되 7월 gate를 `수락`으로 표시하지 않습니다.

### 4.2 8월 gate — 공식 수집 경로와 사람 검토

**주요 owner:** catalog, card review, MCP

**핵심 산출물**

- 공식 제공처 한 곳 이상의 오프라인 metadata adapter와 비민감 고정 fixture
- 구조 수치와 목표 인정 항목을 분리하는 `repository audit`와 owner 승인 기록
- 목표 조건을 만족하는 카탈로그 누적 30건, 사람 검토 Fitness Card 누적 5건
- 카드 작성·검토 절차와 기여자 예제
- 실제 카탈로그 기반 MCP 검색·조회 회귀 테스트와 데모
- 9월에 분석할 실제 데이터셋 후보 2건과 접근·이용 조건, 공개 대체 후보 기록
  (`evidence/program/analysis-candidates.jsonl`, `kodfc evidence candidates`)

**수락 기준**

- adapter가 고정 fixture에서 결정적 결과를 만들고, 출력은 기본 `draft`
- 중복 ID, 부분 실패, 출처 추적, 알 수 없는 이용 조건을 자동화 테스트로 검증
- audit와 owner 기록에서 카탈로그 30건, 카드 5건이 수량 기준을 충족
- audit가 비어 있는 reviewer·근거·한계, 자동화 reviewer만 있는 카드, 승인 기록 없는 승격을
  제외하고 사유를 보고
- 분석 후보마다 적법한 로컬 접근 경로와 공개 대체 후보가 있음

첫 제공처의 공식 형식을 확보하지 못하면 `catalog/sources.yaml`의 다른 공식 제공처를 고릅니다.
수동 입력 항목은 카탈로그 수량에 포함할 수 있지만 adapter gate를 대신하지 않습니다.

### 4.3 9월 gate — 실제 로컬 분석과 CPU PyTorch 검증

**주요 owner:** profiling, pytorch, card review

**핵심 산출물**

- `execution_environment`와 `dataset_id` 연결을 갖춘 profile report 체계
- profile·PyTorch artifact의 경로·존재·schema를 검사하는 acceptance audit
- 적법하게 확보한 실제 데이터셋 2건 이상의 로컬 분석
- CPU `Dataset`·`DataLoader` 예제 1건 이상
- 카탈로그 누적 75건, 사람 검토 카드 누적 10건

**수락 기준**

- 두 보고서가 스키마를 통과하고 입력 지문, 분석 범위, 샘플링, 제한, 실행 환경, 재현 명령을 보존
- 승인된 로컬 환경에서 같은 입력·설정으로 두 번 실행해 같은 집계를 얻고, 명령·report hash·환경·
  날짜·reviewer를 acceptance record에 남김. 중앙 CI는 합성 fixture로 결정성과 validator를 검증
- 각 보고서가 카드의 `local_profile` 근거로 연결되고 범위를 `local_sample` 또는 `full_dataset`으로
  정확히 기록
- Repository API와 MCP는 카드 안 artifact 참조의 형식만 검사하고 대상 파일을 열지 않음. 파일 존재와
  schema는 `repository audit`가 검사
- PyTorch 예제가 Python 3.12와 명시된 PyTorch 버전, CPU에서 한 batch 이상을 로드하고
  shape·dtype·label mapping을 테스트하며, 연결 카드의 `pytorch.status`가 `loader_verified`
- 실제 데이터 batch 실행은 승인된 로컬 환경에 기록하고, 중앙 CI는 같은 loader를 합성 fixture로 실행

합성 fixture는 도구 테스트에만 쓰며 실제 분석이나 `local_profile` 카드 수량을 대신하지 않습니다.

### 4.4 10월 gate — 규모와 외부 사용성

**주요 owner:** profiling, pytorch, community

**핵심 산출물**

- 대용량 입력의 제한 기반 결정적 분석 검증
- 오류 메시지, 실행 로그와 결과 해석 문서
- 텍스트·표 튜토리얼과 clean-room 재현 예제
- 카탈로그 누적 90, 사람 검토 카드 12, 실제 분석 카드 3, CPU 예제 2, 사용자 검증 세션 1

**수락 기준**

- 1 GiB 이상 또는 100만 레코드 이상의 입력 한 건을 60분, 메모리 8 GiB, 임시 디스크 8 GiB
  예산 안에서 분석하고 명령·환경·자원 사용량을 기록. 같은 입력·설정의 독립 실행 두 건을 남기며,
  일반 실제 profile 카드 3건과 합산하지 않음
- 일반·대규모 profile acceptance 모두 두 보고서와 현재 Fitness Card가 추적된 source commit,
  같은 repository의 승인 PR을 요구하며, 최신 manifest·원격 CI commit과 일치할 때만 월별 수량에
  반영
- 낮춘 제한을 넘는 입력이 원문 노출 없이 거부되는지 별도 테스트로 검증
- 경로 이탈, symlink, 파일·바이트·레코드 제한, no-clobber 테스트 통과
- 문서만 받은 독립 사용자가 새 환경에서 collect → validate → profile → card 흐름을 재현
- 한국어 오류, 종료 코드, 공개 보고서의 비공개 기본값이 문서와 일치

재배포 가능한 대용량 데이터를 확보하지 못하면 결정적 합성 데이터로 규모 동작만 검증할 수
있으나 실제 분석 카드 수량에는 넣지 않습니다.

### 4.5 11월 gate — 품질 감사와 `v0.1.0` 공개

**주요 owner:** release, card review, community

**핵심 산출물**

- 카탈로그 누적 100, `published` 카드 12, 실제 분석 `published` 카드 3, CPU 예제 2
- 사용자 테스트·커뮤니티 리뷰 세션 누적 2회
- 스키마·카탈로그·카드·공개 API 최종 감사
- `v0.1.0` 릴리스, 최종 보고서, 유지보수 정책과 다음 버전 계획

**수락 기준**

- 7~10월 핵심 gate가 모두 수락됨
- 전체 lint·format·type·test·coverage·repository 검증이 같은 commit에서 통과
- wheel·sdist·checksum을 만들고 새 환경 설치본 CLI·stdio MCP smoke test 통과
- 공개 profile report를 sdist에 포함하고 압축 해제 환경에서도 카드 링크와 schema 검증 유지
- 각 사용자 세션에 maintainer 외 참여자가 있고 시나리오·발견 이슈·처리 결과를 기록
- `v0.1.0` tag, 릴리스 URL, changelog, 알려진 한계와 유지보수 책임 공개
- 게시 후 재다운로드한 아티팩트로 `kodfc evidence release --strict-publication` 통과

핵심 gate나 최소 수량이 충족되지 않으면 안정 `v0.1.0`을 공개하지 않고 release candidate 또는
개발 snapshot으로 표시합니다.

## 5. 범위

### 5.1 v0.1 지원 범위

- 공식 출처와 확인 날짜가 있는 메타데이터 카탈로그
- 사람이 검토하고 근거와 한계를 기록한 Fitness Card
- 사용자가 확보한 공식 JSON·CSV 메타데이터를 처리하는 오프라인 제공처 adapter
- JSONL·CSV·TSV·TXT용 로컬 읽기 전용 프로파일러: 결정적 샘플링, 정확 중복, 파일·레코드·누락·
  라벨·열 통계, JSON·YAML·한국어 Markdown 보고서, `allowed_root`와 라벨·열 이름 보호
- CPU에서 검증하는 PyTorch `Dataset`·`DataLoader` 예제 (`torch`는 선택 의존성)
- 검증·검색 CLI, Repository API, 저장소 무결성 검사
- 로컬 stdio 읽기 전용 MCP 검색·조회 실험판
- 작성·검토·기여·데이터 이용·유지보수 문서와 자동화 테스트

최소 Python은 3.12이고 원격 tested matrix는 CPython 3.12·3.13 × Linux·macOS입니다. 그 밖의
Python 버전과 Windows는 같은 gate를 추가하기 전까지 미검증 범위입니다.

### 5.2 지원기간 확장 목표 (현재 중단)

핵심 gate가 조기 수락되고 여력이 있을 때만 추진합니다. 3.4절의 조건이 발생해 **현재 중단
상태**입니다.

- 두 번째 공식 제공처 오프라인 adapter
- 카탈로그 누적 150~200건, 사람 검토·공개 카드 20~30건
- 실제 분석 카드 5~8건, CPU PyTorch 예제 3~5건

### 5.3 MCP 지원기간 범위

`search_datasets`, `get_dataset`, `get_fitness_card`, `get_catalog_status`, `get_schema`,
`get_taxonomy` 여섯 도구만 제공합니다. MCP는 원본 데이터, 카드 artifact, 외부 URL을 열지 않고
파일 경로나 API 키를 인자로 받지 않습니다. 프로파일러 실행, 파일 쓰기, 비교·추천, LLM 호출,
GPU 작업은 제공하지 않습니다. resources와 정적 `plan_dataset_selection` prompt는 같은 읽기 전용
데이터를 안전하게 확인하는 용도로만 유지합니다. 자세한 계약은 [MCP 실험판](mcp-preview.md)을 봅니다.

### 5.4 v0.2 이후 (C층)

- 이미지·오디오·비디오 프로파일러
- 선택적 GPU 임베딩, 근접 중복·이상치 후보 탐지
- 라이브 제공처 API·HTML 수집과 원본 자동 다운로드
- 검색 API와 Streamable HTTP 원격 MCP
- 근거 기반 데이터셋 비교와 요구조건 기반 추천
- MCP를 통한 허용된 로컬 경로의 프로파일링 작업 연동
- CPU/GPU PyTorch baseline과 평가 지표
- 선택적 LLM 기반 설명·계획 생성
- 인증, 접근 제어, 캐시, 관측성과 운영 배포

지원기간 이후에도 로컬 프로파일링은 명시적 `allowed_root`를 유지합니다. GPU·LLM·원격 기능은
별도 threat model, 데이터 전송 정책, 자원 제한과 운영 acceptance gate가 생기기 전에는 구현
범위로 올리지 않습니다.

## 6. 결정 대기 항목

현재 계획을 그대로 진행할 수 없게 만드는 결정들입니다. 결정이 내려지면 이 표와
[현재 작업](current-work.md)을 함께 갱신합니다. 결정 없이 수락 기준을 바꾸지 않습니다.

| # | 결정할 것 | 왜 지금 필요한가 | 선택지 | 결정 주체 |
|---|---|---|---|---|
| D1 | owner 배정과 Git remote 지정 | 7월 gate부터 서로 다른 사람 reviewer·owner와 원격 CI URL이 필요하며, 없으면 모든 후속 gate가 차단됨 | 역할 배정 / 기여자 모집 후 배정 | 프로젝트 리드 |
| D2 | 지원기간 일정·수량의 재조정 여부 | 8월 기한이 지났고 9월 기한이 임박, 인정 수량은 모두 0 | 기존 기준 유지하고 지연 기록 / 지원사업 합의 범위 안에서 공식 조정 | 프로젝트 리드 + 지원사업 담당 |
| D3 | 제품 방향 조정안(B층) 채택 여부 | **결정됨 (2026-11-24): 채택.** [재설계안](redesign-2026-11.md)으로 구현. A층 수락 기준은 그대로 | — | 프로젝트 리드 |
| D4 | 첫 번째 대상 사용자와 성공 지표 | 현재 성공 기준은 수량·증거 중심이고 사용자 효과를 측정하지 않음 | 개발자·연구자 / 기여자 / 에이전트 사용자 | 프로젝트 리드 |
| D5 | 공개 카탈로그의 권리 범위 | NIA 목록 CSV는 공공누리 제2유형(비상업), AIHub 소개문 재게시 허가는 미확인 | 링크·ID·자체 작성 사실만 공개 / 제공처 확인 후 확대 | catalog owner |
| D6 | 보안 연락 채널과 유지보수 정책 | 비공개 보안 채널 부재는 릴리스 차단 조건 | 채널 지정 / 릴리스 보류 | release·security owner |

권리 범위(D5)의 근거와 남은 확인은 [권리 검토 10절](dataset-rights-review.md#10-공개-전에-남아-있는-확인)에
있습니다.

## 7. 제품 방향 조정안 요약 (B층, 2026-11-24 채택)

> **2026-11-24 채택(D3).** 범위를 좁혀 [재설계안](redesign-2026-11.md)으로 구현했습니다. 허가된
> 내려받기·로컬 분석, 문제별 적합성 검토(`assess_fit`), MCP 도구와 스킬이 들어왔고, 주기 확인과
> 변경 분류(R2 이후)는 범위 밖으로 남겼습니다. 아래는 2026-09-16 당시의 제안 요약입니다.

2026-09-16 재설계 검토에서 나온 제안입니다. 전문은 [로드맵 조정안](mcp-workflow-roadmap.md)과
[문제별 Fitness 분석 설계](problem-fitness-assessment.md)에 있습니다. 제안 당시에는 코드에
다운로드, 스케줄러, 실행형 MCP, 문제별 분석 도구가 없었습니다.

**재정의 제안.** KODFC를 "사용자가 해결하려는 문제와 한국 공개·공공 데이터의 적합성을 근거별로
검토하는 CLI·MCP 도구"로 좁힙니다. 출처와 변경 이력을 관리하고, 허가된 로컬 다운로드·분석으로
근거를 갱신하며, 에이전트용 스킬이 문제 정의부터 재분석까지를 안내합니다.

**왜 제안되었나.** AIHub가 공식 메타데이터 조회 MCP를 이미 제공하므로 조회만으로는 차별성이
약합니다. 현재 카드는 데이터셋 일반의 활용처만 기록해 "내 문제에 맞는가"에 답하지 못합니다.

| 단계 | 산출물 | 완료 증거 |
|---|---|---|
| R0 · 약 1주 | 문제 정의·Fitness 결과 모델, 공개·전달·권한·버전 정책, 첫 데이터·recipe 선정 | 제공 조건과 공개 필드 대조, 스키마·호환성 설계, 작업량 재산정 |
| R1 · 약 2주 | 기존 근거로 Fitness 검토 → 허용된 다운로드·분석 → 재판정, MCP와 기본 스킬 | 실제 데이터 1건·문제 정의 2개로 CLI·MCP 완주 |
| R2 · 약 1~2주 | 주기 확인, 변경 분류, 영속 작업·잠금·한도·재개 | 반복 확인에서 중복 다운로드 0, 복구 기록 |
| R3 · 약 1~2주 | 분석 차이와 재검토, 안전한 내보내기, 기존 카드 보존·원복 | 재실행 diff 없음, 충돌·참조 검증 |
| R4 · 약 1~2주 | 두 번째 출처, 관리 대상 5건 안팎, 호스트 호환성 문서 | 외부 사용자 2명 완주, 호스트 2종, 실제 버전 전환 증거 |

기간은 주 개발자 한 명 기준의 추정이며 확정 일정이 아닙니다.

**채택하려면** 같은 변경 묶음에서 `AGENTS.md`·`README.md`·이 문서, MCP·데이터 이용·프로파일링
문서, 스키마·fixture·테스트·호환성 문서, CLI·서비스·MCP, readiness·CI·증거 문서, 기여·유지보수
문서를 함께 바꿔야 합니다([조정안 13절](mcp-workflow-roadmap.md#13-기존-로드맵정책을-전환하는-순서)).
조회 기능 구현을 새 목표 달성으로 계산하거나 현 `v0.1.0` 수락으로 소급하지 않습니다.

## 8. 로드맵을 바꾸는 방법

- 월, 누적 최소 수량, 최종 목표를 바꾸면 이 문서와
  [`src/kodfc/program/roadmap_plan.py`](../src/kodfc/program/roadmap_plan.py)를 같은 PR에서 고칩니다.
- 수락 기준 변경은 결정 근거(6절 항목 번호)와 함께 PR로 제안하고, [변경 기록](../CHANGELOG.md)에
  남깁니다.
- 상태 변화는 이 문서가 아니라 [구현 상태](roadmap-status.md)에 날짜·commit·명령 결과와 함께
  기록합니다.
- B층 채택은 7절의 전환 목록을 한 번에 적용할 때만 유효합니다.
