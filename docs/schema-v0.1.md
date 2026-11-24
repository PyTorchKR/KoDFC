# KODFC 스키마 v0.1

> 2026-10-15부터 0.1.0 스키마 파일은 동결되었습니다. 카탈로그·카드의 최신 버전은 0.2.0이며
> 버전 정책과 변경 내용은 [스키마 버전 정책](schema-versioning.md)을 봅니다. 0.1.0 문서는 계속
> 검증·조회됩니다.

KODFC v0.1은 메타데이터 카탈로그 항목, Dataset Fitness Card와 로컬 프로파일
보고서를 서로 분리합니다.
카탈로그는 검색에 필요한 공통 사실을, 카드는 사람이 검토한 활용 적합성 정보와 분석
근거를 담습니다.

## 메타데이터 카탈로그

`schemas/dataset-catalog.schema.json`은 `catalog/datasets.jsonl`의 한 행을 검증합니다.

필수 영역은 다음과 같습니다.

| 영역 | 설명 |
|---|---|
| `schema_version` | 항목이 따르는 KODFC 스키마 버전. v0.1에서는 `"0.1.0"`으로 고정 |
| `dataset_id` | 이름이 바뀌어도 유지하는 KODFC 식별자 |
| `name` | 한국어·영어 중 하나 이상을 담는 다국어 텍스트 |
| `source` | 제공처 ID, 제공처명, 원본 데이터셋 주소 |
| `domains`, `modalities`, `tasks`, `languages` | 검색과 분류에 사용하는 표준 태그 |
| `access` | 회원가입·신청·승인 등 접근 절차와 공개 샘플 여부 |
| `license` | 확인된 라이선스와 재배포·상업 이용·출처 표기 조건 |
| `status` | 초안, 색인 완료, 검토 완료, 폐기 상태 |
| `provenance` | 수집일과 사실 확인에 사용한 공식 출처 |

`description`은 `name`과 같은 다국어 텍스트 형식의 선택 필드입니다. 스키마가 요구하지는
않지만 키워드 검색과 `card init` 초안의 요약에 사용하므로 기록하기를 권장합니다.

확인하지 못한 공개 샘플 여부와 라이선스 이름은 `null`, 재배포와 상업 이용
조건은 `unknown`으로 기록합니다. `public_sample_url`을 기록했다면 `sample_available`은
`true`여야 합니다.
알 수 없는 값을 임의로 긍정적인 상태로 추정하면 안 됩니다.

`card_path`는 저장소의 `cards/` 아래에 있는 YAML 또는 JSON 상대경로만 허용합니다.
절대경로, 상위 디렉터리(`..`), 역슬래시와 `cards/` 밖으로 향하는 심볼릭 링크는
Repository API에서 거부합니다.

## Dataset Fitness Card

`schemas/fitness-card.schema.json`은 YAML 또는 JSON 카드 한 개를 검증합니다.

### 검토 수준

`review.level`은 실제로 수행한 가장 높은 수준만 기록합니다.

| 값 | 의미 |
|---|---|
| `metadata` | 목록형 메타데이터만 확인 |
| `documentation` | 공식 설명, 이용 조건, 스키마 문서를 검토 |
| `public_sample` | 제공처가 공개한 샘플을 추가로 확인 |
| `local_profile` | 적법하게 받은 데이터를 로컬 도구로 분석 |
| `baseline` | PyTorch 로더 또는 베이스라인 실험까지 재현 |

높은 수준이 무조건 더 좋은 데이터셋이라는 의미는 아닙니다. 이는 데이터셋 품질이 아니라
KODFC 검토 범위를 나타냅니다.

### 근거

`review.evidence`의 각 항목에는 고유한 `id`가 있습니다. 카드의 다른 영역은
`evidence_refs`로 이 ID를 참조합니다. 예를 들어 접근 조건에 대한 판단은 공식 안내
문서를, 중복 비율은 로컬 프로파일링 리포트를 참조해야 합니다.

### 항목별 상태

접근성, 이용 조건, 문서화, 품질 신호는 다음 상태 중 하나를 사용합니다.

- `verified`: 현재 근거로 확인됨
- `partially_verified`: 일부만 확인됨
- `not_verified`: 확인을 시도했으나 근거가 부족하거나 불일치함
- `not_assessed`: 아직 검토하지 않음
- `not_applicable`: 해당 데이터셋에 적용되지 않음

