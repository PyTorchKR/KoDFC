# collect → validate → profile → card 클린룸 튜토리얼

이 튜토리얼은 문서만 받은 사용자가 새 환경에서 오프라인 메타데이터
수집, 카탈로그 검증, 로컬 프로파일링, profile report가 연결된 Fitness Card
초안 생성까지 재현하는 절차입니다. 예제 입력은
`examples/end-to-end/nia-aihub-catalog.synthetic.csv`의 완전 합성 메타데이터이며
실제 AIHub 행, 원본 데이터, 승인 샘플이나 개인정보를 포함하지 않습니다.

이 결과는 도구의 사용성 회귀 검증입니다. 합성 입력으로 만든 카드는
실제 데이터 profile, 사람 검토, 공식 adapter 승인 또는 로드맵 수량을 대신하지
않습니다.

## 1. 새 환경 준비

Python 3.12 또는 3.13과 새 checkout을 사용합니다. 개발 checkout에서는 다음과
같이 설치할 수 있습니다.

```bash
uv sync --all-groups --frozen
```

배포물을 검증할 때는 새 가상환경에 wheel을 설치한 뒤 설치된 `kodfc`를
사용합니다. 외부 session record에는 `uv run` 래퍼가 아닌 실제 `kodfc ...`
명령과 종료 코드를 남겨야 합니다.

다음 예시는 소스 checkout 루트에서 실행합니다. 출력은 checkout 밖의
임시 디렉터리에 두어 작업 트리와 원본 입력을 변경하지 않습니다.

```bash
KODFC_SOURCE_ROOT="$PWD"
KODFC_CLEANROOM_ROOT="$(mktemp -d)"
mkdir -p \
  "$KODFC_CLEANROOM_ROOT/input" \
  "$KODFC_CLEANROOM_ROOT/catalog" \
  "$KODFC_CLEANROOM_ROOT/cards/aihub" \
  "$KODFC_CLEANROOM_ROOT/reports/profiles/aihub-999999930"
cp "$KODFC_SOURCE_ROOT/catalog/sources.yaml" "$KODFC_CLEANROOM_ROOT/catalog/sources.yaml"
cp "$KODFC_SOURCE_ROOT/catalog/taxonomy.yaml" "$KODFC_CLEANROOM_ROOT/catalog/taxonomy.yaml"
cp "$KODFC_SOURCE_ROOT/examples/end-to-end/nia-aihub-catalog.synthetic.csv" \
  "$KODFC_CLEANROOM_ROOT/input/nia-aihub-catalog.synthetic.csv"
cd "$KODFC_CLEANROOM_ROOT"
```

`KODFC_CLEANROOM_ROOT`는 이 튜토리얼 전용 임시 디렉터리여야 합니다. 실제
데이터가 있는 허용 루트나 저장소 루트를 재사용하지 마세요.

## 2. 오프라인 collect

NIA가 공개한 AIHub 목록의 여섯 열 **형식만** 재현한 합성 CSV를 읽습니다.
명령은 네트워크, AIHub 로그인, API key를 사용하지 않습니다.

```bash
kodfc catalog collect-nia-aihub \
  input/nia-aihub-catalog.synthetic.csv \
  --collected-at 2026-08-01 \
  --output catalog/collected.jsonl
```

출력은 항상 `draft`이고 확인하지 못한 접근·이용 조건은 `unknown` 또는
`null`입니다. 합성 행이라도 사람 출처 대조 없이 `indexed`/`reviewed`로
승격하지 않습니다.

## 3. validate

```bash
kodfc catalog validate catalog/collected.jsonl
```

성공하면 `✓ ...: 유효합니다` 메시지와 종료 코드 0을 반환합니다. 이 단계는
카탈로그 JSONL의 스키마, 중복 ID, URL과 카드 경로 의미 제약을 확인합니다.

## 4. 안전한 로컬 profile

```bash
kodfc profile nia-aihub-catalog.synthetic.csv \
  --allowed-root input \
  --dataset-id aihub-999999930 \
  --sample-size 10 \
  --seed 0 \
  --output-format json \
  --output reports/profiles/aihub-999999930/profile.json
```

`--allowed-root`는 입력에 접근할 수 있는 경계입니다. 출력은 입력 디렉터리
밖에 두었으므로 원본을 덮어쓰지 않습니다. 공개용 기본값은 다음과 같습니다.

| 항목 | 기본값 | 의미 |
|---|---|---|
| `column_name_mode` | `sha256` | 원래 열 이름을 report에 쓰지 않음 |
| `label_value_mode` | `sha256` | 원래 라벨 값을 report에 쓰지 않음 |
| 원본 record | 미포함 | 집계·지문·재현 정보만 기록 |

해시 모드는 익명화를 보장하지 않습니다. 제한 데이터 report의 공개 가능 범위는
별도로 검토해야 합니다.

