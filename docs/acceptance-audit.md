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

`acceptance` 아래에는 일곱 카테고리가 있습니다.

- `catalog`: 공개 카탈로그 목표 후보
- `fitness_cards`: 사람 검토 Fitness Card 목표 후보
- `profile_reports`: 카드가 실제 분석 범위 또는 `local_profile` evidence를 주장한 보고서
- `pytorch_artifacts`: `pytorch.status`가 `planned`, `loader_verified`, `baseline_verified` 중
  하나인 카드의 예제. `planned` 카드도 후보(`total_count`)로 검사하지만
  `PYTORCH_VERIFIED_STATUS` 실패로 항상 `excluded`에 남습니다.
- `profile_execution`: 같은 입력으로 만든 독립 실행 보고서 두 건의 재현성 증거
- `large_profile_execution`: 같은 입력의 대규모 profile 두 건과 제한 내 자원 사용 증거
- `pytorch_execution`: 합성 fixture와 승인된 실제 데이터 범위의 CPU 실행 증거

같은 객체에는 카테고리가 아닌 보조 map 두 개도 있습니다. `pytorch_execution_source_commits`와
`pytorch_execution_repository_urls`는 수락된 `pytorch_execution` 항목의 dataset ID를 각각 실행
source commit SHA와 저장소 URL에 대응시키며, 수락된 항목이 없으면 빈 객체입니다.
`kodfc evidence readiness`는 이 두 map을 읽어 최신 monthly manifest·원격 CI matrix와 commit과
저장소가 같은 PyTorch 예제만 로드맵 수량으로 셉니다.

최상위 `final_goal_intersections`는 정적 artifact 수량을 최종 목표로 오인하지 않도록 다음
교집합을 직접 출력합니다.

- `profile_cards`: Fitness Card acceptance ∩ `published` ∩ 정적 profile artifact ∩
  동일 입력 2회 재현성
- `large_profile_executions`: Fitness Card acceptance ∩ `published` ∩ 정적 profile artifact ∩
  제한 내 대규모 동일 입력 2회 실행
- `pytorch_cpu_examples`: Fitness Card acceptance ∩ `loader_verified`/`baseline_verified` ∩
  정적 PyTorch artifact ∩ 합성+승인 범위 CPU 실행

각 항목은 로드맵 `target_count`, 현재 `accepted_count`, `remaining_count`, 정렬된 ID와
교집합에 사용한 각 증거 집합을 함께 표시합니다.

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
받거나 검색하지 않습니다. 한 행은 한 `dataset_id`의 `catalog`, `fitness_card`,
`profile_execution`, `large_profile_execution`, `pytorch_execution` scope 하나를
나타냅니다. 동일한 `dataset_id`와 `scope` 조합은 중복될 수 없습니다.

카탈로그 검토 예시는 다음과 같습니다.

```json
{"schema_version":"0.1.0","dataset_id":"example-korean-text","scope":"catalog","assertions":{"status":"indexed","official_source_url":"https://example.com/datasets/korean-text","verified_at":"2026-08-05","reviewer":"human-reviewer"},"provenance":{"owner":"catalog-owner","approved_at":"2026-08-06T09:00:00+09:00","evidence":{"kind":"pull_request","reference":"https://github.com/pytorchkr/KoDFC/pull/123","description":"공식 출처 대조와 상태 승격 검토"}}}
```

Fitness Card 검토 예시는 다음과 같습니다.

```json
{"schema_version":"0.1.0","dataset_id":"example-korean-text","scope":"fitness_card","assertions":{"status":"in_review","reviewer":"human-card-reviewer","reviewed_at":"2026-08-05"},"provenance":{"owner":"card-review-owner","approved_at":"2026-08-06T10:00:00+09:00","evidence":{"kind":"pull_request","reference":"https://github.com/pytorchkr/KoDFC/pull/123","description":"카드 근거와 한계 검토 승인"}}}
```

실행 scope의 전체 형식은 길이가 크므로 예시 레코드를 golden ledger에 넣지 않습니다.
`profile_execution.assertions`에는 canonical `repository_url`, 실제 local Git object인
`source_commit_sha`와 정확히 두 run을 기록합니다. 각 run에는 `report_path`, `report_sha256`,
`executed_at`, 안전한 `kodfc profile` 명령, 실행환경, `input_fingerprint`, 집계 결과의
`aggregate_sha256`과 `resource_usage`를 기록합니다. `large_profile_execution`도 같은 run
형식을 사용하지만 일반 profile 목표와 별도 scope로 승인합니다.
`pytorch_execution.assertions.runs`에는 정확히 두
`pytorch-run-report`의 상대경로·SHA-256, 공개 CI run URL과 40자 lowercase source commit
SHA를 기록합니다. 모든 execution scope는 사람 `reviewer`, `reviewed_at`과 공통 owner·PR 승인
provenance가 필수입니다. PR은 숫자 ID가 있는 실제 pull/merge request 형태의 HTTPS URL이어야
하며 `example.com` 같은 예약 예시 host는 증거로 인정하지 않습니다.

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
- 공식 URL은 인증정보 없는 공개 HTTP(S) URL이고 PR reference는 실제 review 형태의 공개
  HTTPS URL입니다.