이 상태는 등급이나 점수가 아닙니다. `summary`, `requirements`, `evidence_refs`와 함께
읽어야 합니다.

### 데이터 프로파일과 품질 신호

`data_profile.scope`에는 실제 분석 범위를 기록합니다. 샘플 분석 결과를 전체 데이터의
특성처럼 표현하지 않도록 `sample_strategy`와 `sample_size`를 함께 기록할 수 있습니다.

`quality_signals.findings`는 누락, 손상, 중복, 이상치, 클래스 불균형, 라벨 불일치,
스키마 불일치, 개인정보 위험 등의 **후보 신호**를 기록합니다. 자동화된 탐지 결과는
절대적 판정이 아니므로 사용한 방법과 근거를 반드시 포함합니다.

### PyTorch 활용성

`pytorch.status`는 다음 단계를 구분합니다.

- `not_assessed`
- `planned`
- `loader_verified`
- `baseline_verified`

검증한 Python·PyTorch 버전과 장치, 저장소 안의 로더·노트북·리포트 경로를 함께
기록합니다.

### 그 밖의 허용 값

위에서 나열하지 않은 enum 필드의 허용 값은 다음과 같습니다. 기준은 항상 스키마 파일이며,
목록에 없는 값은 검증에서 거부됩니다.

- `review.status`: `draft`, `in_review`, `published`, `needs_update`
- 카탈로그 `access.type`: `open`, `registration_required`, `application_required`,
  `approval_required`, `restricted`, `unknown`
- `data_profile.scope`: `not_assessed`, `metadata_only`, `public_sample`, `local_sample`,
  `full_dataset`
- `review.evidence[].type`: `source_documentation`, `public_sample`, `local_profile`,
  `baseline`, `reviewer_observation`, `other`
- `pytorch.artifacts[].kind`: `dataset`, `dataloader`, `notebook`, `baseline`, `report`,
  `other`
- `quality_signals.findings[].level`: `observation`, `caution`, `risk`

## 로컬 프로파일 보고서

`schemas/profile-report.schema.json`은 `kodfc profile`이 생성하는 집계 보고서를
검증합니다. 보고서에는 원본 레코드를 넣지 않고 다음 재현 정보를 기록합니다.

- 도구·스키마 버전과 입력 SHA-256 지문
- Python 구현·버전과 플랫폼·릴리스·머신 아키텍처 실행 환경
- 저장소 기여 보고서를 카탈로그에 연결하는 선택적 `dataset_id`
- 허용 루트 기준 상대 입력 경로와 지원 형식
- 파일·레코드·빈 값·오류 레코드 집계
- 결정적 샘플링 방식, 시드, 모집단과 분석 크기
- 열별 누락·빈 값·고유값 신호와 정확 중복 후보
- 적용한 파일·바이트·레코드·라벨·열 제한과 출력 형식에 맞는 재현 명령

라벨 값은 기본 `sha256` 모드로 치환합니다. 이는 익명화를 보장하지 않으며 공개
보고서의 우발적 노출을 줄이는 안전 기본값입니다. 실제 라벨을 포함하는 `plain` 모드는
명시적으로 선택한 로컬 JSON/YAML 출력에만 사용합니다. 열 이름과 명시적 라벨 열도
기본적으로 공개 식별자로 치환하며, 같은 입력을 재실행할 때 이 식별자를 원래 열에
결정적으로 대응시킵니다.

## Acceptance record

`schemas/acceptance-record.schema.json`은 로드맵 목표 수량에 사용할 사람 검토와 owner 승인
선언 한 건을 검증합니다. 저장 위치는 `acceptance/records.jsonl`로 고정되며 한 JSONL 행이
한 `dataset_id`의 `catalog`, `fitness_card`, `profile_execution`,
`large_profile_execution` 또는
`pytorch_execution` scope를 나타냅니다.

- `catalog` assertions는 승격 `status`, 공식 출처 URL, 확인일과 사람 reviewer를 요구합니다.
- `fitness_card` assertions는 검토 `status`, 카드에 기록된 사람 reviewer와 검토일을
  요구합니다.
- `profile_execution` assertions는 canonical repository URL, 실제 source commit과 동일 입력으로
  만든 두 profile run의 메타데이터, 보고서·집계 SHA-256 및 실행 시간·peak memory·temporary
  disk 사용량을 요구합니다.
