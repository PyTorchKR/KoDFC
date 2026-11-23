# KODFC 로드맵 구현 상태

기준일: **2026-09-26** (이전 발행: 2026-09-20 미커밋 작업 트리, 2026-08-01 commit `b60f536`)

기준 상태: branch `audit-fixes-2026-09`의 HEAD `931c082`, 작업 트리 깨끗함.
`main`은 `4528ddc`이며 이 branch의 commit 9개는 아직 병합되지 않았습니다.

이 문서는 [로드맵](roadmap.md)의 gate와 현재 저장소 증거를 대조한 스냅샷입니다. 수치는
2026-09-26에 위 commit에서 다시 실행한 결과입니다. 계획과 수락 기준은 로드맵, 진행 중인 일과
다음 작업은 [현재 작업](current-work.md)을 봅니다.

## 0. 2026-11-24 갱신

아래 1절부터는 2026-09-26 기준 스냅샷입니다. 그 뒤 달라진 것만 여기에 적습니다. gate 판정에 쓰는
수치는 바뀌지 않았습니다.

| 항목 | 2026-11-24 상태 |
|---|---|
| gate 수락 | 7~10월 gate 모두 기한 경과·미수락. 11월 gate(기한 2026-11-30)도 선행 gate가 닫히지 않아 수락될 수 없음 |
| 인정 수량 | 카탈로그·카드·실제 profile·CPU 실행·세션·릴리스 **모두 0** (변동 없음) |
| `kodfc evidence readiness` | `is_valid: true`, `is_ready: false`, 종료 코드 1 (변동 없음) |
| 운영 기반 | owner, Git remote, 원격 CI, 보안 연락 채널 없음 (변동 없음) |
| 결정 대기 | D3(제품 방향 조정안) **채택**. D1·D2·D4·D5·D6은 미결정 |
| 릴리스 | 로드맵 4.5절에 따라 안정 `v0.1.0`은 낼 수 없음. 개발 snapshot으로 표시 |
| 브랜치 | `redesign/agent-workbench`가 `audit-fixes-2026-09` 위에 있고 둘 다 `main`에 병합되지 않음 |
| 코드 | 수락·증거 모듈을 `kodfc.program`으로 옮김(동작 변경 없음). 워크벤치(실시간 제공처 검색, 적합성 검토, 로컬 분석, Hugging Face 공개, 스킬) 추가. 테스트 1,150여 개 통과, 커버리지 87% |
| 10월 작업 | 수집 목록 1,311,959개·516 snapshot 단일 색인, 스키마 0.2.0, MCP 응답 계약 v0.2와 크기 상한, Claude Desktop·Claude Code 연동 ([최종 분석 보고서](final-analysis-report.md)) |

워크벤치는 지원사업 gate의 수량·증거 요건을 채우는 산출물이 아닙니다. gate를 닫으려면 여전히
D1(owner·remote)과 D2(일정·수량 재조정)의 결정과 사람 검토 콘텐츠가 필요합니다.

## 1. 한 줄 결론

**저장소 측 구현은 7월 gate를 채웠고 8~11월 기능도 대부분 선행 구현했지만, 사람 검토 콘텐츠,
실제 데이터 실행, 원격 CI, 담당 owner가 없어 어떤 gate도 수락되지 않았습니다.**

- `kodfc evidence readiness --repository-root . --month 2026-07`: `is_valid: true`,
  `requested_gate_ready: false`, 종료 코드 `1`
- `kodfc evidence readiness --repository-root . --month 2026-09`: `requested_gate_ready: false`
- `kodfc evidence readiness --repository-root .`: `is_valid: true`, `is_ready: false`, 종료 코드 `1`
- 목표로 인정된 카탈로그, 카드, 실제 profile, CPU 실행, adapter 승인, 외부 세션, 대규모 실행,
  원격 CI matrix, 게시 릴리스: **모두 0**

## 2. 일정 위험 기록

로드맵 3.4절은 2026년 8월 첫째 주까지 owner와 주간 review 시간을 지정하지 못하면 일정 위험을
기록하고 확장 목표를 중단하도록 정합니다. 이 조건이 발생했습니다.

- 여덟 owner 역할이 모두 미지정입니다. Git remote와 tag도 없습니다.
- 8월 gate 기한(2026-08-31)이 지났습니다. 요구 수량(카탈로그 30, 카드 5, adapter 승인 1) 대비
  인정 수량은 모두 0입니다.
- 9월 gate 기한(2026-09-30)까지 4일 남았습니다. 요구 수량(카탈로그 75, 카드 10, 실제 profile 2,
  CPU 실행 1) 대비 인정 수량은 모두 0이며, 기한 안에 수락될 수 없습니다.
