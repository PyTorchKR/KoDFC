# KODFC 데이터셋 카탈로그

`datasets.jsonl`은 한 줄에 하나의 JSON 객체를 저장합니다. 각 항목은
`schemas/dataset-catalog.schema.json` v0.1을 만족해야 합니다.

```bash
uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc catalog search catalog/datasets.jsonl --modality text --language ko
```

`sources.yaml`은 데이터 제공처 ID와 공식 주소를, `taxonomy.yaml`은 KODFC가 사용하는
모달리티·태스크·도메인 분류체계를 정의합니다.

`datasets.jsonl`의 구조적 항목 수와 공개 목표에 인정되는 `indexed`·`reviewed` 항목 수는
구분합니다. 최신 수량, 사람 검토 카드 수와 월별 acceptance 상태는
[로드맵 구현 상태](../docs/roadmap-status.md)를 확인하세요. 새 항목은 GitHub 이슈와
사람의 리뷰 절차를 거쳐 확장합니다.

## 출처 URL 표기

데이터셋의 동일성은 URL이 아니라 `source.id`와 `source.source_dataset_id`로 판단합니다. 사람이 직접
등록하는 AIHub 항목의 `dataset_url`, `instructions_url`, `provenance.source_urls`와 연결 카드의
근거 URL은 메뉴 위치를 나타내는 `currMenu`·`topMenu` 같은 파라미터를 뺀
`https://www.aihub.or.kr/aihubdata/data/view.do?dataSetSn=<번호>` 형태로 적습니다. 같은 페이지가
항목마다 다른 URL로 기록되는 것을 막기 위한 규칙입니다. 오프라인 adapter는 제공처가 배포한 링크를
그대로 옮기므로 이 규칙을 자동 적용하지 않으며, 사람이 `draft`를 승격할 때 위 형태로 맞춥니다.