- `large_profile_execution` assertions는 같은 run 형식에 실제 보고서 규모와 자원 상한을
  추가 적용하며 일반 profile 목표와 별도로 집계합니다.
- `pytorch_execution` assertions는 합성 fixture와 승인 데이터 CPU run 보고서의 상대경로,
  SHA-256, 공개 CI run URL과 40자 source commit SHA를 요구합니다.
- 공통 `provenance`는 책임 owner, 승인 시각과 pull request reference를 요구합니다.
- 알 수 없는 필드는 허용하지 않으며 `(dataset_id, scope)` 중복은 저장소 audit에서
  거부합니다.

스키마 검증은 형식만 확인합니다. `kodfc repository audit`는 URL, status, 날짜와 reviewer를
현재 카탈로그·카드 값에 다시 대조하고 자동화 식별자를 사람 증거로 인정하지 않습니다.
`provenance`는 저장소의 검토 선언이지 전자서명이나 외부 신원 인증이 아니며, 실제 PR과
일치하는지 확인할 최종 책임은 Git reviewer에게 있습니다. 자세한 형식과 안전 경계는
[acceptance audit 문서](acceptance-audit.md)를 참고하세요.

## 지원 프로그램 실행 증거

로드맵의 공식 adapter, 외부 사용자 검증, 월별 gate와 게시 릴리스는 카탈로그·카드
acceptance와 별도 스키마를 사용합니다.

| 스키마 이름 | 고정 파일 | 한 행의 의미 |
|---|---|---|
| `adapter-approval-record` | `evidence/program/adapter-approvals.jsonl` | snapshot·fixture·구현 SHA와 사람 승인 |
| `external-user-session` | `evidence/program/external-user-sessions.jsonl` | 독립 participant의 clean-room 검증 |
| `monthly-gate-manifest` | `evidence/program/monthly-gates.jsonl` | clean commit의 owner·명령 결과·누적 수량 |
| `release-publication-record` | `evidence/program/release-publications.jsonl` | 게시 tag·artifact·matrix·독립 승인 |
| `remote-ci-matrix-record` | `evidence/program/remote-ci-matrix.json` | 동일 commit의 4-cell 원격 CI와 사람 승인 |

네 JSONL과 원격 matrix는 선택적이며, 없으면 0건입니다.
`kodfc evidence status --repository-root .`는 고정
경로만 no-follow 방식으로 읽고 schema, 사람 identity, URL, artifact SHA와 월별 비감소를 함께
검사합니다. 공식 adapter와 외부 session은 실제 record가 없으면 코드나 계획이 존재해도 목표
수량에 포함되지 않습니다. ID만 바꾼 adapter·session 의미 증거 복제는 ledger 전체를
무효화하고, monthly gate 한 행이라도 무효면 최신 gate 월·수량은 제공하지 않습니다. 자세한
규칙은 [지원 프로그램 증거 문서](program-evidence.md)를 참고하세요.
원격 matrix와 현재 repository acceptance를 합친 월별 판정은
[로드맵 gate readiness](roadmap-readiness.md)를 참고하세요.

`external-user-session`은 단일 임의 command를 성공 세션으로 세지 않습니다.
저장소에 고정된 튜토리얼·합성 input SHA와
`collect → validate → profile → catalog link → card init → card validate` 순서,
출력 catalog·report·card 경로와 SHA를 모두 요구합니다.

## 버전 관리

`schema_version`은 현재 `0.1.0`입니다. 기존 필드를 제거하거나 의미를 바꾸는 변경은
새 버전에서 수행합니다. 필드 추가도 자동화된 소비자에게 영향을 줄 수 있으므로 스키마
변경 PR에서 예제, 검증 코드와 문서를 함께 수정해야 합니다.

### Catalog `sample_available` 호환성

2026-07-31부터 `access.sample_available`은 `boolean | null`입니다. 기존 `true`/
`false` 문서는 계속 유효하며, `null`은 공개 샘플 제공 여부를 공식 근거로 확인하지
못했음을 뜻합니다. 필드는 계속 필수이므로 소비자는 누락과 `null`을 혼동하지 않습니다.