- 확장 목표는 중단 상태입니다.
- 7월 gate는 서로 다른 사람 reviewer와 owner, 원격 CI job URL을 요구합니다. 기여자가 한 명인
  현재 체제로는 충족할 수 없고, 선행 gate가 닫히지 않으면 후속 gate도 수락되지 않습니다.
  기준 자체를 바꿀지는 [로드맵 6절](roadmap.md#6-결정-대기-항목)의 D1·D2에서 결정합니다.

## 3. 구현 상태

| 영역 | 저장소 측 구현 | 현재 acceptance |
|---|---|---|
| 패키지·스키마·CLI | Python 3.12+, `uv`, 번들 schema 11개, 검증·검색·audit·evidence CLI, 한국어 help·오류 | 로컬 검증 통과, 원격 matrix 0건 |
| CI | Linux/macOS × CPython 3.12/3.13, full-history checkout, branch coverage, repository/evidence/build/install, 새 wheel 프로파일러·stdio MCP smoke, 월별 판정, 별도 PyTorch job | workflow만 존재, 원격 job URL 0건 |
| 공식 제공처 adapter | NIA AIHub 공식 카탈로그 6열 오프라인 형식, 합성 fixture, 결정적 변환·부분 실패·중복 검증 | owner 승인 0건, source attestation 미구현 |
| 카탈로그 | schema·의미·출처·상태·승인 record audit | 유효한 `draft` 3건, 인정 0건 (`last_verified_at` 비어 있음) |
| Fitness Card | schema·연결·근거·한계·사람 reviewer·owner 승인 audit | 유효한 자동화 초안 2건, `published` 0건 |
| 로컬 프로파일러 | JSONL·CSV·TSV·TXT, 결정적 샘플링, JSON/YAML/Markdown, 실행 환경·`dataset_id`, 자원 사용량 | 실제 공개 report·재현 실행 0건 |
| 대규모 프로파일 | 1 GiB/100만 레코드, 60분·8 GiB 예산, 두 실행·교집합 검증 | 실제 실행 0건 |
| CPU PyTorch | `aihub-569`, `aihub-71565` 합성 `Dataset`·`DataLoader`, 선택 의존성, CPU 테스트 | 계획 artifact 2건, 승인된 실행 0건 |
| 실행 증거 | 동일 입력 두 실행, report/artifact hash, PyTorch source commit·Git blob digest, PR·CI 결속, label redaction | 실행 record 0건; profile source 결속은 잔여 개발 |
| 분석 후보 | `analysis-candidate-record` 스키마, 고정 ledger validator, `kodfc evidence candidates` | 후보 record 0건 |
| Program evidence | adapter 승인, 외부 세션, 월별 manifest, 원격 4-cell matrix, 누적·선행 gate 교차 검증 | 모든 ledger 0건 |
| Clean-room 재현 | collect → validate → profile → link → card init → validate → status 명령·산출물 chain 검증 | 외부 사용자 세션 0건 |
| 릴리스 | wheel·sdist·SHA256SUMS 안전 검사, tag·remote·재다운로드 게시 증거 분리 | 게시 tag/release 0건; 최종 감사 record 미구현 |
| MCP 실험판 | 로컬 stdio 읽기 전용 6개 도구, 설치 wheel 프로토콜 왕복 | 지원 범위 구현됨 |

adapter와 PyTorch 예제의 합성 fixture는 구현·회귀 테스트용이며 목표 수량에 포함하지 않습니다.
카드의 `pytorch.status`는 두 건 모두 `planned`이고 `tested_environments`는 비어 있습니다.

## 4. 현재 저장소 판정

`kodfc repository status --repository-root .`

| 구조 지표 | 현재 값 |
|---|---:|
| 카탈로그 데이터셋 | 3 |
| 연결된 Fitness Card | 2 |
| 유효한 Fitness Card | 2 |
| 무결성 문제 | 0 |

카탈로그 항목은 `aihub-71565`(표 정보 질의응답 데이터), `aihub-569`(행정 문서 대상 기계독해
데이터), `aihub-116`(한국어 대화)이며 앞의 두 건만 카드가 있습니다.

`kodfc repository audit --repository-root .`

| 판정 항목 | 검사/후보 | 인정 | 주요 제외 이유 |
|---|---:|---:|---|
| 공개 대상 카탈로그 | 3 | 0 | 모두 `draft`, `last_verified_at` 없음, owner 승인 record 없음 |
| 사람 검토 Fitness Card | 2 | 0 | 모두 `draft`, 자동화 reviewer, 승인 record 없음 |
| 정적 profile report | 0 | 0 | 연결된 공개 보고서 없음 |
| 재현 profile 실행 | 0 | 0 | 실행 record 없음 |
| 제한 내 대규모 profile 실행 | 0 | 0 | 실행 record 없음 |
| 정적 PyTorch artifact | 2 | 0 | 카드 상태 `planned`, CPU 실행 증거 없음 |
| 승인된 PyTorch 실행 | 0 | 0 | 실행 record 없음 |

`acceptance/records.jsonl`은 형식상 유효하지만 비어 있습니다.

## 5. 최종 목표 대비

| 최종 readiness 항목 | 목표 | 현재 인정 | 남음 |
|---|---:|---:|---:|
| 공개 카탈로그 | 100 | 0 | 100 |
| `published` Fitness Card | 12 | 0 | 12 |
| 실제 profile 카드 교집합 | 3 | 0 | 3 |
| CPU 실행 교집합 | 2 | 0 | 2 |
| 공식 adapter 승인 | 1 | 0 | 1 |
| 외부 사용자 세션 | 2 | 0 | 2 |
| 제한 내 대규모 profile 실행 | 1 | 0 | 1 |
| 동일 commit 원격 CI matrix | 1 | 0 | 1 |
| `v0.1.0` 게시 릴리스 record | 1 | 0 | 1 |

## 6. 월별 gate 상태

| gate | 상태 | 저장소 측 기반 | 수락을 막는 실제 항목 |
|---|---|---|---|
| 7월 기반 | `차단` | 로컬 품질·24개 canonical check·build·설치 wheel smoke·4-cell workflow | owner 8역할, 독립 reviewer·PR, remote, 실제 4-cell job URL, monthly manifest |
| 8월 수집·사람 검토 | `차단` (기한 경과) | adapter·audit·분석 후보 ledger·카드/MCP 회귀 | adapter source attestation 개발, 분석 후보 2건 기록, 카탈로그 30·카드 5·adapter 승인 1 |
| 9월 분석·CPU PyTorch | `차단` (기한 2026-09-30) | profile 재현·제한, PyTorch Git blob·tensor 계약 | profile source attestation 개발, 카탈로그 75·카드 10·profile 2·CPU 1 |
| 10월 규모·사용성 | `계획` | 대규모 예산·재현·clean-room 세션 검증 | 카탈로그 90·카드 12·profile 3·CPU 2·대규모 1·세션 1 |
| 11월 감사·공개 | `계획` | 최종 교집합·archive·게시 후 검증 | 최종 감사 record 개발, 최종 수량·세션 2·tag·release |

`monthly-gates.jsonl`이 없고 7월 gate가 준비되지 않았으므로 후속 gate의
`prerequisite_gates_ready`도 모두 `false`입니다.

## 7. 담당 역할

| 역할 | 담당자 | 필요한 다음 조치 |
|---|---|---|
| release owner | 미지정 | remote·branch protection·CI matrix·릴리스 게시 책임 |
| catalog owner | 미지정 | 공식 출처 대조와 카탈로그 승격 승인 |
| provider adapter owner | 미지정 | 공식 adapter fixture 대조와 adapter 승인 record |
| card review owner | 미지정 | 사람 reviewer 배정과 카드 출판 승인 |
| profiling owner | 미지정 | 적법한 실제 데이터 분석·재현·대규모 실행 검토 |
| pytorch owner | 미지정 | 승인 환경 CPU 실행과 label mapping 검토 |
| MCP owner | 미지정 | 6개 읽기 전용 기능의 원격 CI 회귀 관리 |
| community owner | 미지정 | clean-room 사용자 세션 2회와 처리 결과 기록 |

## 8. 이번 발행에서 확인한 결과

환경: macOS, CPython **3.12.13**, commit `931c082`, 작업 트리 깨끗함.

- 전체 테스트 **763개 통과**, `torch` 미설치로 PyTorch 테스트 **2개 skip**
- branch coverage **86.27%** (기준 80%)
- `repository status`: dataset 3, linked card 2, valid card 2, issue 0
- `repository audit`: 종료 코드 0, 인정 수량 모두 0
- `evidence readiness` 7월·9월·최종: 구조상 유효, 준비되지 않음, 종료 코드 1

이번 발행에서 다시 실행하지 **않은** 항목: Ruff·mypy·`uv lock --check`(이번 변경은 문서만 수정),
별도 CPU PyTorch 환경 테스트(2026-09-20 기록 11개 통과), wheel·sdist 빌드와 설치본 smoke
(2026-09-20 미커밋 트리 기준 통과, commit 이후 재실행 필요). 원격 CI, 사람·콘텐츠 acceptance,
공개 릴리스는 검증된 적이 없습니다.

기준 명령 전체는 [CLAUDE.md](../CLAUDE.md)의 Commands 절과
[릴리스 체크리스트](release-checklist.md)에 있습니다.

## 9. 이전 발행 이후 달라진 점

- 2026-09-20의 미커밋 작업이 9개 commit(`0c23233`~`931c082`)으로 정리되었습니다. 지연 로딩
  공개 API, 입력 처리·증거 reader 보강, 분석 후보 ledger, 한국어 help, 문서 정정이 포함됩니다.
  자세한 목록은 [변경 기록](../CHANGELOG.md)을 봅니다.
- 이 commit들은 `audit-fixes-2026-09` branch에만 있고 `main`에는 병합되지 않았습니다.
- 2026-09-26에 프로젝트 소개·로드맵·현재 작업·기여 가이드 문서를 다시 작성했습니다.
