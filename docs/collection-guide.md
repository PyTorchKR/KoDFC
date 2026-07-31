# KODFC 메타데이터 수집·정규화 가이드

`kodfc catalog collect`는 이미 확보한 로컬 JSON 또는 CSV 메타데이터를 KODFC
카탈로그 v0.1 JSONL로 변환합니다. 이 명령은 네트워크에 접속하거나 원본 데이터셋을
다운로드하지 않습니다.

## 빠른 실행

```bash
uv run kodfc catalog collect examples/collectors/metadata.example.json \
  --config examples/collectors/mapping.example.yaml \
  --collected-at 2026-07-30 \
  --output /tmp/kodfc-collected.jsonl

uv run kodfc catalog validate /tmp/kodfc-collected.jsonl
```

AIHub 공개 상세 메타데이터를 KODFC 고정 snapshot 형식으로 저장한 경우에는 mapping 없이
전용 명령을 사용할 수 있습니다.

```bash
uv run kodfc catalog collect-aihub examples/collectors/aihub-metadata.example.json \
  --format json \
  --collected-at 2026-07-31 \
  --output /tmp/kodfc-aihub-collected.jsonl
```

기존 카탈로그와 ID 중복을 확인하려면 다음 옵션을 추가합니다.

```bash
--existing-catalog catalog/datasets.jsonl
```

한 레코드라도 실패하면 기본적으로 결과를 생성하지 않습니다. 성공한 항목만 별도로
검토하려는 경우에만 `--allow-partial`을 사용합니다. 부분 결과의 오류 코드와 레코드
번호는 표준 오류로 출력되지만 원시 레코드 값은 출력하지 않습니다.

## Mapping 설정

```yaml
version: 0.1.0
format: json
source:
  id: community
  name: 커뮤니티 예시
records_path: response.datasets
fields:
  dataset_url: url
  source_dataset_id: id
  name_ko: title
  description_ko: description
  domains: domains
  modalities: modalities
  tasks: tasks
  languages: languages
  access_type: access.type
  sample_available: access.sample_available
defaults:
  domains: [other]
  modalities: [other]
  tasks: [other]
  languages: [und]
  access_type: unknown
  sample_available: null
  redistribution: unknown
  commercial_use: unknown
  attribution_required: null
  status: draft
```

`fields` 값은 JSON 객체의 점 구분 경로 또는 CSV 헤더 이름입니다. 배열을 문자열로
제공하는 CSV에서는 기본 `|` 구분자를 사용하며 `list_separator`로 변경할 수 있습니다.
CSV 구분자는 `delimiter`로 문자 하나만 지정합니다.

확인하지 못한 접근·라이선스 조건은 반드시 `unknown` 또는 `null`로 유지합니다.
`sample_available` 기본값도 `null`이며, 원 메타데이터에서 공개 샘플 제공 여부를 확인한
경우에만 `true` 또는 `false`를 기록합니다. `public_sample_url`이 있으면
`sample_available: true`여야 합니다.
mapping은 사실을 새로 추론하지 않으며 원 제공처 필드를 공통 구조로 옮기는 역할만 합니다.
자동 수집 결과의 안전한 기본 상태는 `draft`입니다. 공식 출처와 확인 날짜를 사람이 검토한
뒤에만 `last_verified_at`을 기록하고 `indexed` 또는 `reviewed`로 승격합니다.
`collected_at`은 로컬 metadata snapshot을 수집한 날짜이며 검증 날짜를 대신하지 않습니다.

## AIHub offline snapshot v0.1

AIHub 전용 adapter는 KODFC가 정의한 고정 snapshot 필드만 지원합니다. 이것은 AIHub의
공식 API 또는 내보내기 스키마라고 주장하는 형식이 아닙니다. 사용자가 공식 상세 페이지
등에서 이미 확보한 공개 메타데이터를 로컬에 기록해 재현 가능하게 변환하기 위한 입력
계약입니다.

