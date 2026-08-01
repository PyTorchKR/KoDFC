# AIHub 71565 합성 CPU 로더

이 디렉터리는 AIHub의 [표 정보 질의응답 데이터 공개 구조](https://www.aihub.or.kr/aihubdata/data/view.do?currMenu=115&dataSetSn=71565&topMenu=100)를 축약해 만든 PyTorch 예제입니다. `fixture.synthetic.json`의 표·질문·답변은 모두 이 저장소를 위해 새로 만든 합성 값이며 AIHub 원본, 경량 샘플 또는 승인 데이터를 포함하지 않습니다.

공개 구조의 `Dataset`, `data`, `paragraphs`, `table_title`, `qas`, `is_impossible`, `answer.answer_start`, `answer.text`를 반영합니다. 답변 가능은 label 0, 응답 불가는 label 1로 매핑합니다. 이 이진 label은 데이터 품질 점수나 순위가 아닙니다.

토크나이저 모델을 다운로드하지 않도록 UTF-8 byte를 고정 ID로 변환합니다.
`dataset.py`는 `Dataset`을, `dataloader.py`는 식별자 순 정렬·`shuffle=False`·`num_workers=0`
계약을 갖는 `DataLoader`를 구현합니다.

```bash
uv run --extra pytorch python examples/pytorch/aihub-71565/dataloader.py
uv run --extra pytorch pytest tests/pytorch/test_aihub_71565_loader.py
```

합성 fixture 실행은 실제 승인 데이터 실행을 대신하지 않으며 연결 카드의 `pytorch.status`를 `loader_verified`로 승격하는 증거가 아닙니다.
