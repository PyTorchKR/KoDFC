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

`artifact_snapshot_integrity`는 artifact 검사 뒤 연결 카드 경로를 다시 열어 처음 읽은
파일 identity와 전체 상태가 유지됐는지 보고합니다. `checked_card_count`, 정렬된
`unstable_card_ids`, `is_valid`, `issue_count`, `issues`를 담으며, 불안정 카드는 Fitness Card
인정에서도 제외됩니다.

`acceptance_records`에는 다음 값이 있습니다.

- `path`: 항상 `acceptance/records.jsonl`
- `present`: 고정 파일이 실제로 있었는지 여부
- `checked_items`, `record_count`: 읽은 비어 있지 않은 행과 스키마가 유효한 고유 레코드 수
- `is_valid`, `issue_count`, `issues`: 파일·스키마·대조 검증 결과와 한국어 오류

`acceptance` 아래에는 네 카테고리가 있습니다.

- `catalog`: 공개 카탈로그 목표 후보
- `fitness_cards`: 사람 검토 Fitness Card 목표 후보
- `profile_reports`: 카드가 실제 분석 범위 또는 `local_profile` evidence를 주장한 보고서
- `pytorch_artifacts`: `loader_verified` 또는 `baseline_verified`를 주장한 카드의 예제

각 카테고리는 다음 값을 담습니다.

- `total_count`, `accepted_count`, `excluded_count`
- 정렬된 `accepted_ids`, `excluded_ids`
- 항목별 전체 `checks`와 통과하지 못한 조건만 모은 `reasons`

각 check의 `status`는 다음 셋 중 하나입니다.

- `passed`: 현재 메타데이터 또는 검증된 acceptance record로 조건을 확인했습니다.
- `failed`: 현재 메타데이터가 조건을 충족하지 않습니다.
- `not_verifiable`: 필요한 승인 레코드가 없거나 사용할 수 없어 사실을 추정할 수 없습니다.

제외 항목만 있는 것은 실행 오류가 아닙니다. 저장소 구조, acceptance record와 artifact
card snapshot이 모두 유효하면 종료 코드 `0`, 셋 중 하나에 문제가 있으면 JSON 보고서를
출력한 뒤 `1`을 반환합니다. 저장소 루트나 필수 카탈로그 메타데이터를 열 수 없는 실행
오류는 `2`입니다.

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

### Profile report

`profile_reports` 후보는 다음 조건을 모두 통과해야 인정됩니다.

- 카드의 `review.status`가 `in_review` 또는 `published`
- 카드의 `review.level`이 `local_profile` 또는 `baseline`
- 카드의 `data_profile.scope`가 `local_sample` 또는 `full_dataset`
- `review.evidence[type=local_profile].uri`가 하나 이상 존재
- URI가 `reports/profiles/<dataset-id>/` 아래의 정규화된 저장소 상대경로
- suffix가 `.json`, `.yaml`, `.yml` 중 하나이고 16MiB 이하의 일반 파일
- `profile-report` v0.1 스키마와 생성기와 동일한 집계·샘플링·중복 교차 불변식 검증 통과
- 보고서 `dataset_id`가 카드와 일치하고 `execution_environment`가 존재
- 공개 기본값인 `column_name_mode: sha256`, `label_value_mode: sha256` 사용
- 카드당 `local_profile` evidence가 16개 이하
- 같은 경로·파일 inode·`input_fingerprint`를 다른 evidence 또는 카드에서 중복 사용하지 않음

`local_profile` URI는 Repository API와 MCP 반환 전 의미 검증에서도 위 저장소 경로만
허용합니다. 외부 문서는 목적에 맞는 다른 evidence type이나 `references`에 기록해야 합니다.
보고서의 JSON/YAML 파싱·스키마·교차 불변식 오류나 내용은 audit JSON으로 복사하지 않고
고정된 실패 사유만 출력합니다.