Fitness Card 레코드는 다음 조건을 모두 만족해야 합니다.

- `assertions.status`가 현재 카드의 `in_review` 또는 `published` 값과 정확히 같습니다.
- `assertions.reviewed_at`이 현재 `review.reviewed_at`과 같습니다.
- `assertions.reviewer`가 현재 `review.reviewers`에 정확히 포함됩니다.
- reviewer와 owner가 비어 있지 않은 사람 식별자이며 승인 날짜가 검토일보다 빠르지 않습니다.
- PR reference가 실제 review 형태의 공개 HTTPS URL입니다.

`codex`, `claude`, `chatgpt`, `copilot`, `dependabot`, `bot`, `automation`, `automated` 또는
`ai-assisted`처럼 자동화를 나타내는 토큰이 든 reviewer나 owner는 사람 검토 증거가 될 수 없습니다.
`ci`, `agent`, `assistant`, `actions`처럼 사람 ID의 일부일 수도 있는 짧은 토큰은 식별자 전체가
그런 토큰과 `github`·`release` 같은 일반 서비스 단어로만 이루어진 경우에만 자동화로 봅니다.
따라서 `github-actions`와 `ci`는 거부하고 `ci-park`은 사람으로 인정합니다. 판정 규칙은 `kodfc.identities` 한 곳에 있으며 acceptance record,
program evidence, 원격 CI matrix와 release ledger가 같은 토큰 목록과 같은 이름 정규화(NFKC,
대소문자, 연속 공백)를 씁니다. 날짜만 적는 필드는 KST 날짜로 해석하고, 승인 시각은 어떤
offset으로 적혔든 KST로 옮겨 그 날짜와 비교합니다. 문자열 앞부분을 자르지 않으므로 같은 순간을
UTC와 KST로 적은 기록의 선후가 뒤바뀌지 않습니다. status 문자열만 변경하거나
카드에 다른 사람 이름이 하나 있다는 이유만으로 acceptance record의 자동화 reviewer를
인정하지 않습니다.

레코드 스키마 오류, 중복 `(dataset_id, scope)`, 카탈로그에 없는 ID, 현재 값과 불일치는
`acceptance_records.issues`에 보고되고 해당 레코드는 수량에서 제외됩니다. JSONL에 구문,
스키마, 중복 또는 알 수 없는 ID 문제가 있으면 모호한 부분 승인 대신 파일의 모든 레코드를
사용하지 않습니다.

Profile 실행 레코드는 두 JSON 보고서를 `reports/profiles/<dataset-id>/` 아래에서 다시 읽어
다음을 모두 대조합니다.

- 서로 다른 보고서 경로·시각·파일 inode와 현재 보고서 바이트의 SHA-256
- 보고서의 `reproduction_command`, `execution_environment`, `input_fingerprint`,
  `dataset_id`가 ledger 선언과 정확히 일치
- 두 run의 명령과 실행환경이 정확히 같고, 보고서의 입력·샘플링·제한·공개 모드로 다시 만든
  canonical 명령과 일치
- canonical 명령은 알려진 옵션만 정해진 순서로 사용하고 `--allowed-root .` 및 입력 앞의
  종단 `--`를 강제합니다. 상대 파일명의 셸 메타문자는 `shlex.join` 인용으로 보존합니다.
- 두 보고서의 입력 fingerprint가 같고 실행 메타데이터를 제외한 모든 집계 결과가 같음
- ledger의 `aggregate_sha256`이 실제 정규 JSON 집계 SHA-256과 같음
- 공개 해시 모드이며 두 보고서 모두 현재 카드의 서로 다른 `local_profile` evidence에 연결됨
- `source_commit_sha`가 실제 local Git commit object이고, 두 보고서와 현재 Fitness Card의
  정확한 경로·바이트 SHA-256이 그 commit의 Git blob과 일치함
- 승인 PR의 origin·repository 경로가 canonical `repository_url`과 같음
- 각 run에 `duration_seconds`, `peak_memory_bytes`, `temporary_disk_bytes`가 구조화되어 기록됨