`null`을 알지 못하는 이전 v0.1 스키마 사본은 새 수집 결과를 거부할 수 있으므로 저장소의
최신 스키마로 갱신해야 합니다. 기존 `false`는 실제 확인값인지 구 수집기의 기본값인지
자동으로 구분할 수 없으므로 일괄 변환하지 않고 출처를 재검토합니다. Python 공개 API의
`CatalogDefaults.sample_available`도 같은 의미를 따라 `bool | None`이며 기본값은 `None`입니다.

### Profile report 추가 필드 호환성

2026-07-31부터 생성기는 모든 새 보고서에 `execution_environment`를 기록하고,
`kodfc profile --dataset-id <id>`를 지정하면 `dataset_id`도 기록합니다. 두 필드는 기존
v0.1 문서를 계속 읽을 수 있도록 스키마에서 선택 필드로 추가했습니다. 따라서 이 필드가
없는 기존 `schema_version: 0.1.0` 보고서도 갱신된 스키마로 계속 검증됩니다.

새 선택 필드를 알지 못하는 이전 스키마 사본은 `additionalProperties: false` 때문에 새
생성 보고서를 거부할 수 있으므로, 검증기는 저장소에 포함된 최신 v0.1 스키마로 갱신해야
합니다. 저장소 acceptance 대상 보고서는 기존 문서 호환 여부와 별개로
`execution_environment`와 카탈로그에 일치하는 `dataset_id`를 모두 포함해야 합니다.
실행 환경에는 결정성을 해치는 실행 시각·호스트명·사용자명·절대경로를 넣지 않습니다.

2026-08-01 보안 의미 검증 변경으로 profile report의 파일 수, 전체 바이트, 개별 파일
바이트와 레코드 수는 각각 같은 문서의 `limits.max_files`, `max_total_bytes`,
`max_file_bytes`, `max_records` 이하여야 합니다. 필드 형태와 `schema_version`은 바뀌지
않지만, 이전 검증기가 허용했던 선언 한도 초과 문서는 최신 검증기에서 거부됩니다. 기존
보고서는 실제 실행에 적용한 한도를 정확히 기록해 다시 생성해야 하며, 수량을 맞추기 위해
한도만 사후 확대해서는 안 됩니다.

### 로컬 artifact 의미 검증 호환성

2026-08-01부터 v0.1 JSON Schema를 통과하더라도 카드의 로컬 artifact 참조가 저장소 경로
규칙을 위반하면 카드 검증, Repository API와 MCP 반환에서 거부합니다.
`review.evidence[type=local_profile].uri`의 문자열 값은
`reports/profiles/<dataset-id>/` 아래 JSON/YAML 상대경로여야 하고,
같은 evidence의 `sha256`에는 연결 당시 UTF-8 report 파일 바이트의 lowercase
SHA-256을 기록해야 합니다. `repository audit`는 현재 report SHA-256을 다시 계산해
카드 값과 다르면 교체된 근거로 제외합니다.
`pytorch.artifacts[*].path`는 상태가 `planned`여도
`examples/pytorch/<dataset-id>/` 아래 kind별 허용 suffix를 사용해야 합니다. 절대경로,
`..`, 역슬래시와 다른 dataset prefix는 허용하지 않습니다. 이 검사는 파일을 열지 않으며,
실제 존재·일반 파일 여부는 `repository audit`에서 별도로 확인합니다.

따라서 이전 검증기가 허용한 외부 URL 형태의 `local_profile` URI나 저장소 밖 PyTorch 경로는
같은 `schema_version: 0.1.0`이어도 더 이상 Repository API에서 반환되지 않습니다. 외부 문서
URL은 `source_documentation` 등 목적에 맞는 evidence type 또는 `references`로 옮기고, 공개
프로파일 보고서만 고정 저장소 경로에 연결해야 합니다. 또한 외부 profile report는 스키마뿐
아니라 생성기와 같은 집계·샘플링·중복 교차 불변식을 통과해야 합니다.

### Program evidence 스키마 추가 호환성

2026-08-01부터 `adapter-approval-record`, `external-user-session`,
`monthly-gate-manifest` 세 v0.1 스키마와 `kodfc evidence status`가 추가되었습니다. 기존 catalog,
Fitness Card, profile report와 acceptance record 문서의 필드·의미는 바뀌지 않습니다. 다만
`kodfc schema list`와 MCP `get_schema`가 반환할 수 있는 이름이 네 개에서 일곱 개로 늘었으므로
목록을 고정 길이로 가정한 소비자는 새 이름을 허용해야 합니다.

