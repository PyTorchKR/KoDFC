# KODFC 메타데이터 수집·정규화 가이드

`kodfc catalog collect`는 이미 확보한 로컬 JSON 또는 CSV 메타데이터를 KODFC
카탈로그 v0.1 JSONL로 변환합니다. 이 명령은 네트워크에 접속하거나 원본 데이터셋을
다운로드하지 않습니다.

공식 대용량 전체 목록을 제공처별 검증·분할해 같은 MCP preview에 연결하는 별도
오프라인 명령 `uv run python -m kodfc.inventory`는
[공개 목록 수집·에이전트 PoC](public-inventory-poc.md)에 정리되어 있습니다.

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

NIA가 공공데이터포털에 공개한 AIHub 데이터셋 정보 CSV는 공식 형식 전용 명령으로
처리합니다.

```bash
uv run kodfc catalog collect-nia-aihub \
  examples/collectors/nia-aihub-catalog.example.csv \
  --collected-at 2026-08-01 \
  --output /tmp/kodfc-nia-aihub-collected.jsonl
```

기존 카탈로그와 ID 중복을 확인하려면 다음 옵션을 추가합니다.

```bash
--existing-catalog catalog/datasets.jsonl
```

수집 초안에 Fitness Card 경로를 연결할 때는 입력을 제자리에서 바꾸지
않는 `link-card`를 사용합니다. 다음 예시는 위 `collect-nia-aihub` 명령이 만든 출력과 그
안의 합성 예제 ID `aihub-999999920`을 그대로 이어서 사용합니다.

```bash
uv run kodfc catalog link-card /tmp/kodfc-nia-aihub-collected.jsonl \
  --dataset-id aihub-999999920 \
  --card-path cards/aihub/aihub-999999920.yaml \
  --output /tmp/kodfc-nia-aihub-linked.jsonl
```

`card_path`는 `cards/<source-id>/<dataset-id>.yaml` 형식이어야 하며 출력이 이미
있으면 덮어쓰지 않습니다. 명령은 출처·이용 조건·상태·사람 검토 필드를
추론하거나 승격하지 않습니다. 전체 연결 예제는
[clean-room 튜토리얼](end-to-end-tutorial.md)을 참고하세요.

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

## NIA 공식 AIHub 데이터셋 정보 CSV

