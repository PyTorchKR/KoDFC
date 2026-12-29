# KODFC 로컬 데이터셋 프로파일링 가이드

KODFC 프로파일러는 사용자가 명시한 로컬 파일 또는 디렉터리를 읽기 전용으로
분석합니다. 원본 데이터는 외부 API나 네트워크로 전송하지 않으며, 보고서에는
원본 레코드 대신 파일·레코드 수, 크기, 빈 값, 열 통계, 라벨 분포, 중복 신호와
결정적 샘플링 정보만 기록합니다.

## 지원 범위

- 최소 Python 3.12 (`v0.1` 목표 tested matrix: CPython 3.12·3.13, Linux·macOS)
- JSONL, CSV, TSV, TXT
- 단일 파일 또는 허용 루트 아래의 디렉터리
- UTF-8(BOM 포함), CP949(EUC-KR 포함), BOM이 있는 UTF-16 텍스트. UTF-16 BOM이 없으면 UTF-8, CP949
  순서로 파일 끝까지 오류 없이 해석되는 것을 고릅니다. UTF-8이 아닌 파일이 있으면 `warnings`에
  개수를 적고, 어느 것으로도 해석되지 않으면 `UNSUPPORTED_ENCODING`으로 거부합니다. 일본어
  Shift-JIS나 중국어 GBK 파일은 CP949로 잘못 읽힐 수 있으니 먼저 UTF-8로 바꾸세요
- 결정적 reservoir sampling
- 형식을 구분한 SHA-256 정확 중복 신호
- JSON, YAML, 한국어 Markdown 출력

이미지·오디오·비디오, 임베딩·근접 중복 검사와 GPU 작업은 `v0.1`의 범위에 포함하지
않습니다. 지원기간에는 텍스트·표 형식의 제한 기반 결정적 분석과 CPU 재현성을
우선합니다. `v0.1`의 일회성 규모 검증은 사전에 정한 자원·시간 예산 안에서만 수행하며,
체크포인트·재개형 장시간 엔진과 운영 서비스는 `v0.2` 이후 별도 마일스톤으로 검토합니다.

## Python API

```python
from pathlib import Path

from kodfc.profile_output import (
    render_profile_json,
    render_profile_markdown,
    render_profile_yaml,
)
from kodfc.profilers import ProfileConfig, profile_path

root = Path("/approved/local/dataset-root")
config = ProfileConfig(
    allowed_root=root,
    sample_size=1_000,
    seed=0,
    label_column="label",
)
report = profile_path(
    Path("dataset"),
    config=config,
    dataset_id="example-korean-text",  # 저장소 기여 보고서일 때 지정
)

json_text = render_profile_json(report, config=config)
yaml_text = render_profile_yaml(report, config=config)
markdown_text = render_profile_markdown(report, config=config)
```

`input_path`가 상대경로이면 `allowed_root`를 기준으로 해석합니다. 절대경로나
`..`로 허용 루트를 벗어나는 경로, 심볼릭 링크는 거부합니다.

## 기본 안전 제한

| 설정 | 기본값 | 의미 |
|---|---:|---|
| `max_files` | 1,000 | 디렉터리에서 확인할 최대 파일 수 |
| `max_total_bytes` | 268,435,456 | 분석할 전체 지원 파일 크기 |
| `max_file_bytes` | 67,108,864 | 개별 파일 최대 크기 |
| `max_records` | 1,000,000 | 전체 레코드 최대 수 |
| `sample_size` | 1,000 | 열·길이·라벨 통계 표본 수 |
| `max_label_values` | `min(100, sample_size)` | 보고서에 담는 라벨 집계 항목 수 |
| `max_columns` | 10,000 | 한 파일과 보고서에서 허용할 최대 열 수 |
| `max_column_name_length` | 1,024 | 입력 열 이름의 최대 문자 수 |

위 값은 안전한 기본값입니다. `ProfileConfig`에서 하드 상한 안으로 낮추거나 명시적으로
높일 수 있습니다. 주요 하드 상한은 파일 100,000개, 전체·개별 파일 64GiB, 레코드 1억 건,
표본 100,000건입니다. `max_file_bytes <= max_total_bytes`, `sample_size <= max_records` 같은
교차 제한도 지켜야 하며, 보고서의 `limits`에는 실제 적용한 값이 기록됩니다.
검증기는 `file_count`, `total_size_bytes`, 각 파일의 `size_bytes`, `record_count`가 각각
보고서에 선언된 `max_files`, `max_total_bytes`, `max_file_bytes`, `max_records`를 넘으면
보고서를 거부합니다. 따라서 집계 규모는 더 작은 한도를 선언해 실행 경계를 우회할 수
없습니다.