세 ledger는 이전에는 존재하지 않았고 파일 부재를 유효한 0건으로 처리합니다. 따라서 기존
저장소가 새 검증기를 도입해도 가짜 승인 record를 채울 필요가 없습니다. ledger를 추가한 뒤에는
중복 키·깊이·경로·파일 형식·SHA·사람 identity·인증 query·월별 누적 수량이라는 추가 의미
제약을 통과해야 합니다.

### 게시 릴리스 증거 추가 호환성

2026-08-01부터 `release-publication-record` v0.1 스키마와 고정
`evidence/program/release-publications.jsonl` 검증이 추가되었습니다. 기존 세 program ledger와
catalog·card·profile·acceptance 문서 형식은 바뀌지 않습니다. 파일 부재는 유효한 게시 릴리스
0건이므로 이전 저장소에 record를 채울 필요가 없습니다.

`kodfc schema list`와 MCP `get_schema`의 이름은 program evidence의 일곱 개가
`pytorch-run-report` 추가로 여덟 개가 된 데 이어 이 변경으로 아홉 개로 늘었습니다.
`kodfc evidence status`의 `paths`, `files`, `accepted_counts`에는 각각
`release_publications`, `release_publications`, `published_releases`가 추가되고 최상위
`release_ready`가 추가됩니다. 출력 객체의 키 집합이나 schema 목록 길이를 고정한 소비자는 새
키·이름을 허용해야 합니다. 기존 키의 의미와 값은 바뀌지 않습니다.

새 ledger를 추가하면 schema 형식과 공용 remote matrix validator, matrix SHA·commit·repository,
독립 사람 승인이라는 구조 제약을 통과해야 합니다. 로컬 Git tag·remote와 재다운로드한
`dist/` 세 archive snapshot은 별도 strict 게시 검증에서 필수입니다. source/sdist에 로컬 게시
snapshot이 없으면 구조는 유효할 수 있지만 인정 수량은 0이고 `not_verifiable`입니다. 출력에는
구조 수량, 게시 검증 상태·문제·불가 사유와 정확한 목표 tag `v0.1.0`이 추가됩니다. 자세한 규칙은
[게시 릴리스 증거](release-evidence.md)를 참고하세요.

2026-08-01의 strict 검증 보강부터 release ledger는 tag의 sdist가 아니라 tag에서 분기한 게시 후
증거 commit에 기록합니다. 이 동작은 record schema를 바꾸지 않지만, 이전처럼 tag checkout이나
미커밋 ledger에서 strict 검증을 통과시키던 절차는 더 이상 호환되지 않습니다. 게시 후 commit은
고정 program evidence 경로만 변경해야 하며, sdist source는 tag Git tree와 byte 단위로 같아야 합니다.

### Monthly gate command·owner 호환성

2026-08-01부터 `monthly-gate-manifest`의 owner에 `mcp`가 필수이며 follow-up 역할에도 `mcp`를
사용할 수 있습니다. 각 command에는 월별 계약에 속한 `check_id`가 필요하고 ID별 command는
고정 canonical 값과 같아야 합니다. 이전의 임의 command 문자열만 가진 manifest는 새
validator에서 거부되므로 실제 실행 기록을 원래 결과에 맞는 ID와 함께 다시 작성해야 합니다.
가상 성공값으로 자동 변환하지 않습니다.

readiness는 필수 ID 전체와 모든 command의 성공, MCP owner, 같은 repository의 CI·review URL을
추가로 검사합니다. 최신 manifest의 target commit은 현재 깨끗한 증거 commit의 조상이어야 하고,
두 commit 사이에는 고정 program attestation만 허용됩니다. 이는 commit SHA를 문자열로만 맞춘
이전 manifest를 readiness 근거로 인정하지 않는 보수적 호환성 변경입니다.

7월 fresh-wheel 계약에는 설치본 프로파일러 smoke ID가 추가되었습니다. torch 부재 확인 명령의
닫히지 않은 shell quote도 수정했고, CI와 canonical 문자열을 동일하게 유지하는 회귀 테스트를
추가했습니다. 이전 명령 문자열은 실행 자체가 불가능하므로 실제 성공 증거로 마이그레이션하지
않고 수정된 명령을 다시 실행해야 합니다. `evidence readiness --month YYYY-MM`은 schema를
바꾸지 않으며 지정 월의 판정을 종료 코드로 선택합니다.

