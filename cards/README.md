# Dataset Fitness Cards

Fitness Card는 데이터셋의 종합 순위가 아니라, 확인한 범위와 근거를 바탕으로 활용 조건,
품질 신호, PyTorch 활용 가능성과 주의사항을 기록하는 문서입니다.

카드는 제공처에 따라 다음 디렉터리에 저장합니다.

- `cards/aihub/`
- `cards/data-go-kr/`
- `cards/seoul-open-data/`
- `cards/community/`

파일명은 `<dataset-id>.yaml`을 사용하고, 다음 명령을 통과해야 합니다.
카드를 생성한 뒤에는 `catalog/datasets.jsonl`의 해당 데이터셋 항목에
`card_path: cards/<source>/<dataset-id>.yaml`을 추가하여 연결합니다.

```bash
uv run kodfc card init \
  --repository-root . \
  --dataset-id <dataset-id> \
  --reviewer <contributor-id>
uv run kodfc card validate cards/<source>/<dataset-id>.yaml
uv run kodfc repository status --repository-root .
```

`card init` 결과는 자동 생성된 `metadata` 수준 초안입니다. 공식 문서와 원본 또는
공개 샘플을 실제로 검토한 범위만 사람이 보완하고, 확인하지 않은 권리·품질·PyTorch
상태는 `unknown` 또는 `not_assessed`로 유지합니다. 연결되지 않은 카드가 남아 있으면
`repository status`가 실패하므로 카드 경로를 연결한 뒤 다시 검사해야 합니다.

실제 카드 작성 전에는 `docs/schema-v0.1.md`, `CONTRIBUTING.md`,
`tests/fixtures/card-valid.yaml`을 확인해 주세요.
