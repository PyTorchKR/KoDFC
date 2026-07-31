# Acceptance audit

`kodfc repository audit`는 기존 `repository status`의 구조적 무결성 수치와 로드맵의 공개
목표 인정 수량을 분리합니다. 명령은 카탈로그와 연결 카드의 ID를 정렬한 결정적 JSON으로
출력하며, 인정하지 못한 항목에는 모든 미충족 조건과 이유를 표시합니다.

```bash
uv run kodfc repository audit --repository-root .
```

## 출력 구조

최상위 `structural_status`는 `repository status`와 같은 데이터셋·연결 카드·유효 카드 수 및
무결성 문제를 담습니다. `acceptance_records`는 고정 경로의 승인 레코드 파일 상태를
담습니다.

- `path`: 항상 `acceptance/records.jsonl`
- `present`: 고정 파일이 실제로 있었는지 여부
- `checked_items`, `record_count`: 읽은 비어 있지 않은 행과 스키마가 유효한 고유 레코드 수
- `is_valid`, `issue_count`, `issues`: 파일·스키마·대조 검증 결과와 한국어 오류

`acceptance.catalog`와 `acceptance.fitness_cards`는 각각 다음 값을 담습니다.

- `total_count`, `accepted_count`, `excluded_count`
- 정렬된 `accepted_ids`, `excluded_ids`
- 항목별 전체 `checks`와 통과하지 못한 조건만 모은 `reasons`

각 check의 `status`는 다음 셋 중 하나입니다.

- `passed`: 현재 메타데이터 또는 검증된 acceptance record로 조건을 확인했습니다.
- `failed`: 현재 메타데이터가 조건을 충족하지 않습니다.
- `not_verifiable`: 필요한 승인 레코드가 없거나 사용할 수 없어 사실을 추정할 수 없습니다.

제외 항목만 있는 것은 실행 오류가 아닙니다. 저장소 구조와 acceptance record가 모두
유효하면 종료 코드 `0`, 둘 중 하나에 문제가 있으면 JSON 보고서를 출력한 뒤 `1`을
반환합니다. 저장소 루트나 필수 카탈로그 메타데이터를 열 수 없는 실행 오류는 `2`입니다.

## 고정 레코드 형식

audit는 저장소 루트 아래의 `acceptance/records.jsonl`만 읽습니다. 다른 경로를 인자로
받거나 검색하지 않습니다. 한 행은 한 `dataset_id`의 `catalog` 또는 `fitness_card` scope
하나를 나타냅니다. 동일한 `dataset_id`와 `scope` 조합은 중복될 수 없습니다.

카탈로그 검토 예시는 다음과 같습니다.

```json
{"schema_version":"0.1.0","dataset_id":"example-korean-text","scope":"catalog","assertions":{"status":"indexed","official_source_url":"https://example.com/datasets/korean-text","verified_at":"2026-08-05","reviewer":"human-reviewer"},"provenance":{"owner":"catalog-owner","approved_at":"2026-08-06T09:00:00+09:00","evidence":{"kind":"pull_request","reference":"https://github.com/example/project/pull/123","description":"공식 출처 대조와 상태 승격 검토"}}}
```

Fitness Card 검토 예시는 다음과 같습니다.

```json
{"schema_version":"0.1.0","dataset_id":"example-korean-text","scope":"fitness_card","assertions":{"status":"in_review","reviewer":"human-card-reviewer","reviewed_at":"2026-08-05"},"provenance":{"owner":"card-review-owner","approved_at":"2026-08-06T10:00:00+09:00","evidence":{"kind":"pull_request","reference":"https://github.com/example/project/pull/123","description":"카드 근거와 한계 검토 승인"}}}
```

정식 형식은 `schemas/acceptance-record.schema.json` 또는 다음 명령으로 확인합니다.

```bash
uv run kodfc schema show acceptance-record
```

`provenance.owner`, `approved_at`과 pull request `evidence.reference`는 누가 언제 어떤 Git
review에서 책임지고 승인했다고 저장소에 선언했는지 기록합니다. 이 필드는 전자서명,
조직 계정 확인 또는 외부 신원 인증을 제공하지 않습니다. 레코드 내용과 실제 PR 검토가
일치하는지 확인하고 병합할 최종 책임은 maintainer의 Git review에 있습니다.

## 실제 값 대조 규칙

스키마가 유효하다는 이유만으로 항목을 인정하지 않습니다. audit는 레코드를 현재
카탈로그와 카드 스냅샷에 다시 대조합니다.