### External session clean-room workflow 호환성

2026-08-01부터 `external-user-session` v0.1의 `workflow`와 정확히 일곱 command
operation이 필수입니다. 마지막 `repository_status`까지 포함하며, operation별 허용
문법과 모든 입력·출력·root·dataset·reviewer·날짜가 workflow에 연결되어야 합니다.
이는 실제 ledger가 없는 개발 단계에서 `--help`, 임의 한 명령 또는 존재하지 않는
산출물의 임의 SHA를 외부 사용성 gate로 잘못 세지 않도록 수락 계약을 구체화한 변경입니다.

이전 스키마 초안으로 작성한 session JSON은 새 검증기에서 거부됩니다.
공개된 외부 session record는 아직 없었으므로 자동 마이그레이션하거나 가상
증거를 추가하지 않습니다. 실제 외부 사용자가
[clean-room 튜토리얼](end-to-end-tutorial.md)을 새 환경에서 완료한 뒤 실제
명령·실제 일반 단일-link 산출물 SHA·사람 PR/MR 검토를 기록해야 합니다. 이전 초안의
6-operation session과 profile SHA-256이 없는 `local_profile` 카드 evidence는 자동
승격하지 않으며, 원본 session/report를 다시 대조해 지문을 채워야 합니다.

### Roadmap readiness 필드 호환성

2026-08-01부터 `remote-ci-matrix-record` 스키마와 `kodfc evidence remote-ci`,
`kodfc evidence readiness`가 추가되었습니다. release evidence까지 포함한
`kodfc schema list`와 MCP `get_schema`의 이름은 아홉 개에서 열 개로 늘었고, 현재 번들 스키마는
모두 열 개입니다. 목록 길이를 고정한 소비자는 새 이름을 허용해야 합니다.

2026-09-20부터 `analysis-candidate-record` 스키마와 `kodfc evidence candidates`가 추가되어 번들
스키마는 열한 개입니다. 새 ledger는 선택 파일이며 기존 문서의 형식은 바뀌지 않았습니다.

같은 날짜부터 `monthly-gate-manifest`는 선택적인 `repository_audit_sha256`, `accepted_ids`와
`accepted_counts.large_profiles`를 허용합니다. 세 필드가 없는 기존 v0.1 manifest는 계속
schema-valid하고 `kodfc evidence status`로 읽을 수 있습니다. 그러나 자체 선언 수량만으로
로드맵을 수락하지 않기 위해 `evidence readiness`는 audit 지문과 일치하는 ID snapshot이 없는
manifest를 준비되지 않은 것으로 판정합니다. 새 선택 필드를 모르는 이전 스키마 사본은
`additionalProperties: false` 때문에 새 manifest를 거부할 수 있으므로 최신 v0.1 스키마로
갱신해야 합니다.

원격 matrix 파일이 없어도 validator 오류가 아니며 수량은 0입니다. 네 OS/Python 조합,
canonical 품질 명령, 동일 commit, 개별 HTTPS CI job과 사람 PR 승인이 모두 확인될 때만 1건입니다.
테스트 fixture나 로컬 로그는 원격 matrix 수량에 포함하지 않습니다.

## 의미 검증

JSON Schema 검증 외에도 다음 저장소 단위 규칙을 적용합니다.

- `dataset_id`와 `card_id`는 각각 중복될 수 없습니다.
- `source.id`, `domains`, `modalities`, `tasks`는 제공처·분류체계에 존재해야 합니다.
- 카탈로그의 `card_path`는 실제 카드 파일을 안전하게 가리켜야 합니다.
- 카드의 `dataset_id`는 연결한 카탈로그 항목과 일치해야 합니다.
- `review.evidence`의 ID는 카드 안에서 고유해야 하며 모든 `evidence_refs`는 존재하는
  근거를 가리켜야 합니다.
- JSON/YAML 중복 키, YAML alias와 100단계를 초과하는 문서 중첩은 거부합니다.
- 카탈로그와 카드에는 각각 64MiB, 16MiB의 입력 크기 한도를 적용합니다.
- 공개 URL은 HTTP(S)와 hostname을 요구하며 userinfo와 인증정보성 query key를
  거부합니다.
- 카드의 로컬 profile·PyTorch 참조는 파일을 열기 전에 dataset별 저장소 상대경로와
  kind별 suffix를 확인합니다.
