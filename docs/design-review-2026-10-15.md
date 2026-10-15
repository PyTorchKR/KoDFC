# 설계 리뷰 후속 현황 (2026-10-15)

MCP 적합성 중심 설계 리뷰에서 도출한 수정 사항의 처리 현황이다. 우선순위는 P0(정확성),
P1(에이전트·MCP 활용이나 확장을 막는 설계), P2(개선)다.

## 처리한 항목

| 항목 | 내용 | 근거 |
|---|---|---|
| P0-1 | 검색 `limit` 기본값이 `--max-results`보다 커서 인자 없는 검색이 실패 | `59f054c` |
| P0-2~4 | workflow 이벤트 상한 초과로 작업 영구 손상, 죽은 worker 취소 불가, `status` 동시 읽기 오탐 | `59f054c` |
| P1-4 | MCP 응답 계약 v0.2: 출력 스키마, 인자 설명·enum, 구조화 오류, 요약 보기·페이지 필드 | `61b9ad3` |
| P1-2 | `CatalogBackend` Protocol과 공통 검색 인자 검증, 비공개 helper 교차 import 제거 | 이번 변경 |
| P1-5 | `domain`·`status`·`has_card` 필터(두 백엔드·MCP·CLI) | 이번 변경 |
| P1-3 | 새 수집 색인의 FTS5 trigram 검색(3자 이상), 기존 색인 호환 | 이번 변경 |
| P1-7 | `workflow plan --inventory-index`, 읽기 전용 `local-input-template` 리소스, prompt 안내 | 이번 변경 |
| P1-10 | workflow 실패 코드 기록, `list`·`result` 명령, 작업 실행기 표와 `--action` | 이번 변경 |
| P1-8 | MCP 서버 기동 시 수락·증거·수집기 모듈을 불러오지 않음(kodfc 모듈 38 → 19) | 이번 변경 |
| P1-1·6·9 | 아래 "스키마를 바꾼 항목" | 이번 변경 |

## 스키마를 바꾼 항목

처음 정리에서 결정 사항으로 남겼던 세 항목도 같은 날 구현했다. 세부 규칙은
[스키마 버전 정책](schema-versioning.md)에 있다. 결정이 필요했던 부분은 아래처럼 보수적으로
정했다.

| 항목 | 구현 | 정한 내용 |
|---|---|---|
| P1-9 버전 정책 | 스키마별 semver와 버전별 파일·`$id`, 문서 선언 버전으로 검증, `get_schema`·`schema show`의 버전 인자 | 0.1.0 파일 동결. 호환되지 않는 변경은 새 minor 버전 파일로만 추가 |
| P1-6 근거 구분 | catalog `access`·`license.basis`, card 판정·관찰·발견 `basis`, `subject` 해시와 `CARD_STALE`, `published`의 사람 reviewer, `recommended` 빈 배열 허용, 0.2.0 카드 초안 | 제공처 문서만 근거인 `verified`는 `not_verified`로 낮춤. `reviewer_checked`는 자동으로 붙이지 않음 |
| P1-1 계층 분리 | catalog `tier`, 빈 분류(미분류), `provider_metadata`, `tier` 필터, 색인 생성 시 0.2.0 변환 | 계층은 추정하지 않고 변환 인자로 지정. 자리표시 분류는 `inventory`에서만 빈 배열로 바꿈 |

저장소의 catalog 3건(`curated`)과 AIHub 카드 2건은 0.2.0으로 변환했다. 두 카드의
`access`·`documentation`은 `not_verified`로 낮아졌다.

### 17개 서버 통합 실행

- F02 완료 보고서의 516개 snapshot을 `--migrate-tier inventory`로 변환해 FTS5 검색 표를 포함한
  색인 하나(1,311,959개)를 만들었다. 실행 환경의 호출 시간 제한 때문에 색인 생성을 이어서
  만들 수 있게(`--resume`, `--time-budget`) 바꿔 나눠 실행했다.
- 이전 17개 서버의 모든 항목을 새 색인과 대조해 누락 0건·합계 일치를 확인했다.
- 프로젝트 `.codex/config.toml`을 서버 하나로 바꾸고 이전 설정은 보존했다.
- 생성 중 발견한 결함도 고쳤다. 중단된 실행이 빈 검색 표만 남기면 이어서 만들 때 그대로 완료
  처리되던 문제를 막기 위해 표 삭제·생성을 한 트랜잭션으로 묶고, 완료 전과 색인을 열 때
  검색 표 행 수를 항목 수와 대조한다.
- 수집기는 계속 0.1.0 항목을 만든다. 0.2.0 계층은 변환 시 명시한다.

## 남은 P2

스키마와 코드의 규칙 중복(출처 ID 길이, `card_path` 검사 4곳, enum 복제),
`get_catalog_status`의 매 호출 카드 재파싱, YAML 날짜 자동 변환, `_has_dataset_issues`의
접두어 매칭, `collectors/ids.py`의 `{source}-{id}` 충돌 가능성, evidence 모듈의 helper 복제,
`operation_contract`·`standard_contract` 중복, PoC 스크립트의 도구 수 하드코딩, 사이트별 URL
예외 하드코딩, CLI 검증 명령의 `--json` 부재가 남아 있다.

## 확인된 환경 이슈

이 VM의 전체 테스트 실행에서 `test_archive_hash_and_layout_share_one_descriptor_during_path_swap`이
간헐적으로 실패한다. 변경 전 HEAD 트리에서도 같은 실패가 재현되며 단독 실행 40회는 모두
통과했다. 이번 변경과 무관하다.