카탈로그 레코드는 다음 조건을 모두 만족해야 합니다.

- `assertions.status`가 현재 catalog의 `indexed` 또는 `reviewed` 값과 정확히 같습니다.
- `official_source_url`이 현재 `source.dataset_url`과 같고
  `provenance.source_urls`에도 포함됩니다.
- `verified_at`이 현재 `provenance.last_verified_at`과 같습니다.
- reviewer와 owner가 비어 있지 않은 사람 식별자이며 승인 날짜가 확인일보다 빠르지 않습니다.
- 공식 URL과 PR reference가 인증정보 없는 공개 HTTP(S) URL입니다.

Fitness Card 레코드는 다음 조건을 모두 만족해야 합니다.

- `assertions.status`가 현재 카드의 `in_review` 또는 `published` 값과 정확히 같습니다.
- `assertions.reviewed_at`이 현재 `review.reviewed_at`과 같습니다.
- `assertions.reviewer`가 현재 `review.reviewers`에 정확히 포함됩니다.
- reviewer와 owner가 비어 있지 않은 사람 식별자이며 승인 날짜가 검토일보다 빠르지 않습니다.
- PR reference가 인증정보 없는 공개 HTTP(S) URL입니다.

`codex`, `bot`, `automation`, `automated` 또는 `ai-assisted`처럼 자동화를 나타내는 토큰만
기록한 reviewer나 owner는 사람 검토 증거가 될 수 없습니다. status 문자열만 변경하거나
카드에 다른 사람 이름이 하나 있다는 이유만으로 acceptance record의 자동화 reviewer를
인정하지 않습니다.

레코드 스키마 오류, 중복 `(dataset_id, scope)`, 카탈로그에 없는 ID, 현재 값과 불일치는
`acceptance_records.issues`에 보고되고 해당 레코드는 수량에서 제외됩니다. JSONL에 구문,
스키마, 중복 또는 알 수 없는 ID 문제가 있으면 모호한 부분 승인 대신 파일의 모든 레코드를
사용하지 않습니다.

## v0.1 판정 기준

카탈로그는 저장소 무결성, `indexed` 또는 `reviewed` 상태,
`provenance.last_verified_at`, 공식 1차 출처 대조와 catalog owner 승인 조건을 모두
요구합니다.

Fitness Card는 저장소 연결·스키마 무결성, `in_review` 또는 `published` 상태, 검토 범위,
비어 있지 않은 근거와 한계, 실제 사람 reviewer와 card review owner 승인을 모두 요구합니다.
8~10월 중간 gate에서는 `in_review`를 인정할 수 있지만 최종 `v0.1.0` 공개 수량은 audit
통과 항목 중 `published`만 별도로 확인해야 합니다.

레코드 파일이나 scope별 레코드가 없으면 audit는 이 조건을 `not_verifiable`로 보고
보수적으로 제외합니다. 현재 golden 카탈로그와 카드 초안에는 승인 레코드를 만들지
않으므로 사람 검토 목표 수량은 그대로 0입니다.

## 안전 경계

audit는 읽기 전용입니다. 저장소 루트, `acceptance` 디렉터리와 `records.jsonl`을 고정
descriptor로 열고 각 단계에서 심볼릭 링크를 거부합니다. 파일은 최대 8MiB, UTF-8 JSONL,
문서 깊이 32단계로 제한합니다. 읽는 동안 파일 identity가 바뀌면 거부합니다.

다음 파일만 읽습니다.

- `catalog/datasets.jsonl`, `catalog/sources.yaml`, `catalog/taxonomy.yaml`
- 카탈로그 `card_path`로 연결된 `cards/` 아래 YAML 또는 JSON 카드
- `acceptance/records.jsonl`

카드의 evidence URI, acceptance record의 PR URL, profile report 경로,
`pytorch.artifacts`와 원본 데이터 경로는 열거나 따라가지 않습니다. profile report와
PyTorch 예제의 수량 산정은 해당 연결·승인 스키마가 구현되기 전까지 이 audit의 범위가
아닙니다.

Python API에서는 같은 판정을 다음과 같이 얻습니다.

```python
from pathlib import Path

from kodfc import DatasetCatalogService, RepositoryConfig

service = DatasetCatalogService(RepositoryConfig(repository_root=Path(".")))
report = service.audit_repository()
payload = report.as_dict()
```
