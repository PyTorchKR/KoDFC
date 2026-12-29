# 자주 보는 오류 코드

| code | 뜻 | 할 일 |
|---|---|---|
| `PROVIDER_AUTH_REQUIRED` | 제공처 키가 없음 | 사용자가 터미널에서 `kodfc auth set <제공처>` 실행 |
| `PROVIDER_AUTH_FAILED` | 키가 거부됨 | 키와 제공처의 활용신청·승인 상태를 사용자가 확인 |
| `PROVIDER_ACCESS_NOT_APPROVED` | 승인·동의가 필요한 자료 | 제공처 누리집에서 신청·동의 후 다시 시도 |
| `PROVIDER_RATE_LIMITED` | 호출 한도 초과 | 잠시 뒤 다시 시도 |
| `PROVIDER_UNAVAILABLE` | 연결 실패·제공처 오류 | 잠시 뒤 다시 시도 |
| `PROVIDER_RESPONSE_INVALID` | 제공처 응답 형식이 예상과 다름 | 다른 제공처로 진행하고 이슈로 알림 |
| `CAPABILITY_DISABLED` | 서버 시작 때 권한이 꺼져 있음 | 사용자에게 `--enable` 변경 안내. 우회 금지 |
| `DOWNLOAD_TOO_LARGE` | 내려받기 상한 초과 | 파일을 골라 받거나 사용자가 상한을 늘림 |
| `FILE_SELECTION_REQUIRED` | 파일을 골라야 함 | `list_dataset_files`의 `file_id` 지정 |
| `DOWNLOAD_TARGET_EXISTS` | 같은 파일이 이미 있음 | 이미 받은 자료를 그대로 사용 |
| `INVALID_LOCATION`, `LOCATION_NOT_FOUND` | 위치가 잘못됨 | `list_workspace`의 값을 그대로 사용 |
| `PREVIEW_NOT_ALLOWED` | 원문 미리보기가 꺼진 데이터 루트 | `profile_data` 통계만 사용 |
| `UNSUPPORTED_ENCODING` | UTF-8·CP949·UTF-16(BOM 포함)으로 읽을 수 없는 파일 | 사용자에게 UTF-8로 다시 저장해 달라고 안내 |
| `INVALID_PROBLEM_SPEC` | 문제 정의 형식 오류 | 오류 문구가 가리키는 필드 수정 |
| `PUBLICATION_BLOCKED` | 계획에 막는 항목이 있음 | `blocking`을 사용자와 해결 후 다시 준비 |
| `PUBLICATION_STALE` | 계획 이후 파일이 바뀜 | `prepare_publication` 다시 실행 |
| `PUBLICATION_ALREADY_DONE` | 이미 올린 계획을 다시 올리려 함. 동의 한 번은 업로드 한 번에만 쓰임 | 다시 올려야 하면 새 계획을 만들어 사용자 동의를 다시 받음 |
| `CONFIRMATION_REQUIRED` | 사용자 동의가 없음 | 계획을 보여 주고 동의를 받음 |
| `JOB_LIMIT_REACHED` | 작업이 이미 2개 실행 중 | `get_job`으로 끝나기를 기다림 |
| `JOB_NOT_FOUND` | 없는 `job_id` | 작업을 시작한 도구가 준 값을 그대로 사용 |
| `JOB_CANCELLED` | 취소된 작업 | 사용자에게 확인한 뒤 필요하면 다시 시작 |
| `JOB_INTERRUPTED` | 서버가 작업 중에 종료됨 | 다시 시작 |
| `REPORT_MISMATCH` | 다른 자료의 프로파일을 넘김. 카탈로그 항목은 출처 ID로 받은 위치를 정하며, 정할 수 없는 항목에는 받은 자료의 프로파일을 쓸 수 없음 | 그 데이터셋을 받은 위치를 프로파일한 `report_id` 사용. 받은 자료라면 `제공처:ID` 참조로 검토 |
| `NO_DOWNLOADABLE_FILES` | 이 도구로 받을 수 있는 파일이 없음 | 제공처에서 직접 받아 데이터 루트에 두도록 안내 |
| `INTERNAL_ERROR` | 예상하지 못한 오류 | 같은 입력으로 반복되면 이슈로 알림 |
