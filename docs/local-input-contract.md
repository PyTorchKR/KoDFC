# 확보한 로컬 입력의 처리 계약

이 계약은 F07~F10의 로컬 실행 경계다. 이미 확보한 단일 파일에 출처·버전·SHA-256·크기와
허용 작업을 대응시킨다. 새 다운로드, 제공처 승인, 권리 판단을 수행하지 않는다.
`permitted_actions`와 근거 URL은 사용자의 선언이며 그 자체로 실행 승인이 되지 않는다.

## 현재 구현

- `LocalInputContract`: `local-input` JSON Schema와 추가 경로·공개 URL 검사.
- `load_input_contract`: 64 KiB 이하 JSON, 중복 키·비유한 수치·과도한 중첩 거부.
- `read_authorized_input`: 명시적 `allowed_root`, 호출자의 별도 `authorized=True`, 허용 작업,
  카탈로그 ID·출처 ID·원본 ID·출처 URL의 정확한 일치, 크기·SHA-256을 모두 확인.
- `profile_authorized_input`: 기존 로컬 프로파일러를 재사용하고 실제 읽은 snapshot의 지문이
  승인한 파일과 같은지 확인. 기존 `profile-report` 형식·한도·표본·재현 명령을 보존.

공통 descriptor I/O로 symlink·hardlink·중간 경로 교체를 거부한다. 파일은 최대 64 MiB이며
원천 바이트는 동일 로컬 프로세스 안의 recipe에만 전달한다. MCP, 로그와 공개 보고서에
전달하지 않는다. 프로파일 보고서도 자동 게시하지 않는다. 라벨 값은 기존 기본값에 따라
가리며 로컬에서 명시적으로 선택한 옵션만 적용한다.

`version`은 사용자 선언이다. SHA-256 일치는 파일의 동일성을 확인할 뿐 공식 출처나
라이선스의 진위를 증명하지 않는다. 카탈로그의 `unknown`·`not_assessed`를 승격하지 않는다.
실제 권리 근거 검토와 사용자의 허용 확인은 호출 프로그램의 책임이다.

## 형식과 호환성

`schemas/local-input.schema.json`은 기존 catalog·card·profile 스키마와 분리된 추가 형식이다.
기존 v0.1 자료의 변환은 필요 없으며 기존 필드는 바꾸지 않는다. `kodfc schema show local-input`
및 기존 MCP `get_schema`로 구조만 조회할 수 있다. MCP 도구 개수는 여섯 개로 유지한다.
`cpu_baseline`은 허용 작업 식별자이며 모델 실행기를 자동으로 선택하거나 실행하지 않는다.

합성 예제는 `tests/fixtures/local-input/`에 있다. 실제 입력 계약·파일은 공개 Git에 넣지 않는다.
작업 CLI·취소/재시도·고정 CPU recipe·실제 stdio 에이전트 연결은
[로컬 작업 흐름](local-workflow.md)에 설명한다. `cpu-baseline`도 기존 스키마와 분리한
추가 형식이며 `get_schema`로 조회할 수 있다. 두 형식의 추가는 기존 MCP 도구를 늘리지 않는다.