- 프로파일 보고서는 파일·레코드·샘플링·중복·열 통계의 교차 필드 합계와 선언된 파일·
  바이트·레코드 실행 한도를 확인합니다.

전체 연결 상태는 다음 명령으로 확인합니다.

```bash
uv run kodfc repository status --repository-root .
```

구조 검증 수치와 로드맵 목표 인정 수량은 같지 않습니다. 목표 인정·제외 ID와 항목별 판정
근거는 다음 명령으로 별도 확인합니다.

```bash
uv run kodfc repository audit --repository-root .
```

검증된 acceptance record가 없는 공식 출처 대조, owner 승인과 실제 사람 reviewer 여부는
추정하지 않고 `not_verifiable` 사유로 제외합니다. 출력 의미와 안전 경계는
[acceptance audit 문서](acceptance-audit.md)를 참고하세요.

`repository audit`는 `local_profile` evidence가 연결한 JSON/YAML 보고서를
`reports/profiles/<dataset-id>/` 아래에서만 no-follow 방식으로 읽습니다. 저장소 기여
보고서는 schema-valid해야 하며 카드와 일치하는 `dataset_id`, `execution_environment`, 공개용
열·라벨 해시 모드를 포함해야 합니다. 카드의 `local_profile` SHA-256이 현재 보고서와
일치해야 하며, 같은 경로·inode·`input_fingerprint`의 중복과 카드당
16개를 넘는 보고서 evidence는 거부합니다. 프로파일 인정에는 카드의
`data_profile.scope`가 `local_sample` 또는 `full_dataset`이어야 합니다.
`planned`·`loader_verified`·`baseline_verified` 카드의 PyTorch artifact는
`examples/pytorch/<dataset-id>/` 아래 일반 파일 여부만 확인하고 Python 코드를 import하거나
실행하지 않으며 카드당 32개로 제한합니다. `planned`는 경로와 존재 여부를 검사하되 목표
수량에서는 제외합니다. 실제 CPU 실행은 정적 검사로 추론하지 않습니다.
Profile artifact 통과는 사람 검토·owner 승인을 뜻하지 않으며 최종 카드 수량과 분리됩니다.

### 실행 증거 스키마와 acceptance 호환성

2026-08-01부터 번들 schema 목록에 `pytorch-run-report`가 추가되고 기존
`acceptance-record` v0.1 scope에 `profile_execution`, `large_profile_execution`,
`pytorch_execution`이 추가됩니다.
기존 `catalog`와 `fitness_card` 레코드의 필드·판정 의미는 바뀌지 않으며 그대로 유효합니다.
새 scope를 모르는 이전 스키마 사본은 실행 레코드를 거부할 수 있으므로 실행 증거를 검토하는
소비자는 저장소의 최신 v0.1 스키마로 갱신해야 합니다.

실행 보고서는 JSON만 허용하고 고정 dataset 경로에서만 repository audit가 읽습니다.
`pytorch-run-report`는 원본·절대경로·hostname·환경 변수·stdout을 필드로 수용하지 않으며,
추가 속성도 거부합니다. 승인 데이터 run에는 확인 여부, 승인 authority, 실제 pull/merge
request URL과 승인 입력 fingerprint를 구조화해 기록합니다. 모든 run은 40자 source commit
SHA, task별 label mapping과 `label_mapping_verified: true`를 기록합니다. `pytorch_execution`
ledger의 각 run도 같은 commit SHA를 필수로 기록합니다.

2026-08-01 보안 호환성 변경으로 `pytorch-run-report`와 `pytorch_execution.assertions`에는
`repository_url`이 필수입니다. commit SHA는 all-zero 값을 허용하지 않으며, repository audit는
문자열 일치만 보지 않고 해당 SHA가 로컬 Git commit object인지 확인합니다. 실행 보고서의
Dataset/DataLoader digest는 현재 파일뿐 아니라 그 commit의 같은 경로 blob digest와도
일치해야 합니다. `.git` metadata가 없는 sdist·wheel 추출본은 구조 검증을 계속 수행하지만
PyTorch 실행 acceptance는 보수적으로 0건입니다.