`report_sha256`은 저장된 UTF-8 파일 바이트의 SHA-256입니다. `aggregate_sha256`은 보고서에서
`schema_version`, `tool_version`, `dataset_id`, `execution_environment`, `input_fingerprint`,
`input_path`, `reproduction_command`를 제외하고, 나머지 객체를 key 정렬·공백 없는 UTF-8
JSON으로 직렬화한 바이트의 SHA-256입니다. 두 값 모두 `sha256:<64 lowercase hex>` 형식입니다.
보고서나 카드가 source commit에 추적되지 않았거나 commit 이후 바뀌었으면 현재 파일의
ledger SHA-256이 맞더라도 실행 acceptance에서 제외합니다. `repository_url`과
`source_commit_sha`는 월별 최신 manifest 및 원격 CI matrix와 다시 교차하므로, 다른 저장소나
과거 commit에서 승인한 profile은 로드맵 `local_profiles`·최종 profile·대규모 profile 수량에
포함되지 않습니다.

`large_profile_execution`은 위 조건을 모두 재사용하되 일반 `profile_execution` 수량과
분리합니다. 두 실제 보고서가 각각 `total_size_bytes >= 1,073,741,824` 또는
`record_count >= 1,000,000`을 만족해야 합니다. 각 run은 `duration_seconds <= 3600`,
`peak_memory_bytes <= 8,589,934,592`, `temporary_disk_bytes <= 8,589,934,592`여야 합니다.
규모는 ledger 선언이 아니라 다시 읽은 실제 profile report 값으로 판정합니다. 최종 목표
1건은 `final_goal_intersections.large_profile_executions`에서만 계산하며 일반 profile 카드
목표 3건의 달성 수치와 합치지 않습니다.
두 보고서의 실제 집계가 각 문서에 선언된 파일·전체 바이트·개별 파일 바이트·레코드
한도를 넘으면 profile-report 불변식 검증에서 제외되므로 규모 목표에도 포함되지 않습니다.

PyTorch 실행 레코드는 `reports/pytorch-runs/<dataset-id>/` 아래 정확히 두 JSON 보고서를
읽습니다. 한 건은 `synthetic_fixture`, 다른 한 건은 `authorized_local_sample` 또는
`authorized_full_dataset`이어야 합니다. `redistributable_fixture`만 두 번 실행한 결과는
승인된 실제 데이터 실행을 대신하지 않습니다. 두 보고서는 `pytorch-run-report` 스키마와
교차 불변식을 통과하고, 현재 카드가 `loader_verified` 또는 `baseline_verified`이며,
Dataset/DataLoader 상대경로와 SHA-256이 현재 카드·source 파일과 모두 일치해야 합니다.
두 run은 CPython 3.12.x에서 실행되어야 하며 PyTorch·CPU 값은 각각 카드의 같은
`tested_environments` 항목과 일치해야 합니다. PyPy, CPython 3.11·3.13 실행 보고서는
일반 패키지 tested matrix와 별개로 CPU 실행 acceptance에 포함하지 않습니다. task별 label
이름, 기대값과 실제 관측값을 담은 label mapping은 두 run에서 같고 카드의
`supported_tasks` 전체와 정확히 대응해야 합니다.

`execution.observed_batch_size`는 보고서에 보존한 실제 batch 크기이며 모든 tensor의 첫
차원과 같아야 합니다. 각 label은 `tensor_name`으로 `execution.tensors`의 실제 output을
참조합니다. 참조된 tensor에는 `value_kind`와 공개 가능한 `observed_values`가 필요하고,
dtype은 boolean·integer·floating 종류와 일치해야 합니다. 한 task가 한 output tensor에
연결한 label 관측값의 합집합은 그 tensor의 관측값 전체와 같아야 하므로, 존재하지 않는
tensor·잘못된 batch 차원·dtype·누락된 값으로 label mapping을 통과시킬 수 없습니다.

승인 run의 구조화된 `authorization`은 `confirmed: true`, acceptance owner와 같은 authority,
같은 실제 PR URL, 실제 입력과 같은 fingerprint를 요구합니다. ledger와 두 보고서의 40자
commit SHA가 모두 같아야 하며, 두 보고서의 CI URL은 ledger와 일치하는 서로 다른 실제 CI
run HTTPS URL이어야 합니다. ledger와 보고서의 `repository_url`은 CI와 승인 PR의 origin 및
repository 경로와 같아야 합니다. source SHA-256은 저장된 UTF-8 Python 파일 바이트를 그대로
사용하고, 현재 파일뿐 아니라 기록한 local Git commit의 같은 경로 blob과도 대조합니다.
commit object 또는 `.git` metadata가 없으면 구조 상태는 별도로 보고하되 CPU 실행 수량은
0건입니다. URL의 외부 진위와 사람 신원 확인은 여전히 Git review 책임입니다.

