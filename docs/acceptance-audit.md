# Acceptance audit

`kodfc repository audit`는 기존 `repository status`의 구조적 무결성 수치와 로드맵의 공개
목표 인정 수량을 분리합니다. 명령은 카탈로그와 연결 카드의 ID를 정렬한 결정적 JSON으로
출력하며, 인정하지 못한 항목에는 모든 미충족 조건과 이유를 표시합니다.

```bash
uv run kodfc repository audit --repository-root .
```

## 출력 구조

최상위 `structural_status`는 `repository status`와 같은 데이터셋·연결 카드·유효 카드 수 및
무결성 문제를 담습니다. `acceptance.catalog`와 `acceptance.fitness_cards`는 각각 다음 값을
담습니다.

- `total_count`, `accepted_count`, `excluded_count`
- 정렬된 `accepted_ids`, `excluded_ids`
- 항목별 전체 `checks`와 통과하지 못한 조건만 모은 `reasons`

각 check의 `status`는 다음 셋 중 하나입니다.

- `passed`: 현재 메타데이터 또는 검증된 별도 근거로 조건을 확인했습니다.
- `failed`: 현재 메타데이터가 조건을 충족하지 않습니다.
- `not_verifiable`: 현 스키마에 필요한 증거가 없어 사실을 추정할 수 없습니다.

제외 항목이 있어도 명령 자체는 정상 완료입니다. 종료 코드는 구조 검증 결과를 따르므로
구조가 유효하면 `0`, 구조 문제가 있으면 JSON 보고서를 출력한 뒤 `1`을 반환합니다. 저장소
루트나 필수 메타데이터를 열 수 없는 실행 오류는 `2`입니다.

## v0.1 판정 기준

카탈로그는 저장소 무결성, `indexed` 또는 `reviewed` 상태,
`provenance.last_verified_at`, 공식 1차 출처 대조와 catalog owner 승인 조건을 모두
요구합니다.

Fitness Card는 저장소 연결·스키마 무결성, `in_review` 또는 `published` 상태, 검토 범위,
비어 있지 않은 근거와 한계, 실제 사람 reviewer와 card review owner 승인을 모두 요구합니다.
자동화 reviewer만 기록된 카드는 제외합니다. 8~10월 중간 gate에서는 `in_review`를 인정할 수
있지만 최종 `v0.1.0` 공개 수량은 audit 통과 항목 중 `published`만 별도로 확인해야 합니다.

현 catalog 스키마에는 공식 출처 대조와 owner 승인 레코드가 없습니다. Fitness Card의
`reviewers`도 자유 문자열이어서 실제 사람인지 증명하지 못하며 card review owner 승인
필드가 없습니다. 따라서 현재 audit는 이 조건을 `not_verifiable`로 보고하고 보수적으로
제외합니다. `status`나 reviewer 문자열만 바꿔 수량을 올릴 수 없습니다. 향후 별도 승인
스키마가 도입되면 검증된 결과를 순수 판정 함수에 전달하도록 확장합니다.

## 안전 경계

audit는 읽기 전용이며 기존 Repository API와 같은 고정 디렉터리 descriptor 및
심볼릭 링크 거부 규칙을 사용합니다. 다음 파일만 읽습니다.

- `catalog/datasets.jsonl`, `catalog/sources.yaml`, `catalog/taxonomy.yaml`
- 카탈로그 `card_path`로 연결된 `cards/` 아래 YAML 또는 JSON 카드

카드의 evidence URI, profile report 경로, `pytorch.artifacts`와 원본 데이터 경로는 열거나
따라가지 않습니다. profile report와 PyTorch 예제의 수량 산정은 해당 연결·승인 스키마가
구현되기 전까지 이 audit의 범위가 아닙니다.

Python API에서는 같은 판정을 다음과 같이 얻습니다.

```python
from pathlib import Path

from kodfc import DatasetCatalogService, RepositoryConfig

service = DatasetCatalogService(RepositoryConfig(repository_root=Path(".")))
report = service.audit_repository()
payload = report.as_dict()
```
