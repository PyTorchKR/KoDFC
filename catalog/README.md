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
