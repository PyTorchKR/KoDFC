# problem_spec 형식

```json
{
  "goal": "한국어 고객 문의에 답하는 QA 모델을 미세조정한다",
  "data_role": "finetuning",
  "requirements": [
    {"id": "biz", "kind": "commercial_use", "priority": "must"},
    {"id": "lang", "kind": "language", "priority": "must", "value": ["ko"]},
    {"id": "cols", "kind": "required_fields", "priority": "must", "value": ["question", "answer"]},
    {"id": "n", "kind": "min_records", "priority": "should", "value": 10000},
    {"id": "tone", "kind": "custom", "priority": "should", "value": "상담 말투의 문장을 포함해야 함"}
  ]
}
```

`data_role`: `training`, `finetuning`, `rag`, `evaluation`, `analysis`, `other` (생략 가능)

| kind | value | 무엇과 대조하나 |
|---|---|---|
| `commercial_use` | 생략 | 제공처가 밝힌 표기가 알려진 라이선스 식별자와 정확히 같을 때만 판정 |
| `redistribution` | 생략 | 위와 같음 |
| `no_approval` | 생략 | 접근 조건(`open`은 충족, 승인·동의 필요는 미충족, 키 방식은 미확인) |
| `language` | 문자열 목록 | 제공처가 밝힌 언어. 모두 포함해야 충족 |
| `modality` | 문자열 목록 | 제공처가 밝힌 모달리티 |
| `task` | 문자열 목록 | 제공처가 밝힌 태스크 |
| `format` | 문자열 목록 | 프로파일의 형식, 없으면 제공처 표기. 하나라도 있으면 충족 |
| `required_fields` | 문자열 목록 | 프로파일의 열 이름. `report_id`가 있어야 판정 |
| `min_records` | 정수 | 프로파일의 레코드 수, 없으면 제공처 표기 |
| `max_size_bytes` | 정수 | 프로파일의 전체 크기, 없으면 제공처 표기 |
| `updated_after` | `YYYY[-MM[-DD]]` | 제공처가 밝힌 수정일 |
| `custom` | 문장 | 코드로 판정하지 않음. 항상 `unknown`이며 사람이 확인 |

`priority`는 `must`(기본) 또는 `should`다. 필수 조건이 하나라도 `not_met`이면 결론은
`excluded`, 필수 조건에 `unknown`이 남으면 `needs_verification`, 그 밖에는 `candidate`다.

요구조건을 만들 때:

- 사용자가 말한 조건만 넣는다. 추측한 조건은 넣기 전에 묻는다.
- 도메인·말투·대표성처럼 코드로 확인할 수 없는 조건은 `custom`으로 넣어 "사람 확인 필요"로
  남긴다.
- 자료를 받아 프로파일한 뒤에는 같은 `problem_spec`에 `report_id`를 더해 다시 호출한다.
