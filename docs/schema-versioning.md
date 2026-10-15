# 스키마 버전 정책과 v0.2.0 변경

작성일: 2026-10-15. 설계 리뷰 P1-9(버전 정책), P1-6(제공처 진술과 검토 결과 구분),
P1-1(수집 목록과 큐레이션 계층 분리)의 구현 기준이다. 0.1.0 필드 규칙은
[스키마 v0.1](schema-v0.1.md)에 그대로 둔다.

## 버전 정책

- 스키마마다 독립적인 `schema_version`(semver)을 갖는다. 문서는 자신이 따르는 버전을
  `schema_version`에 적는다.
- 버전마다 별도 파일과 `$id`를 쓴다. 0.1.0은 기존 파일(`schemas/<이름>.schema.json`,
  `$id` `.../schemas/v0.1/...`)이고, 이후 버전은 `schemas/<이름>-<major.minor>.schema.json`,
  `$id` `.../schemas/v<major.minor>/...`이다. 등록부는 `kodfc.schema_store.SCHEMA_VERSIONS`다.
- **배포한 버전 파일은 바꾸지 않는다.** 0.x 동안 기존 문서를 거부하게 되거나 필드 의미가
  바뀌는 변경은 minor 버전을 올린 새 파일로만 추가한다. 의미가 같은 설명 보강은 예외다.
- 검증은 문서가 선언한 버전의 스키마로 한다. 지원하지 않는 버전은 다른 버전으로 추측해
  검증하지 않고 "지원하지 않는 schema_version" 문제로 보고한다.
- 이름만 지정한 조회(`kodfc schema show catalog`, MCP `get_schema`)는 최신 버전이다.
  `--schema-version`, MCP `version` 인자로 이전 버전을 조회한다.
- 이전 버전 문서는 계속 읽는다. 변환은 `kodfc catalog migrate`·`kodfc card migrate`나 색인
  생성 시 변환으로만 하며, 원본을 바꾸지 않고 새 파일을 만든다. 변환은 값을 추정하지 않는다.
- 0.1.0 기간에 같은 버전 번호로 들어간 호환되지 않는 변경(아래 v0.1 문서의 호환성 절)은
  기록으로 남기고, 이 정책 이후 0.1.0 파일은 동결한다.

| 스키마 | 지원 버전 | 최신 |
|---|---|---|
| `catalog` | 0.1.0, 0.2.0 | 0.2.0 |
| `fitness-card` | 0.1.0, 0.2.0 | 0.2.0 |
| 그 밖의 스키마 | 0.1.0 | 0.1.0 |

## 카탈로그 0.2.0

| 변경 | 내용 |
|---|---|
| `tier`(필수) | `inventory`(제공처 공개 목록을 옮긴 발견용 항목) 또는 `curated`(사람이 분류·검토 범위를 정한 항목). 추정하지 않고 변환·등록 시 명시 |
| 분류 배열 | `domains`·`modalities`·`tasks`·`languages`의 빈 배열은 미분류. `curated`는 각각 1개 이상 필요 |
| `provider_metadata` | 제공처 목록이 공개한 구조화 메타데이터 원문(최대 200키). KODFC 검토 결과가 아님. 검색어 대상에 포함 |
| `access.basis`, `license.basis`(필수) | `provider_declared`·`reviewer_checked`·`unknown`. `reviewer_checked`는 `provenance.last_verified_at`이 필요하고 `inventory` 항목에는 쓸 수 없음 |

## Fitness Card 0.2.0

| 변경 | 내용 |
|---|---|
| `subject`(필수) | 카드가 기준으로 삼은 `dataset_id`, 카탈로그 `schema_version`, 항목 SHA-256(`card_path`·`$schema` 제외 정렬 JSON). 현재 항목과 다르면 저장소 상태 문제와 `CARD_STALE` 오류 |
| `basis`(필수) | `access`·`usage_rights`·`documentation`·`quality_signals`에 `provider_declared`·`reviewer_checked`·`measured`·`not_assessed`. `verified`·`partially_verified`는 `reviewer_checked`나 `measured`만 가능. `not_assessed` 근거는 `not_assessed`·`not_applicable` 판정만 가능 |
| 관찰·발견 `basis`(필수) | `data_profile.observations[]`, `quality_signals.findings[]`에 `provider_declared`·`reviewer_checked`·`measured` |
| `use_cases.recommended` | 빈 배열 허용. 근거가 없으면 추천을 만들지 않음 |
| `published` | `reviewers` 1명 이상, 모두 사람이어야 함(자동화 식별자 거부) |