PR과 CI URL은 선언한 `repository_url`과 origin 및 repository 경로가 같아야 합니다. 두 run의
시각은 RFC 3339 문자열 자체가 아니라 UTC instant로 비교하므로 offset 표기만 다른 같은
instant는 재현 실행 두 건으로 인정하지 않습니다. 승인 데이터 run의 label 이름은 SHA-256
식별자여야 하며, 모든 label scalar는 `sha256:<64 hex>` 또는 비의미 순번 alias인
`opaque:label-<positive integer>` 문자열만 허용합니다. `redaction.label_values`도 `redacted`
또는 `sha256`이어야 합니다. 합성 run은 `redaction.label_values: synthetic`으로 합성 값임을
명시할 수 있지만, acceptance의 두 run은 여전히 같은 label mapping을 사용해야 합니다.

2026-08-01 실행 계약 강화 이후 `pytorch-run-report.environment`는 CPython 3.12.x만
허용합니다. 패키지 전체 원격 matrix의 CPython 3.13 성공은 별도 호환성 증거이며 승인 CPU
실행 수량을 대신하지 않습니다. `execution.observed_batch_size`가 새 필수 필드이고 모든
tensor의 첫 차원은 이 값과 같아야 합니다. 각 label의 새 필수 `tensor_name`은 실제
`execution.tensors` 항목을 참조해야 합니다. 참조된 output tensor에는 서로 함께 나타나는
`value_kind`·`observed_values`가 필요하며 dtype, 공개 값 표현, task별 관측값 전체를 교차
검증합니다. 승인 run의 tensor 관측값에도 기존 label 값과 같은 redaction 규칙을 적용합니다.

이 필드가 없는 이전 실험 보고서와 CPython 3.11·3.13 또는 PyPy 보고서는 최신 v0.1
validator에서 유효하지 않습니다. 실행환경이나 output tensor 연결을 추정해 보정하지 말고
보존된 CPython 3.12 실행에서 실제 batch metadata와 공개 가능한 값 식별자를 다시 기록해야
합니다. catalog·Fitness Card·profile report 스키마에는 영향이 없습니다.

이 필드들은 2026-08-01 이전의 실험적인 실행 증거 형식에는 없었던 필수 필드입니다. 이전
`pytorch-run-report`와 `pytorch_execution` 레코드는 자동 보정하지 않으며, 실제 승인·commit·
label mapping 근거를 다시 확인해 새 필드를 작성해야 합니다. 기존 `catalog`, `fitness_card`,
profile report 문서에는 영향을 주지 않습니다. 실행 보고서나 acceptance 레코드가 없으면
기존 저장소의 구조 검증과 `catalog`/`fitness_card` 판정은 유지되고 새 실행 및 최종 목표
수량만 0입니다.

기존 실험 실행 레코드에 새 repository·Git·redaction 근거를 추정해 자동 보정하지 않습니다.
보존된 실행과 Git/CI/PR 근거를 다시 확인해 새 필드를 작성해야 합니다. acceptance·program·
release·remote CI JSON parser는 `NaN`, `Infinity`, `-Infinity`와 유한 범위를 넘는 지수 값을
거부하며, YAML 카드·profile parser도 비유한 수치를 거부합니다.

2026-08-01부터 모든 `profile_execution` run에도 `resource_usage.duration_seconds`,
`peak_memory_bytes`, `temporary_disk_bytes`가 필수이며, 별도 `large_profile_execution`
scope가 추가됩니다. 이전 실험 레코드는 측정값을 추정해 채우지 말고 보존된 실행 계측
근거에서 다시 작성해야 합니다. 대규모 판정은 각 실제 보고서가 1 GiB 이상이거나 100만
레코드 이상이고, 각 run이 1시간·8 GiB peak memory·8 GiB temporary disk 이내일 때만
통과합니다.

2026-08-01 source attestation 호환성 변경으로 `profile_execution`과
`large_profile_execution` assertions에는 `repository_url`과 40자 lowercase
`source_commit_sha`가 필수입니다. repository audit는 commit object 존재 여부뿐 아니라 두
profile report와 현재 Fitness Card가 그 commit의 같은 경로 Git blob과 정확히 일치하는지
확인합니다. 승인 pull request도 선언 repository와 같은 origin·경로여야 합니다. 이전 실험
레코드에는 이 값을 추정해서 채우지 말고, 보존된 보고서·카드·Git review를 다시 확인해 새
레코드를 작성해야 합니다. 이 변경은 `catalog`·`fitness_card` 레코드 및 profile-report 문서
스키마에는 영향을 주지 않습니다.