## 5. 카탈로그와 카드 경로 연결

수집기는 카드가 없는 초안을 생성하므로, 원본 JSONL을 제자리 변경하지
않는 전용 명령으로 새 카탈로그를 만듭니다.

```bash
kodfc catalog link-card catalog/collected.jsonl \
  --dataset-id aihub-999999930 \
  --card-path cards/aihub/aihub-999999930.yaml \
  --output catalog/datasets.jsonl
```

`link-card`는 `card_path`만 추가합니다. 출처, 이용 조건, `draft` 상태, 사람
검토 증거를 추론하거나 바꾸지 않습니다. 입력과 기존 출력은 덮어쓰지 않습니다.

## 6. profile report가 연결된 Fitness Card 초안

```bash
kodfc card init \
  --repository-root . \
  --dataset-id aihub-999999930 \
  --reviewer external-cleanroom-user \
  --reviewed-at 2026-08-01 \
  --profile-report reports/profiles/aihub-999999930/profile.json

kodfc card validate \
  cards/aihub/aihub-999999930.yaml

kodfc repository status --repository-root .
```

`--profile-report`는 저장소의 `reports/profiles/<dataset-id>/` 아래에 있는
JSON/YAML 일반 파일만 받습니다. symlink, 경로 이탈, 스키마·집계 불일치,
다른 `dataset_id`, 실행 환경 누락, 평문 열·라벨 모드를 거부합니다.

생성된 카드의 `review.level`은 실제로 연결한 범위인 `local_profile`이지만,
`review.status`는 `draft`로 남습니다. `quality_signals`는 집계 report를 연결했다는
제한적 상태만 기록하며 단일 점수, 순위, 자동 품질 판정을 만들지 않습니다.

## 실패 메시지와 종료 코드

| 단계 | 주요 실패 코드/메시지 | 프로세스 종료 코드 | 원문 노출 방지 |
|---|---|---:|---|
| collect | `COLLECTION_*`, `NIA_AIHUB_*` | 2 | 부분 실패는 레코드 번호와 코드만 표시 |
| catalog validate | `문제 N개` | 1 | 스키마 위치와 제약만 표시 |
| profile | `PROFILE_*` | 2 | 허용 루트 이탈·제한 실패에 원래 record 미표시 |
| catalog link-card | `CATALOG_LINK_*`, `COLLECTION_OUTPUT_EXISTS` | 2 | dataset ID·경로 규칙만 표시 |
| card init/profile 연결 | `CARD_PROFILE_*`, `CARD_EXISTS` | 2 | report 내용·절대경로 미표시 |
| card validate | `문제 N개` | 1 | 스키마/의미 위치만 표시 |
| repository status | `is_valid: false` | 1 | 저장소 상대경로 위치만 표시 |
| CLI 인수 해석 | 필수 인수 누락, 허용되지 않은 값, 정수 형식 오류 | 2 | 잘못 입력한 값·절대경로 미표시 |

정상 완료는 종료 코드 0입니다. argparse 사용법 오류도 종료 코드 2를 사용합니다.
`--allow-partial`을 명시한 collect는 제외된 행이 있어도 0을 반환할 수 있으므로,
clean-room 수락 session에서는 이 옵션을 사용하지 않습니다.

## 외부 session 증거로 남기기

실제 외부 사용자 실행은
`evidence/program/external-user-sessions.jsonl`에 한 행으로 기록합니다. 단순히
"튜토리얼 완료"라고 적지 않고 다음을 모두 보존해야 합니다.

- 현재 튜토리얼과 합성 입력 fixture의 SHA-256
- 새 checkout·Python·OS·아키텍처·설치 방법과 동일 commit SHA
- `catalog_collect`, `catalog_validate`, `profile`, `catalog_link_card`, `card_init`,
  `card_validate`, `repository_status` 정확한 순서의 명령, 종료 코드 0과 요약
- 생성된 catalog·profile report·Fitness Card의 안전한 상대경로와 SHA-256
- maintainer가 아닌 participant, 사람 reviewer·owner, 공개 검토 URL
- 발견 문제와 각 처리 결과; 문제가 없으면 빈 배열

검증기는 각 operation의 전체 허용 문법과 인수 연결, 순서, 상대경로,
고정 문서·fixture·실제 출력 파일 SHA-256 및 catalog/profile/card 구조를 검사합니다.
`--help`, 알 수 없는·중복·누락 옵션, 절대경로, 경로 이탈, shell 연산자와
출력 간 불일치를 허용하지 않습니다. 출력은 저장소 고정 상대경로의 일반
단일-link 파일이어야 하며 카드에는 연결한 profile report SHA-256이 함께
기록됩니다. 실제 참여자와 공개 PR/MR의 외부 상태는 네트워크로 추론하지 않으며
reviewer가 공개 검토에서 대조합니다. 증거 파일이 없으면 외부 session 수량은 0입니다.