`kodfc card init`의 초안은 0.2.0이다. 카탈로그에서 옮긴 접근·이용조건은 `not_verified` +
`provider_declared`(값이 `unknown`이면 `not_assessed`)이며 권장 활용처는 비워 둔다.

## 변환 규칙(0.1.0 → 0.2.0)

카탈로그(`kodfc catalog migrate INPUT --tier inventory|curated --output NEW`):

- `tier`는 인자로만 정한다.
- `inventory`에서만 수집기 자리표시 값(`other` 한 개, 언어 `und` 한 개)을 빈 배열로 바꾼다.
  `curated`의 분류는 사람이 정한 값으로 보고 바꾸지 않는다.
- `description.ko` 첫 줄 뒤에 JSON 객체가 있으면 `provider_metadata`로 옮기고 첫 줄만 남긴다.
- `access.basis`는 `access.type`이 `unknown`이면 `unknown`, 아니면 `provider_declared`.
  `license.basis`는 이름·재배포·상업 이용·출처표기가 모두 미상이면 `unknown`, 아니면
  `provider_declared`. `reviewer_checked`는 자동으로 붙이지 않는다.

카드(`kodfc card migrate CARD --catalog CATALOG --output NEW.yaml`):

- 판정의 `basis`는 참조한 증거 유형에서만 정한다: `local_profile`·`baseline`·`public_sample`
  → `measured`, `reviewer_observation` → `reviewer_checked`, 그 밖의 문서 → `provider_declared`.
- 제공처 문서만 근거인 `verified`·`partially_verified`는 `not_verified`로 낮추고
  `review.limitations`에 기록한다. 증거 참조가 없으면 `not_assessed`로 둔다.
- `subject`는 지정한 카탈로그의 같은 `dataset_id` 항목으로 계산한다. 카탈로그를 먼저 변환한
  뒤 카드를 변환한다.

2026-10-15 저장소의 `catalog/datasets.jsonl` 3건은 `curated`로, AIHub 카드 2건은 0.2.0으로
변환했다. 두 카드의 `access`·`documentation`은 근거가 제공처 상세 페이지뿐이어서
`verified`·`partially_verified`에서 `not_verified`로 낮아졌다. 상태 승격은 없다.

## 수집 목록을 하나의 MCP 서버로 제공

수집 snapshot은 0.1.0 그대로 두고, 색인을 만들 때 0.2.0 `inventory` 항목으로 변환한다.
snapshot 지문 검증은 원본 기준이며 색인 manifest에 `catalog_migration`이 기록된다.

```bash
uv run python -m kodfc.inventory_index \
  --inventory-report reports/inventory/<보고서1>.json \
  --inventory-report reports/inventory/<보고서2>.json \
  --migrate-tier inventory \
  --output data/preview/<날짜>/inventory-index-v0.2
```

새 색인에는 FTS5 trigram 검색 표도 생긴다. 큰 색인은 한 번에 끝나지 않을 수 있으므로
`--time-budget 초`로 나눠 실행하고 같은 인자에 `--resume`을 붙여 이어 간다. snapshot마다,
검색 표는 5만 행마다 커밋하며, 이어 갈 때 계획(입력 지문·snapshot·변환 계층)과 이미 넣은
snapshot 지문을 다시 확인한다. 완료 manifest는 마지막에 쓰므로 그 전에는 MCP가 열지 않는다.
생성 계획과 완료 기록(`build_plan`, `build_snapshots`)은 생성 근거로 DB에 남는다.

**2026-10-15 실행 결과**: F02 완료 보고서 하나로 516개 snapshot, 1,311,959개 항목의 색인
`data/preview/2026-10-15/inventory-index-v0.2`(약 3.5GB)를 만들었다. 이전 17개 서버(색인 2개,
저장소 shard 15개)의 항목을 모두 대조해 누락 0건, 합계 일치를 확인했고 프로젝트
`.codex/config.toml`을 서버 하나로 바꿨다. 이전 설정은
`data/preview/2026-10-15/codex-config.17-servers.bak.toml`에 있다.