`profile_reports.accepted_count`는 저장소에 연결된 **정적 artifact 조건**을 통과한 수량입니다.
사람 reviewer와 card owner 승인까지 포함한 최종 “실제 profile 카드” 수량이 아닙니다. 최종
목표 수량은 이 ID와 `fitness_cards` acceptance 및 별도 owner 승인 기록의 교집합으로
산정해야 하며, JSON `policy.artifact_acceptance_is_final_goal_count`도 `false`로 고정됩니다.

### PyTorch artifact

`pytorch_artifacts` 후보는 모든 artifact가
`examples/pytorch/<dataset-id>/` 아래의 정규화된 상대경로여야 합니다. `dataset`과
`dataloader` kind가 모두 필요하며 두 kind는 `.py` 일반 파일을 가리켜야 합니다. notebook,
baseline과 report도 kind별 허용 suffix를 사용해야 하며, 심볼릭 링크와 같은 경로·inode의
중복 사용은 거부합니다. 카드당 artifact는 32개로 제한하고 한도를 초과하면 어떤 artifact
callback도 실행하지 않은 채 제외합니다.

`pytorch.status: planned`인 카드도 연결한 artifact의 경로 안전성, kind별 suffix와 실제 일반
파일 존재 여부를 같은 방식으로 검사합니다. 다만 계획 상태는
`PYTORCH_VERIFIED_STATUS`에서 실패하므로 목표 후보 수량에는 포함하지 않습니다.

audit는 Python 파일을 import하거나 실행하지 않고 내용도 읽지 않습니다. 카드의
`tested_environments`에 CPU 선언이 있는지는 정적으로 확인하지만 실제 CPU 실행 성공은
추론하지 않습니다. 따라서 `PYTORCH_CPU_EXECUTION`은 별도 실행 증거 형식이 도입될 때까지
`not_verifiable`이며 해당 목표 후보는 보수적으로 제외됩니다.

## 안전 경계

audit는 읽기 전용입니다. 저장소 루트, `acceptance` 디렉터리와 `records.jsonl`을 고정
descriptor로 열고 각 단계에서 심볼릭 링크를 거부합니다. 파일은 최대 8MiB, UTF-8 JSONL,
문서 깊이 32단계로 제한합니다. 읽는 동안 파일 identity가 바뀌면 거부합니다. record 파일은
nonblocking으로 연 뒤 일반 파일인지 확인하므로 writer가 없는 FIFO도 audit를 대기시키지
못합니다.

artifact 검사도 기존 Repository API와 같은 고정 디렉터리 descriptor 및 심볼릭 링크 거부
규칙을 사용합니다. audit가 읽는 텍스트는 다음으로 제한됩니다.

- `catalog/datasets.jsonl`, `catalog/sources.yaml`, `catalog/taxonomy.yaml`
- 카탈로그 `card_path`로 연결된 `cards/` 아래 YAML 또는 JSON 카드
- `acceptance/records.jsonl`
- 안전한 `local_profile` evidence가 연결한 `reports/profiles/<dataset-id>/` 아래 JSON/YAML
  집계 보고서

PyTorch artifact는 고정 루트 FD에서 no-follow·nonblocking 방식으로 열어 일반 파일과
inode만 확인하고 내용은 읽지 않습니다. profile report도 nonblocking open 뒤 일반 파일임을
확인하므로 FIFO가 audit를 대기시키지 못합니다. 절대경로, `..`, 역슬래시, 비정규화 경로,
잘못된 suffix, symlink와 읽는 중 바뀐 profile snapshot은 거부합니다. artifact 검사 뒤 카드
경로를 같은 방식으로 다시 열어 처음 읽은 inode와 일치하는지도 확인합니다. 원본 데이터와
보고서의 `input_path`, acceptance record의 PR URL은 열지 않고 외부 URL도 요청하지 않습니다.

Python API에서는 같은 판정을 다음과 같이 얻습니다.

```python
from pathlib import Path

from kodfc import DatasetCatalogService, RepositoryConfig

service = DatasetCatalogService(RepositoryConfig(repository_root=Path(".")))
report = service.audit_repository()
payload = report.as_dict()
profile_ids = report.artifacts.profile_reports.as_dict()["accepted_ids"]
pytorch_exclusions = report.artifacts.pytorch_artifacts.excluded
```