## 출력과 스키마

기계 판독용 JSON과 YAML은 같은 aggregate document를 표현하며 다시 파싱하면
동일한 자료구조가 됩니다. 단, `reproduction_command` 안의 `--output-format` 값만 실제 출력
형식(`json` 또는 `yaml`)에 따라 다릅니다. JSON Schema는
`schemas/profile-report.schema.json`에 있으며 Draft 2020-12를 사용합니다.
최상위와 모든 구조화된 하위 객체는 알 수 없는 필드를 거부합니다.

보고서에는 다음 재현 정보가 포함됩니다.

- `schema_version`과 `tool_version`
- Python 구현·버전과 운영체제·릴리스·머신 아키텍처를 담은 `execution_environment`
- 카탈로그에 연결할 때 선택적으로 지정하는 `dataset_id`
- 허용 루트 기준 `input_path`
- 상대경로와 원본 파일 바이트를 결합한 `input_fingerprint`
- 분석 및 지원 파일 형식
- 샘플링 방식, 시드, 모집단과 분석 크기
- 적용한 파일·크기·레코드·라벨 제한
- 경고와 재현 명령

Markdown은 같은 집계 수치를 사람이 읽을 수 있게 표현하지만, 라벨 값과 라벨
해시는 항상 `라벨 1`, `라벨 2`처럼 마스킹합니다.

`execution_environment`는 재현에 필요한 버전 정보만 기록합니다. 실행 시각, 사용자명,
호스트명과 절대경로는 기록하지 않으므로 같은 입력·설정·실행 환경에서는 보고서가
결정적으로 유지됩니다. `dataset_id`는 일반 로컬 실행에서는 생략할 수 있지만 저장소에
기여할 보고서에는 반드시 지정해야 합니다.

## 라벨 값과 열 이름 보호

기본 설정 `include_label_values=False`에서는 라벨 값이 짧은 SHA-256 식별자로
치환되며 `label_value_mode`은 `sha256`입니다. 원래 라벨명이 반드시 필요한
로컬 작업에서만 다음과 같이 명시적으로 허용합니다.

```python
config = ProfileConfig(
    allowed_root=root,
    include_label_values=True,
)
```

이 경우 JSON과 YAML에는 원래 라벨명이 포함될 수 있습니다. Markdown 출력은
이 설정과 관계없이 라벨명을 표시하지 않습니다. 공개 보고서는 기본 설정을
사용하는 것이 권장됩니다.

열 이름도 기본적으로 짧은 SHA-256 식별자로 치환됩니다. CSV·TSV 헤더와 JSON
객체 키에는 개인정보나 내부 스키마가 포함될 수 있기 때문입니다. 원래 열 이름을
기계 판독 보고서에 포함해야 하는 로컬 작업에서만 `include_column_names=True` 또는
CLI의 `--include-column-names`를 명시합니다. CSV·TSV에 헤더가 없으면 `has_header=False`
또는 `--no-header`를 사용합니다.

## 재현 명령

```python
from kodfc.profile_output import build_reproduction_command

command = build_reproduction_command(report, config=config, output_format="json")
print(command)
```

명령은 `shlex.join()`으로 각 인자를 이스케이프하고 절대 `allowed_root`는
포함하지 않습니다. 원래 허용 루트 디렉터리로 이동한 뒤 실행해야 합니다.
동일한 옵션은 CLI에서도 사용할 수 있습니다. 기본 열 이름 비공개 모드에서는 명시한
라벨 열도 `sha256:<식별자>`로 바꾸어 재현 명령에 기록합니다. 프로파일러는 같은 입력의
원래 열 이름을 이 공개 식별자와 대조해 라벨 열을 다시 선택하므로 원문 열 이름을
보고서에 노출하지 않고도 같은 분포를 재현할 수 있습니다.

```bash
uv run kodfc profile dataset.csv \
  --allowed-root /approved/local/dataset-root \
  --dataset-id <dataset-id> \
  --label-column label \
  --output-format json \
  --output profile-report.json
```