한국지능정보사회진흥원(NIA)은 공공데이터포털의
[AIHub 데이터셋 정보](https://www.data.go.kr/data/15135578/fileData.do)에서 다음 여섯 열의
CSV를 공개합니다.

| 공식 열 | KODFC 처리 |
|---|---|
| `구축년도` | `metadata.published_year` |
| `데이터명` | `name.ko` |
| `소개` | `description.ko` |
| `링크` | `source.dataset_url`; 유일한 `dataSetSn` query를 안정 ID로 사용 |
| `분야`, `유형` | 형식 변경 탐지에는 포함하되 v0.1 taxonomy 값으로 자동 추론하지 않음 |

공식 여섯 열과 순서가 달라지면 제공처 형식 변경으로 보고 입력을 거부합니다. 링크는
`aihub.or.kr`의 공개 URL이어야 하고 `dataSetSn` 값이 정확히 하나 있어야 합니다. 상세
페이지 URL과 공공데이터포털 원문 페이지를 모두 `provenance.source_urls`에 보존합니다.

CSV 행에는 개별 데이터셋의 접근 방식, 샘플 여부, 라이선스나 구축기관이 없으므로 해당
값은 `unknown` 또는 `null`로 둡니다. `분야`와 `유형`도 NIA 분류와 KODFC taxonomy의
동치 관계를 별도로 검토하기 전에는 `other`로 둡니다. 결과는 항상 `draft`이며 catalog
owner가 공식 출처와 확인일을 대조하고 별도 승인하기 전에는 로드맵 수량에 포함하지
않습니다.

공식 페이지는 CSV의 문자 인코딩을 명시하지 않습니다. 명령은 일반 UTF-8과 UTF-8 BOM을
처리하는 `utf-8-sig`를 기본 호환 모드로 사용하며, 실제 파일이 CP949인 경우에만
`--encoding cp949`를 명시합니다. 자동 fallback으로 잘못 해석된 입력을 조용히 허용하지
않습니다.

원문 메타데이터 파일은
[공공누리 제2유형](https://www.kogl.or.kr/info/license.do)(출처표시·비상업적 이용)으로
표시되어 있습니다. 저장소 fixture와 예제는 공식 행이나 소개문을 복제하지 않은 완전
합성값이며 공식 **열 형식만** 재현합니다. 이 원문 파일의 이용허락을 개별 AIHub
데이터셋의 라이선스로 전파하지 않습니다.

Python에서는 `kodfc.collectors.NIAAIHubCatalogCsvAdapter`와
`kodfc.collectors.create_nia_aihub_catalog_normalizer`, 또는
`kodfc.collector_workflow.collect_nia_aihub_catalog_from_file`을 사용합니다.

## 안전 경계

- 범용 입력, mapping, 기존 카탈로그는 UTF-8 일반 파일만 허용합니다. NIA 공식 CSV 경로만
  명시적으로 `utf-8-sig` 또는 `cp949` 호환 모드를 선택할 수 있습니다.
- 심볼릭 링크와 32 MiB 초과 파일을 거부합니다.
- JSON 중복 키, YAML alias·중복 키·과도한 중첩, CSV 중복 헤더를 거부합니다.
- 같은 제공처의 안전한 영속 ID는 `<source>-<provider-id>`로 유지합니다.
- ID가 스키마에 바로 맞지 않거나 URL만 있을 때는 정규화 slug와 해시를 사용합니다.
- 공개 URL은 hostname이 있는 HTTP(S)만 허용하고 userinfo와 token·API key·서명 등
  인증정보성 query parameter를 거부합니다. query 값은 ID의 표시용 slug에 넣지 않습니다.
  공식 메뉴 값으로 확인한 `https://www.ktdb.go.kr/www/selectTrnsportTreeView.do`의
  `key=32`와 안양시 `https://www.anyang.go.kr/main/selectBbsNttList.do`·
  `selectBbsNttView.do`의 `bbsNo=1824`가 한 번 명시된 `key=4347`을 예외로 허용합니다.
  충북 통계보고서 `https://www.chungbuk.go.kr/stat/selectBbsNttList.do`·
  `selectBbsNttView.do`도 실제 폼에서 확인한 `bbsNo`/`key` 조합만 허용합니다:
  `181/1406`, `182/1407`, `183/1408`, `184/1409`, `185/1410`, `186/1411`,
  `187/1412`, `188/1413`. `bbsNo`는 한 번만 명시해야 합니다.
  이 예외는 HTTPS 기본 포트에만 적용하며 다른 호스트·경로·값이나 함께 전달한 인증
  query는 계속 거부합니다. URL 원문과 기존 ID 규칙은 바꾸지 않으며 스키마 변경은 없습니다.
- 검증된 항목이 0개인 수집 결과는 빈 카탈로그 파일로 게시하지 않습니다.
- 출력은 스키마와 중복 검사를 통과한 뒤 생성하며 기존 파일을 덮어쓰지 않습니다.
- 출력 JSONL은 바로 병합하지 말고 공식 출처와 날짜, 접근·이용 조건을 사람이 검토합니다.

`v0.1`의 제공처별 adapter도 사용자가 확보한 공식 JSON·CSV snapshot을 읽는 오프라인
정규화기로 한정합니다. AIHub adapter 역시 사이트 API 호출, HTML scraping, 로그인,
API 키와 원본 자동 다운로드를 수행하지 않습니다. adapter는 비민감 고정 fixture로 재현
가능하게 테스트하며, 라이브 네트워크 계층은 `v0.2` 이후 별도 보안·운영 설계와 함께
검토합니다.
