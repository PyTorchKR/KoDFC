# KODFC 기여 가이드

KODFC는 데이터셋을 쉽게 평가절하하거나 순위를 매기기 위한 프로젝트가 아닙니다.
모든 기여는 확인 가능한 출처와 재현 가능한 분석 결과를 바탕으로 작성해 주세요.

## 개발 환경

Python 3.12 이상과 uv를 사용합니다.

```bash
uv sync --all-groups
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

코드를 수정한 뒤에는 위 네 가지 검사를 모두 통과해야 합니다.

## 기여 유형

- 카탈로그에 새로운 데이터셋 등록
- 기존 데이터셋 메타데이터와 출처 수정
- Fitness Card 신규 작성 또는 보완
- 스키마와 검증 규칙 개선
- 텍스트·이미지·오디오·표 형식 프로파일러 개발
- PyTorch `Dataset`/`DataLoader` 예제 작성
- 문서, 튜토리얼, 번역 개선

## 데이터셋 등록 절차

1. GitHub의 **데이터셋 등록 제안** 이슈를 작성합니다.
2. `catalog/datasets.jsonl`에 스키마를 만족하는 항목을 추가합니다.
3. 제공기관의 공식 문서와 데이터셋 페이지를 `provenance.source_urls`에 기록합니다.
4. 이용 조건을 확인하지 못했다면 임의로 추정하지 말고 `unknown`으로 표시합니다.
5. 다음 명령으로 항목을 검사합니다.

```bash
uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc repository status --repository-root .
```

제공처 메타데이터 파일을 반복해서 정규화하려면
[수집 가이드](docs/collection-guide.md)의 mapping 설정과 다음 명령을 사용합니다.

```bash
uv run kodfc catalog collect metadata.json \
  --config mapping.yaml \
  --collected-at YYYY-MM-DD \
  --existing-catalog catalog/datasets.jsonl \
  --output collected.jsonl
```

수집 결과는 바로 기존 카탈로그에 덮어쓰지 않습니다. 출력 JSONL을 검토하고 공식 출처,
접근 조건과 `unknown` 필드가 적절한지 확인한 뒤 별도 PR로 병합해 주세요.

`dataset_id`는 소문자 영문, 숫자, 마침표, 밑줄, 하이픈만 사용하며 안정적으로 유지해야
합니다. 데이터셋 이름이 바뀌어도 기존 ID를 재사용하거나 다른 데이터셋에 이전하지 않습니다.

## Fitness Card 작성 절차

1. `tests/fixtures/card-valid.yaml`과 `docs/schema-v0.1.md`를 참고해 카드를 작성합니다.
2. 카드는 데이터 출처에 맞는 `cards/<source>/` 디렉터리에 저장합니다.
3. `catalog/datasets.jsonl`의 해당 데이터셋 항목에
   `card_path: cards/<source>/<dataset-id>.yaml`을 연결합니다.
4. 검토 수준과 사용한 근거를 `review.level`, `review.evidence`에 명시합니다.
5. 확인하지 않은 품질을 단정하지 말고 `not_assessed` 또는 한계로 기록합니다.
6. 다음 명령으로 카드를 검사합니다.

```bash
uv run kodfc card init \
  --repository-root . \
  --dataset-id <dataset-id> \
  --reviewer <contributor-id>
uv run kodfc card validate cards/<source>/<dataset-id>.yaml
uv run kodfc repository status --repository-root .
```

`card init`은 카탈로그 값만 옮긴 `metadata` 수준 초안입니다. 자동 생성된 초안을
사람의 검토 없이 `published`로 변경하거나 문서·품질·PyTorch 검증을 주장하면 안 됩니다.
카탈로그에 `card_path`가 없었던 항목이라면 생성 후 반드시 위 3단계의 연결 작업을
수행해야 하며, 연결되지 않은 카드가 있으면 저장소 상태 검사가 실패합니다.

첫 번째 명령은 개별 파일 형식을, 두 번째 명령은 중복 ID, 출처·분류체계 참조,
카탈로그와 카드의 경로·ID 연결 및 근거 참조까지 검사합니다.

## 로컬 프로파일링 결과 기여

프로파일링은 승인받은 사용자 환경에서만 실행하고 원본 데이터나 개인정보를 커밋하지
않습니다. 공개 보고서는 라벨 값이 해시로 치환되는 기본 설정을 사용하세요.

```bash
uv run kodfc profile <relative-input> \
  --allowed-root <approved-local-root> \
  --output-format json \
  --output profile-report.json
uv run kodfc schema show profile-report
```

PR에는 입력 데이터 자체가 아니라 입력 범위, 접근 권한, 보고서의
`input_fingerprint`, 샘플링 설정, 실행 환경과 재현 명령을 적습니다.
자세한 제한과 해석 방법은 [프로파일링 가이드](docs/profiling-guide.md)를 확인하세요.

## 표현 원칙

- “좋은/나쁜 데이터셋”보다 “어떤 목적에 적합하거나 제한적인지”를 설명합니다.
- 단일 종합점수, 순위, 근거 없는 품질 주장은 사용하지 않습니다.
- 자동화나 LLM이 만든 초안은 공식 출처와 분석 결과를 사람이 확인한 뒤 제출합니다.
- 개인정보나 제한 데이터가 포함된 스크린샷·샘플·로그를 커밋하지 않습니다.
- 라이선스 해석이 불명확하면 법적 결론을 내리지 말고 추가 확인이 필요하다고 기록합니다.

## Pull Request

하나의 Pull Request에는 가능한 한 하나의 논리적 변경만 담아 주세요. PR 템플릿의
체크리스트를 작성하고, 변경한 카드나 카탈로그의 검증 결과를 설명해 주세요.

프로젝트 관리자는 사실 확인, 출처 품질, 표현의 중립성, 재현 가능성, 데이터 이용 조건을
검토합니다. 검토 과정에서 추가 근거나 표현 수정을 요청할 수 있습니다.