두 PyTorch run과 profile 재현 run은 RFC 3339 문자열이 아니라 UTC instant 기준으로 달라야
합니다. 승인 run의 label 이름과 mapping·output tensor 관측값은 full SHA-256 또는
`opaque:label-<positive integer>` 형태만 허용하며 raw string·number·boolean·null은 허용하지
않습니다. 보호 식별자는 실제 값을 공개하지 않으므로 `value_kind`와 tensor dtype의 일치,
mapping과 tensor 양쪽에 기록된 보호 식별자의 일치만 검증합니다. 합성 run은
`redaction.label_values: synthetic`으로 합성 값임을 명시할 수 있습니다. 모든 증거 JSON에서
NaN·Infinity 및 유한 범위를 넘는 수치는 거부합니다.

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
- `local_profile` evidence의 lowercase SHA-256이 현재 UTF-8 보고서 바이트와 일치
- `profile-report` v0.1 스키마와 생성기와 동일한 집계·샘플링·중복 교차 불변식 검증 통과
- 보고서 `dataset_id`가 카드와 일치하고 `execution_environment`가 존재
- 공개 기본값인 `column_name_mode: sha256`, `label_value_mode: sha256` 사용
- 카드당 `local_profile` evidence가 16개 이하
- 같은 경로·파일 inode·`input_fingerprint`를 다른 evidence 또는 카드에서 중복 사용하지 않음

`local_profile` URI는 Repository API와 MCP 반환 전 의미 검증에서도 위 저장소 경로만
허용합니다. 외부 문서는 목적에 맞는 다른 evidence type이나 `references`에 기록해야 합니다.
보고서의 JSON/YAML 파싱·스키마·교차 불변식 오류나 내용은 audit JSON으로 복사하지 않고
고정된 실패 사유만 출력합니다. 카드 생성 뒤 내용이 교체된 보고서는 스키마가 계속
유효하더라도 `PROFILE_REPORT_SHA256` 실패로 정적·최종 acceptance에서 제외합니다.

`profile_reports.accepted_count`는 저장소에 연결된 **정적 artifact 조건**을 통과한 수량입니다.
사람 reviewer와 card owner 승인까지 포함한 최종 “실제 profile 카드” 수량이 아닙니다.
최종 수량은 `final_goal_intersections.profile_cards`에서 공개 카드·사람 승인·정적 보고서·
동일 입력 2회 재현성의 교집합으로 산정하며, JSON
`policy.artifact_acceptance_is_final_goal_count`도 `false`로 고정됩니다.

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

정적 artifact audit는 Python 파일을 import하거나 실행하지 않고 내용도 읽지 않습니다. 카드의
`tested_environments`에 CPU 선언이 있는지는 정적으로 확인하지만 실제 CPU 실행 성공은
추론하지 않습니다. 따라서 정적 `PYTORCH_CPU_EXECUTION` check는 계속 `not_verifiable`입니다.
별도 `pytorch_execution` 판정만 현재 Dataset/DataLoader source를 실행하지 않고 읽어 digest를
대조하며, 합성+승인 범위 CPU 보고서와 사람 승인까지 확인한 ID만 최종 교집합에 넣습니다.

`pytorch-run-report`는 CPython 3.12.x와 정확한 PyTorch/platform/release/architecture,
`device: cpu`,
입력 fingerprint와 파일·레코드 수, Dataset/DataLoader 경로·SHA-256, 배치 수·크기·표본 수,
실제 관측 batch 크기, tensor shape/dtype/device/value contract, output tensor에 직접 연결된
label mapping, authorization, commit SHA와 필수 성공 check를 기록합니다. redaction 선언은
원본 레코드, 절대경로, hostname, 환경 변수와 stdout이 모두 포함되지 않았음을 명시해야
합니다.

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
- 실행 ledger가 연결한 `reports/profiles/<dataset-id>/` 아래 JSON 재현 보고서와
  `reports/pytorch-runs/<dataset-id>/` 아래 JSON CPU 실행 보고서
- 실행 보고서와 현재 카드가 모두 가리키는
  `examples/pytorch/<dataset-id>/` 아래 Dataset/DataLoader Python source

정적 PyTorch artifact는 고정 루트 FD에서 no-follow·nonblocking 방식으로 열어 일반 파일과
inode만 확인합니다. 실행 ledger가 있을 때만 Dataset/DataLoader source를 같은 경계에서 읽어
SHA-256을 대조하며 import·실행하지 않습니다. profile과 run report도 nonblocking open 뒤 일반 파일임을
확인하므로 FIFO가 audit를 대기시키지 못합니다. 절대경로, `..`, 역슬래시, 비정규화 경로,
잘못된 suffix, symlink, 과대 파일과 두 번 읽는 사이 identity가 바뀐 snapshot은 거부합니다.
artifact 검사 뒤 카드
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
final_profile_ids = report.execution_evidence.final_profile_cards.accepted_ids
final_large_profile_ids = report.execution_evidence.final_large_profile_executions.accepted_ids
final_cpu_ids = report.execution_evidence.final_pytorch_cpu_examples.accepted_ids
```