기존 출력 파일은 덮어쓰지 않습니다. 프로파일링 CLI는 분석 입력을 항상 보호하므로
`--force`를 지정해도 이미 존재하는 출력 이름을 교체하지 않습니다. 새 파일명을
사용하거나 기존 보고서를 별도로 보관한 뒤 실행하세요. `--include-label-values`는
JSON/YAML에 실제 라벨을 포함할 수 있으므로 공개 보고서에는 사용하지 않는 것이
원칙입니다. 분석 입력 파일 자체나 분석한 디렉터리 내부에는 보고서를 저장할 수 없습니다.

`--dataset-id`는 카탈로그와 같은 3~128자의 소문자 식별자 형식을 사용합니다. 형식이
잘못되면 `PROFILE_DATASET_ID_INVALID` 오류로 실행을 중단합니다. 지정한 ID는 JSON·YAML·
Markdown과 재현 명령에 함께 기록됩니다.

저장소에 기여할 공개용 JSON/YAML report는 같은 dataset ID의
`reports/profiles/<dataset-id>/` 아래에 두고 새 카드 초안에 연결할 수 있습니다.

```bash
uv run kodfc card init \
  --repository-root . \
  --dataset-id <dataset-id> \
  --reviewer <human-reviewer> \
  --profile-report reports/profiles/<dataset-id>/profile.json
```

명령은 report의 스키마·집계 불변식, dataset ID, 실행 환경, 열·라벨
`sha256` 모드와 no-follow 저장소 경로를 검증합니다. 초안은 실제 로컬
집계를 연결했음을 반영해 `review.level: local_profile`로 생성되지만,
사람 검토 전이므로 `review.status: draft`를 유지합니다. 자동 연결은 실제
데이터 승인, 결과 해석, 로드맵 수량을 대신하지 않습니다.

프로파일러는 같은 권한의 다른 프로세스가 출력 디렉터리를 동시에 `rename`하는 상황에서도
기존 파일을 교체하지 않는 no-clobber 게시를 사용합니다. 다만 그런 프로세스는 새 출력이
생성될 디렉터리 자체를 이동할 수 있으므로, 출력 위치까지 신뢰 경계를 넘어 보장해야 하는
환경에서는 다른 사용자가 변경할 수 없는 전용 디렉터리에서 실행해야 합니다.

## 실행 자원 증거

저장소 acceptance에 profile 실행을 제출할 때 각 run은 외부 실행 계측으로 확인한
`duration_seconds`, `peak_memory_bytes`, `temporary_disk_bytes`를 `resource_usage`에
기록해야 합니다. 프로파일 보고서 자체가 이 값을 자동 생성하거나 추정하지 않습니다.
assertions의 `source_commit_sha`에는 두 보고서와 현재 Fitness Card가 모두 추적된 실제 Git
commit을 기록하고, `repository_url`에는 승인 pull request와 같은 repository를 기록합니다.
commit 이후 보고서나 카드를 바꾸면 기존 실행 승인은 재사용할 수 없습니다. 최종 로드맵
수량은 이 commit·repository가 최신 월별 manifest 및 원격 CI matrix와 같을 때만 증가합니다.

10월 규모 목표는 같은 입력·설정의 보고서 두 건을 별도 `large_profile_execution` scope로
검토합니다. 각 실제 보고서가 1 GiB 이상 또는 100만 레코드 이상이고, 각 run이 3600초,
peak memory 8 GiB, temporary disk 8 GiB 이내여야 합니다. 일반 profile 카드 목표와 별도
`final_goal_intersections.large_profile_executions`에서 목표 1건으로 집계합니다. 규모 기준을
충족하더라도 보고서 집계가 자체 `limits`를 넘으면 유효한 실행 증거로 인정하지 않습니다.

## 해석 시 주의사항

- 열·길이·라벨 통계는 `sample_size`보다 모집단이 크면 표본 통계입니다.
- 정확 중복 신호는 형식과 정규화된 레코드의 SHA-256을 사용하며 근접 중복을
  의미하지 않습니다.
- 라벨 해시는 익명화가 아니라 노출 감소 수단입니다. 가능한 라벨 후보가 적으면
  원래 값을 추측할 수 있으므로 보고서 접근 권한을 별도로 관리해야 합니다.
- 프로파일링 결과는 데이터셋의 절대적 품질 판정이 아니라 추가 검토 대상을 찾는
  보조 신호입니다.
