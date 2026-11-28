# KoDFC 문서 안내

`docs/`에는 사용 안내, 기여 규칙, 설계 결정, 지원사업 증거 규칙, 지난 작업 기록이 함께 있습니다.
아래에서 목적에 맞는 문서부터 읽으세요. 날짜가 적힌 문서는 그 날짜 기준이며, 지금 구조와 다르면
[재설계안](redesign-2026-11.md)이 우선합니다.

## 목적별 읽는 순서

| 하려는 일 | 이 순서로 |
|---|---|
| 처음 알아보기 | [README](../README.md) → [프로젝트 소개](project-overview.md) → [알려진 제한](known-limitations.md) |
| 에이전트에서 써 보기 | [설치와 연결](../skills/kodfc/references/setup.md) → [에이전트 스킬](../skills/kodfc/SKILL.md) → [제공처 커넥터 안내](providers.md) |
| 코드 기여 | [기여 가이드](../CONTRIBUTING.md) → [재설계안](redesign-2026-11.md) → [CLAUDE.md](../CLAUDE.md)의 Architecture 절 |
| 새 제공처 커넥터 | [제공처 커넥터 안내 3절](providers.md#3-새-제공처-커넥터-추가) → [기여 가이드 5절](../CONTRIBUTING.md#5-코드-기여) |
| 문서 고치기 | [기여 가이드 6절](../CONTRIBUTING.md#6-문서-기여) → 이 목차 |
| 카탈로그·Fitness Card 작성 | [기여 가이드 7~9절](../CONTRIBUTING.md#7-데이터셋-등록) → [스키마 v0.1](schema-v0.1.md) → [권리 검토](dataset-rights-review.md) |
| 지금 필요한 일 찾기 | [현재 작업](current-work.md) 0절과 7절 |

## 사용 안내

| 문서 | 내용 |
|---|---|
| [설치와 연결](../skills/kodfc/references/setup.md) | 설치, 인증키 설정, Claude Code·Codex 연결, 서버 시작 인자 |
| [에이전트 스킬](../skills/kodfc/SKILL.md) | 에이전트가 따르는 찾기·검토·받기·분석·공개 절차 |
| [problem_spec 형식](../skills/kodfc/references/problem-spec.md) | `assess_fit`에 넘기는 요구조건 종류와 판정 규칙 |
| [오류 코드](../skills/kodfc/references/errors.md) | 워크벤치 오류 코드와 다음 행동 |
| [제공처 커넥터 안내](providers.md) | 호출하는 API, 검증 상태, 실제 호출 확인 절차, 새 커넥터 추가 |
| [카탈로그 MCP](mcp-preview.md) | 읽기 전용 카탈로그 도구 6개의 계약과 실행 방법 |
| [데이터 이용 정책](data-usage-policy.md) | KoDFC가 데이터 이용 권한을 주지 않는다는 원칙 |
| [알려진 제한](known-limitations.md) | 개발 snapshot의 경계 |

## 카탈로그·Fitness Card와 CLI

| 문서 | 내용 |
|---|---|
| [스키마 v0.1](schema-v0.1.md) | 카탈로그·카드·프로파일 보고서의 필드 규칙 |
| [스키마 버전 정책](schema-versioning.md) | 게시한 스키마 파일 고정, v0.2.0 변경 |
| [수집 가이드](collection-guide.md) | 제공처 메타데이터 파일을 카탈로그 초안으로 정규화 |
| [프로파일링 가이드](profiling-guide.md) | `kodfc profile`로 로컬 파일을 읽기 전용 분석 |
| [클린룸 튜토리얼](end-to-end-tutorial.md) | 수집 → 검증 → 프로파일 → 카드 초안을 새 환경에서 재현 |
| [로컬 처리 작업](local-workflow.md), [로컬 입력 계약](local-input-contract.md) | 워크벤치 이전의 CLI 기반 로컬 처리 흐름(2026-10) |

## 기여와 운영

| 문서 | 내용 |
|---|---|
| [기여 가이드](../CONTRIBUTING.md) | 기여 종류, 개발 환경, 규칙, PR 절차 |
| [현재 작업](current-work.md) | 작업 보드. 0절은 워크벤치 남은 일, 7절은 바로 가져갈 수 있는 일 |
| [권리 검토](dataset-rights-review.md) | 국내 공개데이터의 메타데이터·접근·외부 공개 조건(2026-09-16 확인) |
| [유지보수·보안 정책](maintenance-security-policy.md) | 역할과 연락 채널의 현재 상태(미지정)와 채울 기준 |
| [릴리스 체크리스트](release-checklist.md) | 배포 후보 검증 절차 |
| [변경 기록](../CHANGELOG.md) | 사용자에게 보이는 변경 |

## 설계와 결정 배경

| 문서 | 상태 |
|---|---|
| [재설계안: 에이전트 워크벤치](redesign-2026-11.md) | **채택(2026-11-24).** 지금 구조의 기준 |
| [로드맵 조정안](mcp-workflow-roadmap.md) | 2026-09-16 제안. 재설계안으로 범위를 좁혀 채택 |
| [문제별 Fitness 분석 설계](problem-fitness-assessment.md) | 2026-09-16 제안. `assess_fit`으로 일부 구현 |
| [기존 설계 재검토](existing-design-review.md) | 2026-09-16. 재설계 전 구상과 산출물 정리 |
| [여러 제공처 통합 가능성](multi-source-feasibility.md) | 2026-09-26 조사 |
| [설계 리뷰 후속](design-review-2026-10-15.md) | 2026-10-15 MCP 설계 리뷰 처리 현황 |
| [INNORIX 설치 파일 분석](innorix-agent-analysis.md) | 2026-09-26. 브라우저 연동 파일 전송 에이전트의 정적 분석 |

## 지원사업 gate와 증거

KoDFC는 2026-07-01~11-30 지원기간의 월별 수락 기준(gate)을 따로 검증합니다. 코드는
`src/kodfc/program/`에 있고, 워크벤치 사용과는 관계가 없습니다.

| 문서 | 내용 |
|---|---|
| [로드맵](roadmap.md) | 일정, 수락 기준, 결정 대기 항목 |
| [로드맵 구현 상태](roadmap-status.md) | 증거 기반 수치(2026-09-26 기준) |
| [readiness](roadmap-readiness.md) | 월별 gate 교차 검증 |
| [acceptance audit](acceptance-audit.md) | 사람 승인 기록으로 인정 수량을 세는 규칙 |
| [program evidence](program-evidence.md), [release evidence](release-evidence.md) | `evidence/program/` ledger 형식 |

## 2026-10 공개 목록 수집 PoC 기록

지난 작업의 기록입니다. 지금 진행 중인 일이나 재개 지시가 아닙니다.

| 문서 | 내용 |
|---|---|
| [최종 분석 보고서](final-analysis-report.md) | 메타데이터 131만여 건 통합과 MCP PoC 결과(2026-10-15) |
| [공개 목록 수집 PoC](public-inventory-poc.md) | 수집과 에이전트 조회 실행 기록 |
| [재개 작업표](resumed-work.md), [추후 과제](deferred-work.md) | F01~F12 범위와 완료 근거, 남긴 과제 |
| [출처 조사 등록부](source-research-register.md), [출처 조사 후속](source-research-followup.md) | 출처별 요약과 남은 확인 사항 |
| [2026-10 README](history/readme-2026-10.md) | 재설계 전 README |
