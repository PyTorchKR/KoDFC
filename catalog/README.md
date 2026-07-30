# KODFC 데이터셋 카탈로그

`datasets.jsonl`은 한 줄에 하나의 JSON 객체를 저장합니다. 각 항목은
`schemas/dataset-catalog.schema.json` v0.1을 만족해야 합니다.

```bash
uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc catalog search catalog/datasets.jsonl --modality text --language ko
```

`sources.yaml`은 데이터 제공처 ID와 공식 주소를, `taxonomy.yaml`은 KODFC가 사용하는
모달리티·태스크·도메인 분류체계를 정의합니다.

현재 `datasets.jsonl`에는 공식 출처로 확인한 초기 데이터셋 3개와 문서 수준의
자동화 보조 평가 카드 초안 2개가 연결되어 있습니다. 이후 항목은 GitHub 이슈와
사람의 리뷰 절차를 거쳐 확장합니다.