JSON은 최상위 `datasets` 배열을 사용하고 CSV는 같은 이름의 헤더를 사용합니다. 필수
필드는 `dataSetSn`, `dataSetNm`, `dataSetUrl`입니다. `dataSetUrl`은 `aihub.or.kr` 또는
`www.aihub.or.kr`의 공개 URL이어야 하며 URL의 `dataSetSn` query 값도 같은 식별자여야
합니다.

| snapshot 필드 | KODFC 필드 | 필수 여부 |
|---|---|---:|
| `dataSetSn` | `source.source_dataset_id`와 안정 ID | 필수 |
| `dataSetNm` | `name.ko` | 필수 |
| `dataSetUrl` | `source.dataset_url` | 필수 |
| `dataSetDc`, `provider` | 설명, 구축·관리 기관 | 선택 |
| `domains`, `modalities`, `tasks`, `languages` | 분류 배열 | 선택 |
| `accessType`, `sampleAvailable`, `sampleUrl`, `instructionsUrl`, `accessNotes` | 접근 조건 | 선택 |
| `licenseName`, `licenseUrl`, `redistribution`, `commercialUse`, `attributionRequired`, `licenseNotes` | 이용 조건 | 선택 |
| `publishedYear`, `updatedAt`, `sampleCount`, `sizeBytes`, `fileFormats` | 보조 메타데이터 | 선택 |

CSV의 배열 값은 `|`로 구분합니다. 지원 목록 밖의 필드는 출력에 반영하지 않습니다.
접근·라이선스 필드를 생략하면 각각 `unknown` 또는 `null`로 유지하며, `sampleAvailable`
생략은 `access.sample_available: null`로 보존합니다. AIHub라는 이유만으로
승인 필요 여부나 재배포·상업 이용 가능 여부를 추론하지 않습니다. 출력은 항상 `draft`이고
`last_verified_at`을 자동 기록하지 않습니다.

저장된 파일의 필드명이나 중첩 구조가 위 계약과 다르면 `collect-aihub`에 임의 alias를
추가하지 말고 범용 `catalog collect --config <mapping.yaml>` 경로를 사용합니다. 따라서
전용 adapter는 고정 계약의 회귀 검증을, 범용 경로는 제공처마다 다른 로컬 파일 구조의
명시적 mapping을 담당합니다.

Python에서는 `kodfc.collectors.AIHubOfflineAdapter`와
`kodfc.collectors.create_aihub_normalizer`, 또는 파일 워크플로인
`kodfc.collector_workflow.collect_aihub_snapshot_from_file`을 사용할 수 있습니다.

## 안전 경계

- 입력, mapping, 기존 카탈로그는 UTF-8 일반 파일만 허용합니다.
- 심볼릭 링크와 32 MiB 초과 파일을 거부합니다.
- JSON 중복 키, YAML alias·중복 키·과도한 중첩, CSV 중복 헤더를 거부합니다.
- 같은 제공처의 안전한 영속 ID는 `<source>-<provider-id>`로 유지합니다.
- ID가 스키마에 바로 맞지 않거나 URL만 있을 때는 정규화 slug와 해시를 사용합니다.
- 공개 URL은 hostname이 있는 HTTP(S)만 허용하고 userinfo와 token·API key·서명 등
  인증정보성 query parameter를 거부합니다. query 값은 ID의 표시용 slug에 넣지 않습니다.
- 검증된 항목이 0개인 수집 결과는 빈 카탈로그 파일로 게시하지 않습니다.
- 출력은 스키마와 중복 검사를 통과한 뒤 생성하며 기존 파일을 덮어쓰지 않습니다.
- 출력 JSONL은 바로 병합하지 말고 공식 출처와 날짜, 접근·이용 조건을 사람이 검토합니다.

`v0.1`의 제공처별 adapter도 사용자가 확보한 공식 JSON·CSV snapshot을 읽는 오프라인
정규화기로 한정합니다. AIHub adapter 역시 사이트 API 호출, HTML scraping, 로그인,
API 키와 원본 자동 다운로드를 수행하지 않습니다. adapter는 비민감 고정 fixture로 재현
가능하게 테스트하며, 라이브 네트워크 계층은 `v0.2` 이후 별도 보안·운영 설계와 함께
검토합니다.
