# 변경 기록

이 프로젝트는 [Semantic Versioning](https://semver.org/)을 따릅니다.

## 0.1.0 - 개발 중

### 2026-12-29 CP949 파일과 개인정보 점검

- `profile_data`·`kodfc profile`·`preview_data`: CP949(EUC-KR)와 BOM이 있는 UTF-16 파일을 읽음. CP949
  CSV의 미리보기가 경고 없이 깨진 글자로 나오고 프로파일이 이유 없이 실패하던 문제. 프로파일은
  변환해 읽은 파일 수를 `warnings`에, 미리보기는 `encoding`에 적음. 어느 인코딩으로도 읽을 수 없는
  파일은 `UNSUPPORTED_ENCODING`으로 거부
- `prepare_publication`의 개인정보 점검: 외국인등록번호, 하이픈 없는 주민등록번호, 공백·점·괄호·`+82`로
  쓴 휴대전화번호를 찾음. 이런 형식이 점검을 그대로 통과하던 문제. 하이픈 없는 13자리 숫자는
  바코드일 수 있어 `possible_resident_registration_number`로 따로 셈
- 개인정보 점검: UTF-16 파일을 읽고, 글자로 해석하지 못한 파일은 `not_scanned_file_count`로 셈. 하나도
  찾지 못하고도 검사한 파일로 세던 문제
- 개인정보 점검: 공백 없는 긴 문자열(base64 등)이 있는 파일에서 이메일 검사가 길이의 제곱만큼
  느려져 작업이 끝나지 않던 문제

### 2026-12-29 작업 순서, 취약 의존성, 공개 상태 문구

- `get_setup_status`: `recent_jobs`가 시작한 순서의 역순으로 나옴. 시각을 초 단위로만 비교해, 같은
  초에 시작한 작업은 오래된 것이 먼저 나오고 10개가 넘으면 최신 작업이 빠지던 문제. CI가 가끔
  실패하던 원인이기도 함
- 의존성: 취약점이 알려진 버전을 `uv.lock`에서 올림(`mcp` 2.4.1, `pyjwt` 2.15.1, `cryptography`
  51.0.1, `httpx2`·`httpcore2` 2.18.4, `filelock` 4.7.0, `opentelemetry-api` 1.46.2, `setuptools`
  84.2.1, `pytest` 9.2.0). 개발 의존성 `pytest`의 상한을 `<10`으로 넓힘
- 공개 카드와 HTTP `User-Agent`, `community` 출처의 주소를 `PyTorchKR`로 고침. 없는 주소
  (`github.com/PyTorchKorea`)를 가리키던 문제
- 문서: 저장소가 2026-11-25부터 공개 상태인 것을 README·설치 안내·기여 가이드·유지보수 정책에 반영

### 2026-11-28 실제 서버 점검 반영

- `profile_data`: `report_id`를 내용 지문·위치·프로파일 옵션으로 정함. 내용이 같은 파일을 다른
  위치나 다른 옵션으로 프로파일하면 나중 보고서가 앞의 것을 덮어써, 먼저 받은 `report_id`가 다른
  위치(열 이름이 가려진 보고서 포함)를 가리키던 문제
- 공개 카드: 제공처가 준 제목·이용조건 문구를 한 줄의 글자로만 옮기고, 주소는 `http(s)`일 때만
  링크로 만듦. 제공처 문구의 줄바꿈과 Markdown 문법이 게시자의 카드에 제목·링크를 만들던 문제
- `publish_dataset`: 이미 올린 계획은 `PUBLICATION_ALREADY_DONE`으로 거부. 동의 한 번으로 같은
  계획을 여러 번 올릴 수 있던 문제. 다시 올리려면 새 계획을 만들어 동의를 다시 받음
- CI: 설치본 smoke test 앞에 의존성 캐시 준비 단계 추가. `uv sync --frozen`만 한 캐시에서는
  wheel의 오프라인 설치가 의존성 버전을 찾지 못해 원격 CI가 실패하던 문제
- 문서: 원격 저장소 주소(`PyTorchKR/KoDFC`, 현재 비공개)를 README·설치 안내·기여 가이드에 반영

### 2026-11-26 문서와 기여 안내 정비

- README: 왜 필요한지, `assess_fit` 결과 예시, MCP 도구 19개 목록, 자주 묻는 질문, 참여 방법 추가.
  커넥터 검증 상태를 2026-11-25 키 없는 실제 호출 결과에 맞춤
- 문서 안내(`docs/README.md`) 추가: `docs/` 전체를 독자와 목적별로 묶음
- 프로젝트 소개: 워크벤치 구조·원칙·하지 않는 것·현황·열린 질문을 재설계 기준으로 갱신
- 기여 가이드: 첫 기여 순서, 이슈 템플릿 안내, 개발 중인 MCP 서버 띄우기, 문서 작성 규칙 추가.
  이미 채택한 기능을 범위 밖으로 적던 목록을 현재 범위로 고침
- 행동강령(적용 범위, 데이터 관련 원칙, 집행 단계)과 보안 정책(보안 문제로 보는 것, 키 노출 시
  조치) 보강. 이슈 템플릿에 "사용 경험·환경 보고" 추가, 커넥터 템플릿이 정상 동작 확인도 받음
- 로드맵 7절·설계 제안 문서·알려진 제한·카탈로그 MCP 안내의 채택 전 상태 문구를 고침

### 2026-11-25 실제 실행 점검 반영

- `assess_fit`: 카탈로그 `dataset_id`로 검토할 때도 프로파일이 그 항목의 받은 위치(출처 ID 기준)의
  것인지 확인. 다른 데이터셋을 받은 위치의 프로파일이 근거로 쓰이던 문제. 출처가 워크벤치
  제공처가 아닌 항목에는 받은 자료의 프로파일을 쓰지 않음(데이터 루트 자료는 그대로 허용)
- 공공데이터포털: 상세 JSON의 `license` 객체(`CreativeWork`)에서 문구와 주소를 나눠 옮김.
  파이썬 표기(`{'name': …}`)가 이용조건 문구로 나가고 주소가 버려지던 문제. 제공처 응답의 객체
  값은 어디서도 문구로 옮기지 않음
- AI Hub: 파일 목록 이름에 상위 폴더 경로를 붙임. 원천데이터·라벨링데이터의 같은 이름 파일을
  구분할 수 없던 문제
- `kodfc-mcp`를 대상 없이 실행하면 필요한 인자를 알림(일반 오류 문구로 바뀌던 문제)

### 2026-11-24 3차 코드 리뷰 반영

- 내려받기: `Content-Length`보다 적게 온 본문은 오류로 처리(잘린 파일을 완료로 기록하던 문제).
  로컬 저장 실패는 `WORKSPACE_UNAVAILABLE`. 포트가 바뀌는 리다이렉트에서도 인증 헤더 제거
- 다시 받기: 같은 이름에 내용이 다르면 받은 시각을 붙인 새 이름으로 저장(이전에는 전부 받은 뒤
  거부). 같은 데이터셋의 동시 내려받기는 폴더별 잠금
- 출처 기록·프로파일 보고서·공개 계획을 임시 파일에 쓴 뒤 교체(쓰다 실패해도 기존 기록 유지)
- 공공데이터포털: 받은 행 수로 끝을 판단(서버의 쪽 크기 제한, 틀린 전체 건수에서 잘리던 문제)
- Hugging Face: `file_ids`를 주면 전체 목록을 읽지 않음(파일이 매우 많은 저장소도 받을 수 있음)
- 수집 색인: 색인을 한 번만 엶. `kodfc mcp verify-index`로 첫 전체 검증을 미리 실행. 검증 기록의
  소유자·권한 확인, 기록 문제는 전체 검증으로 대체
- 작업: 멈출 수 없는 작업을 취소해도 동시 실행 제한에서 빠지지 않음
- 인증키: ASCII 밖 글자가 든 키 저장·복구
- 워크벤치 오류 코드 전부에 다음 행동 안내, 누락을 막는 테스트 추가

### 2026-11-24 MCP 구조 재점검: 작업 방식, 색인 시작 시간

- 작업 방식 `kodfc.jobs`: `download_dataset`·`profile_data`·`prepare_publication`·`publish_dataset`이
  `{job_id, state, result, error}`를 반환. 짧은 작업은 `wait_seconds`(기본 20초) 안에 결과 포함.
  새 도구 `get_job`(최대 50초 대기)·`cancel_job`. 작업 기록은 작업공간 `jobs/`, 서버가 중간에
  끝난 작업은 `interrupted`. 동시 실행 2개
- 수집 색인 `--index-verification cached`(서버 기본): 전체 검증에 한 번 성공하면 파일 identity와
  manifest가 같은 동안 전체 지문 대조와 표 전체 읽기를 건너뜀. 실제 색인(3.5GB)에서 첫 시작
  49.3초, 이후 MCP 초기화 0.6초. 라이브러리 기본은 `always`
- 내려받기: 같은 지문의 파일이 이미 있으면 받은 것으로 처리, 다른 내용이면 아무것도 옮기지 않음.
  옮기다 실패하면 되돌림. 다른 호스트로 리다이렉트될 때 `User-Agent`·`Accept` 외 헤더 제거
- 공공데이터포털: Swagger 기준으로 검색 필드 정정, 자동 변환 API로 내려받기(행 수 상한에서 끊기면
  `incomplete`·`note`로 표시), Swagger 경로 형식 제한
- AI Hub: 키가 있으면 공식 메타데이터 API로 키워드 검색·상세 조회, 502·503과 함께 온 본문 처리,
  키 거부 판정 문구 정정. Hugging Face: 파일 목록 다음 쪽, 끝나지 않는 목록 거부
- 워크벤치는 MCP로만 제공(CLI는 `kodfc auth`만). 독립 코드 리뷰 2차 반영(주요 8건)

### 2026-11-24 에이전트 워크벤치 재설계

[재설계안](docs/redesign-2026-11.md) 채택(로드맵 결정 대기 D3). 지원사업 gate 기준은 그대로

- 제공처 커넥터 `kodfc.providers`: 공공데이터포털·AI Hub·KOSIS·Hugging Face의 실시간 검색·상세·
  파일 목록·내려받기. 사용자의 인증키 사용. 합성 응답으로만 테스트(실제 호출 미검증)
- 인증키 `kodfc.secrets`와 `kodfc auth set/status/remove`: 환경변수 우선, 사용자 설정 파일(0600).
  키는 인자·응답·오류·기록에 나오지 않음
- HTTP `kodfc.http`: HTTPS·허용 호스트만 호출, 리다이렉트 때 호스트가 바뀌면 인증 헤더 제거,
  크기 상한, 쿼리를 뺀 오류 문구
- 작업공간 `kodfc.workspace`: 도구는 `downloads/…`·`@루트/…` 위치만 받음. 심볼릭 링크·루트 밖
  거부. 받은 자료에 출처 기록(`.kodfc-source.json`)
- 분석 `kodfc.analysis`: 기존 프로파일러를 MCP에서 호출. 원문(열 이름·라벨 값·미리보기)은 받은
  공개 자료와 `:preview`로 등록한 데이터 루트에서만 공개
- 적합성 `kodfc.fit`: `problem_spec`의 요구조건별 `met`·`not_met`·`unknown`, 근거, 다음 행동.
  종합 점수 없음. 라이선스 조건은 알려진 공개 라이선스 표기에서만 읽음
- 공개 `kodfc.publish`: 점검(파일 지문, 개인정보 형태 검사, 권리 확인) → 계획 저장 → 사용자
  확인 → 업로드. 기본 비공개. `huggingface_hub`는 선택 의존성 `kodfc[hf]`
- MCP: `--workspace`를 주면 워크벤치 도구 11개 등록. 카탈로그 없이도 서버 실행 가능
  (`kodfc-mcp --workspace DIR`). 권한 `--enable network,download,publish`(기본 `network`)
- 오류 계약: 새 오류 코드의 `next_action`, `PROVIDER_RATE_LIMITED`·`PROVIDER_UNAVAILABLE`은
  `retryable: true`
- 에이전트 스킬 `skills/kodfc`(SKILL.md와 참고 문서)
- 지원사업 수락·증거·릴리스 검증 모듈 12개를 `kodfc.program` 하위 패키지로 이동(동작 변경 없음)
- README 재작성(이전 내용은 `docs/history/readme-2026-10.md`), 제공처 커넥터 안내, 기여 가이드에
  커밋 규칙·워크벤치 규칙 추가, 제공처 이슈 템플릿

### 2026-10-16 MCP 응답 크기 상한과 Claude 클라이언트 검증

- 새 `kodfc.mcp_budget`: MCP 응답을 압축 JSON 기준 추정 16,000토큰(ASCII 3자=1, 그 밖의 문자
  1자=1)·40,000자 이하로 맞춤. Claude Code는 도구 결과가 기본 25,000토큰 또는 50,000자를 넘으면
  대화에 넣지 않는다.
  실제 수집 색인에서 4만 자 초과 항목 약 1,200건, 10만 자 초과 47건(최대 1.5MB)이 해당
- 상한을 넘는 `get_dataset`·`kodfc://datasets/{id}`·`full` 검색 항목은 `provider_metadata`만
  줄임: 긴 인라인 `data:` URI를 표시로 바꾸고, 그래도 크면 큰 하위 값을
  `{"kodfc_omitted": {pointer, type, length, approx_tokens}}`로 바꿈. license·access 등은 그대로
- `get_dataset`에 `pointer`(RFC 6901, `/provider_metadata` 아래)·`offset` 인자: 생략된 값을
  배열 원소·객체 키·문자열 글자 단위로 나눠 반환. 오류 코드 `INVALID_POINTER` 추가
- 검색 페이지는 상한에 닿으면 `limit`보다 적게 담고 `size_limited: true`, `next_offset`으로 이어 봄
- 스키마 리소스 설명의 고정 `v0.1` 표기를 실제 최신 버전으로 수정
- Claude Code 2.1.301(claude-sonnet-5-5)에서 실제 데이터로 도구 6개·오류·페이지·리소스·prompt와
  큰 항목 나눠 보기를 검증. 절차와 설정은 `docs/mcp-preview.md`의 Claude 절
- 컴퓨터별 절대경로가 들어가는 프로젝트 `.mcp.json`을 Git에서 제외
- Claude Desktop 확장 원본 `integrations/claude-desktop`(manifest 0.3, `server/launch.sh`)과
  `scripts/build_claude_desktop_extension.py`. 저장소 `.venv`로 서버를 띄우고 수집 색인·저장소를
  폴더 내용으로 구분. 이 Mac의 Claude Desktop에 설치해 실제 색인 1,311,959건으로 호출 확인
- Claude Code 대응: URI 템플릿을 나열하지 않는 클라이언트를 위해 instructions와 고정 리소스
  `kodfc://guide`에 템플릿·크기 상한·오류 형식을 적음. 카드 리소스 설명에 이유 확인 방법 추가
- `plan_dataset_selection` 인자를 모두 선택으로 바꾸고 명령과 함께 쓴 문장 전체를 해석하도록
  안내(Claude Code는 prompt 인자를 공백으로 나눠 앞부분만 넘김)
- 실제 색인 1,311,959건 전수 검사: 모든 `get_dataset` 응답이 상한 안, 상한 이하 항목은 그대로,
  상한 초과 1,205건은 생략 표시를 모두 따라가 원래 값으로 다시 맞춰짐

### 2026-10-15 수집 목록 단일 MCP 서버 전환

- `python -m kodfc.inventory_index`에 `--resume`·`--time-budget`: snapshot 단위·검색 표 5만 행
  단위 커밋, 이어 갈 때 계획과 완료 snapshot 지문 재확인, 생성 중 다른 작업 잠금
- 검색 표 삭제·생성을 한 트랜잭션으로 묶고, 완료 전과 색인을 열 때 검색 표 행 수를 항목 수와
  대조(중단된 실행이 남긴 빈 검색 표가 완료로 처리되던 결함 수정). 생성 중 FTS 자동 병합 중지
- F02 완료 보고서 516개 snapshot을 0.2.0 inventory로 변환한 단일 색인(1,311,959개) 생성.
  이전 17개 서버 항목 누락 0건 대조 후 프로젝트 Codex 설정을 서버 하나로 전환

### 2026-10-15 스키마 버전 정책과 catalog·card 0.2.0

- 스키마별 semver 등록부 `SCHEMA_VERSIONS`, 버전별 파일·`$id`, 문서 선언 버전으로 검증.
  0.1.0 파일은 동결. `kodfc schema show --schema-version`, MCP `get_schema(version)`
- catalog 0.2.0: `tier`(inventory·curated), 빈 분류 배열(미분류), `provider_metadata`,
  `access.basis`·`license.basis`. `reviewer_checked`는 `last_verified_at` 필요, inventory 금지
- Fitness Card 0.2.0: 판정·관찰·발견의 `basis`, `subject`(카탈로그 항목 해시), `recommended`
  빈 배열 허용, `published`는 사람 reviewer만. 제공처 문서만 근거면 `verified` 불가
- 오래된 0.2.0 카드는 저장소 상태 문제와 `CARD_STALE` 오류로 보고
- `kodfc catalog migrate --tier`, `kodfc card migrate --catalog`: 새 파일만 쓰는 결정적 변환
- `python -m kodfc.inventory_index --migrate-tier inventory`: snapshot은 그대로 두고 색인만 0.2.0
- `kodfc card init` 초안을 0.2.0으로 생성(카탈로그 값은 `not_verified`·`provider_declared`)
- 검색·MCP·CLI에 `tier` 필터, MCP 요약에 `tier`
- 저장소 catalog 3건을 `curated` 0.2.0으로, AIHub 카드 2건을 0.2.0으로 변환. 제공처 페이지만
  근거인 `access`·`documentation` 판정을 `not_verified`로 낮춤
- `poc_model_metadata_agent`가 0.2.0 `provider_metadata`를 우선 사용

### 2026-10-15 설계 리뷰 P1 후속

- `kodfc.catalog_backend`: 저장소·수집 색인 공통 `CatalogBackend` Protocol, 검색 인자 검증
  `validate_search_window`, `open_catalog_backend`. MCP 서버와 workflow가 이 계약만 사용
- `inventory_index`가 `repository`·`catalog`의 비공개 함수를 import하지 않도록
  `normalize_sources_document`·`normalize_taxonomy_document`·`catalog_search_text`로 공개
- 검색 필터 `domain`·`status`·`has_card`를 두 백엔드·MCP·CLI `repository search`에 추가
- 새 수집 색인에 FTS5 trigram 표를 만들어 3자 이상 검색어에 사용. 결과는 기존 부분 문자열
  검색과 같고, 2자 이하 검색어와 이전 색인은 기존 스캔을 사용
- `workflow plan --inventory-index`, 읽기 전용 MCP 리소스
  `kodfc://datasets/{dataset_id}/local-input-template`, instructions·prompt의 로컬 처리 안내
- workflow 실패 시 고정 코드(`error.code`·`retryable`)를 기록하고 `retry`에서 지움. 상태
  요약에 `error`·`result` 추가, `workflow list`·`workflow result`(지문 대조) 명령, `--action`
- 작업 종류별 실행기 표(`_ACTIONS`)로 profile·cpu_baseline 분기를 정리
- MCP 서버 기동 시 수락·증거·수집기 모듈을 불러오지 않도록 `repository`의 감사 의존성을
  지연 import하고 `MAX_SHARD_BYTES`·artifact snapshot 타입을 하위 모듈로 이동(38 → 19 모듈)
- 리뷰 처리 현황은 `docs/design-review-2026-10-15.md`에 정리(P1-1·6·9는 위 0.2.0 항목)

### 2026-10-15 MCP 응답 계약 v0.2

- 도구 6개·읽기 전용 경계는 유지하고 MCP 경계의 응답 형태만 변경. 서비스·CLI 출력은 그대로
- 새 `kodfc.mcp_contract`: 검색 요약 projection, `next_offset`·`has_more`·`contract_version`
  페이지 필드, 고정 출력 모델(TypedDict), 오류 JSON과 `parse_tool_error`
- `search_datasets`에 `view`(`summary` 기본, `full`) 추가. 실제 전체 색인 20건 응답 17.4KB → 9.2KB
- 모든 도구 인자에 설명, 분류체계·접근 조건·스키마 이름 `enum`, `dataset_id` `pattern` 공개
- 분류체계에 없는 필터 값은 0건 대신 `INVALID_FILTER`로 거부하고 허용 값을 안내
- 도구 오류 본문을 `{"error": {code, message, retryable, next_action}}` JSON으로 통일
- `KODFCError.code`·`detail` 추가(기존 메시지 형식 유지), 리소스 오류 분류를 코드 기반으로 변경
- `get_schema` 설명에서 MCP 에이전트가 실행할 수 없는 CLI 안내를 지원 이름 목록으로 교체
- `get_catalog_status`에 `contract_version` 추가, instructions·prompt에 페이지·오류 안내 추가
- `poc_catalog_agent`가 `INVALID_FILTER`를 일치 0건으로 처리

### 2026-10-15 설계 리뷰 P0 수정

- MCP `search_datasets`와 `repository search`에서 `limit`을 생략하면 20과 서버
  `--max-results` 중 작은 값을 사용. 이전에는 `--max-results`가 20 미만이면 인자 없는 검색이
  항상 `INVALID_LIMIT`으로 실패
- `search_datasets` 입력 스키마에 `limit`·`offset`의 설명과 `minimum`·`maximum`을 서버 설정에
  맞춰 공개. 범위 밖 값의 오류 코드는 그대로 유지
- MCP 서버가 직접 쓰는 `pydantic`을 의존성에 명시(`uv.lock`은 해당 2줄만 변경)
- workflow 이벤트가 읽기 상한 500개를 넘어 작업이 영구히 `WORKFLOW_STATE_INVALID`가 되던
  문제 수정. `retry`·`run`이 새 주기 전에 여유를 확인하고 `WORKFLOW_RETRY_LIMIT`으로 거부
- worker가 사라진 `running`·`cancel_requested` 작업을 `cancel`이 `cancelled`로 종결하고,
  `status`·`cancel` 출력에 `worker_active` 추가
- `status`가 상태 잠금 없이 읽어 동시 저장 중 손상으로 오판하던 문제 수정
- 비차단 worker 잠금이 상태 확인과 순간적으로 겹쳐도 바로 `WORKFLOW_BUSY`가 되지 않도록
  짧게 재시도
- 회귀 테스트 8개 추가. 기존 코드에서는 모두 실패함을 확인

### 2026-10-14 로컬 입력 계약과 기존 AIHub 결과 통합

- 별도 `local-input` 스키마와 명시적 로컬 처리 권한·출처·파일 지문 검사 추가
- 기존 프로파일러가 실제 읽은 snapshot의 지문 대조로 검사 이후 입력 교체 거부
- 기존 catalog·card·profile v0.1 형식과 여섯 읽기 전용 MCP 도구 유지
- 별도 `workflow plan/run/status/cancel/retry`, 비공개 작업 이력과 worker 잠금 복구 추가
- `cpu-baseline` 계약의 고정 선형 추세 모델과 실제 stdio 에이전트 연결
- 기존 KOSIS 36개월 입력으로 프로파일·CPU 실행 재현; 신규 원천 다운로드 없음
- 보존된 AIHub 신규 2건을 추가 수집 없이 통합; 주1,311,581개·515 snapshot
- F01~F12 재개 범위와 수집 제한 기록; 사용자 승인에 따라 F02만 수집 재개

### 2026-10-10 여러 snapshot의 단일 MCP 조회

- 수집 보고서를 검증해 SQLite 색인을 만드는 `python -m kodfc.inventory_index` 추가
- `kodfc mcp serve`와 `kodfc-mcp`의 `--inventory-index`로 한 stdio 서버에서 전체 목록 검색
- 기존 여섯 도구·필터·응답 형식을 유지하고 전체 snapshot 순서의 페이지 이동 지원
- 중복 ID·출처 충돌·지문 불일치·미완료 색인 거부, 원본 카드와 분리된 검증 문서 보존
- 준비 명령만 새 로컬 파일을 작성하며 MCP는 읽기 전용; 의존성·공개 스키마 변경 없음

### 2026-10-03 공개 전체 목록 로컬 PoC

- 공식 AI Hub·공공데이터포털·서울시 CSV와 부산 일괄 JSON의 오프라인 검증·분할 명령
  `python -m kodfc.inventory`
- 원본 지문·예상/실제 행 수·격리 오류를 남기고 기존 읽기 전용 MCP 서버에 연결
- 실제 stdio 검색·상세 조회 클라이언트와 수집 범위·모델 연계 설계 문서 추가
- PoC의 `--inventory-report` 반복 입력과 보고서 전체의 출처 선택 지원; 중복 snapshot과 지문 불일치는 조회 전에 거부
- AI Hub 977개 ID 교차 확인, 부산 12,653개 고유 ID 추가 및 식별자 손상·부재 목록 분리 기록
- 기존 수집 YAML 재사용, 출력의 제공처 참조 검증과 snapshot별 MCP 연결 이름 충돌 방지
- KOSIS 13개 목록의 분류 중복 대조, 농식품·국어원·AIDA·MDIS·기상청과 지역 목록 확장
- 국가포털 연계 목록의 부분 수집 범위와 부산·경남의 국가 목록 중복 관계를 별도 기록
- 서울 부분 수집에서 격리된 중복 행이 채택 항목의 서비스 상태를 덮어쓰는 오류 수정
- MCP PoC가 완료 manifest·part 참조·카탈로그 지문을 확인하고 입력의 부분 상태를 반환
- 국가교통DB 공식 통계 화면의 공개 메뉴 `key=32`를 인증키로 오인하던 공통 URL 검증 수정;
  확인된 HTTPS 호스트·경로·기본 포트·값에만 적용하고 다른 인증 query는 계속 거부
- 충북 통계보고서의 공식 목록·게시물 경로에서 실제 폼으로 확인한 8개 `bbsNo`·`key` 조합을 공개 메뉴로 허용
- 카탈로그 v0.1 스키마, 기존 CLI 명령, 6개 MCP 도구와 공개 `__all__` 계약은 유지

### 2026-09-18 감사 점검 수정

- CP949 등 비 UTF-8 입력을 traceback 대신 검증 문제와 한국어 오류로 보고
- JSONL을 LF·CRLF로만 나누는 공용 `iter_jsonl_lines`를 도입해 U+2028·U+2029가 든 유효한 행을
  거부하지 않게 하고, 카탈로그 직렬화는 두 문자를 escape
- `repository search`·`mcp serve`의 범위 밖 `--max-results`를 종료 코드 2의 사용법 오류로 처리
- 자동화 reviewer 판정과 identity 정규화를 `kodfc.identities`로 통합. acceptance record에서도
  `claude`·`chatgpt`·`copilot`·`dependabot`·`ci` 같은 식별자를 사람으로 인정하지 않음
- Git 증거와 고정 ledger reader가 디렉터리를 장치·inode로만 비교해, 무관한 파일이 생겼을 때
  commit 없음이나 디렉터리 교체로 오판하지 않음. Git 명령 제한 시간은 10초
- 릴리스 검증용 Git 실행에 `--no-replace-objects`, `core.fsmonitor=false`, lazy fetch 차단을
  추가하고 루트 바로 아래의 `.git`만 인정해 상위 checkout의 Git 상태로 판정하지 않음
- 시각과 날짜의 선후를 문자열 앞부분이 아니라 KST로 옮긴 실제 시각으로 비교하고 RFC 3339
  parser를 하나로 통일
- acceptance record도 다른 ledger와 같은 hardlink·재개방 검사를 거치는 공용 reader로 읽음
- 고정 경로 no-follow reader, 중복 키·깊이 검사를 `secure_io`·`json_safety`로 통합하고 공개 URL
  안전성 규칙을 `kodfc.urls`로 옮겨 검증 모듈이 수집기 패키지를 불러오지 않게 함
- 로드맵 월·누적 최소 수량·최종 목표를 `kodfc.roadmap_plan` 한 곳에 두고, 버전이 들어가는
  canonical 명령과 release tag를 `kodfc.__version__`에서 만듦
- `tests/test_public_api_surface.py`에 `__all__` snapshot과 버전 단일 출처 검사를 추가하고,
  canonical gate 명령이 가리키는 테스트 경로의 실재를 검사
- 실제 저장소를 읽는 테스트가 현재 수량 대신 불변식을 검사해 데이터셋 추가와 첫 승인 기록이
  테스트를 깨지 않게 함
- CI의 7월 readiness 단계는 `monthly-gates.jsonl`을 고친 변경에서만 실패를 CI 실패로 취급
- 카탈로그 초안 세 건의 `last_verified_at`을 비우고, 신청 자격 표현을 공식 페이지의 “내국인”에
  맞추고, `aihub-116`의 미확인 `sample_available`을 `null`로 정정
- 로드맵 구현 상태를 2026-09-18 기준으로 재발행하고 일정 위험, 여덟 역할, 문서 간 불일치를 정리

### 2026-09-20 잔여 항목 처리

- 8월 gate의 분석 후보 계약을 구현: `analysis-candidate-record` 스키마, 고정 ledger
  `evidence/program/analysis-candidates.jsonl`의 validator, `kodfc evidence candidates` 명령과
  `tests/test_analysis_candidates.py`. 번들 스키마는 11개이며 새 이름은 목록 끝에 추가
- 자동화 식별자 토큰을 확실한 토큰과 모호한 토큰으로 나눠, `github-actions`·`ci`는 거부하고
  `ci-park` 같은 사람 ID는 인정
- 원격 CI matrix와 profile report reader를 공용 `secure_io` reader로, 남은 중복 키 hook을
  `json_safety.unique_json_object`로 통합. 저장소 서비스의 파일 열기에도 `O_NONBLOCK`을 적용
- readiness가 원격 CI matrix를 한 번만 검증해 release 검증과 공유하고, 출력의 죽은 필드
  `validator_available`을 제거
- 증명 commit 검사 도중 같은 `.git` 안에서 HEAD가 움직이면 거부
- sdist source 대조에서 파일마다 `git hash-object`를 실행하는 대신 같은 blob OID를 직접 계산
- 실제 카탈로그·카드·PyTorch 예제 문서의 AIHub URL을 `dataSetSn`만 남긴 형태로 통일하고
  `catalog/README.md`에 표기 규칙을 기록
- `--help` 화면의 머리말과 기본 옵션 설명을 한국어로 출력

### 2026-09-26 프로젝트 문서 재정비

- 배경·목적·대상 사용자·정보 모델·신뢰 모델·설계 원칙·열린 질문을 정리한
  `docs/project-overview.md` 추가
- 진행 중·결정 필요·차단·기여 환영 작업을 모은 작업 보드 `docs/current-work.md` 추가
- `docs/roadmap.md`를 채택된 v0.1 계획, 미채택 제품 방향 조정안, v0.2 이후의 세 층으로 재구성하고
  결정 대기 항목(D1~D6)을 추가. 월별 수량과 수락 기준은 바꾸지 않음
- `docs/roadmap-status.md`를 commit `931c082` 기준으로 다시 발행
- `README.md`를 입구 문서로, `CONTRIBUTING.md`를 외부 기여자용 안내로 다시 작성

### 그 밖의 개발 중 변경

- 공개 Python API의 지연 import(`__getattr__`)와 CLI 하위 명령의 지연 import
- 검증 경로 표준 라이브러리 벤치마크 `benchmarks/benchmark_validation.py`
- 재설계 검토 문서 네 편(기존 설계 현황, 권리·접근 조건, MCP 로드맵 조정안, 문제별 Fitness 분석)

### 기존 항목

- KODFC 저장소와 Python 패키지 기본 구조
- 메타데이터 카탈로그 JSON Schema v0.1
- Dataset Fitness Card JSON Schema v0.1
- 로컬 프로파일 집계 보고서 JSON Schema v0.1
- 카탈로그·카드 검증, 카탈로그 검색과 카드 초안 CLI
- argparse 사용법 오류의 한국어 출력과 잘못 입력한 값·절대경로 비노출
- JSON·CSV 메타데이터 수집·정규화 프레임워크와 CLI
- 저장된 JSON·CSV만 처리하는 AIHub 고정 snapshot offline adapter와 전용 CLI
- NIA 공공데이터포털의 공식 AIHub 데이터셋 정보 6열 CSV를 읽는 고정 형식 offline adapter
- 자동 수집 결과를 사람 검토 전 `draft`로 유지하고 `last_verified_at`을 비워 두는 안전한 기본값
- 확인하지 못한 공개 샘플 여부를 `null`로 보존하고 샘플 URL과 제공 여부를 교차 검증
- JSONL·CSV·TSV·TXT 로컬 프로파일러와 JSON·YAML·Markdown 출력
- 프로파일 보고서의 결정적 실행 환경 스냅샷과 선택적 카탈로그 `dataset_id` 연결
- 새 증거 필드가 없는 초기 v0.1 프로파일 보고서의 스키마 호환성 유지
- 단일 안전 스냅샷 기반 프로파일링, 열 이름 기본 비공개 처리와 교차 필드 무결성 검증
- 카탈로그 공개 URL의 인증정보 차단과 경로 경합에 안전한 원자적 출력
- 분석 원본·분석 디렉터리 보호 및 기존 프로파일 보고서 no-clobber 출력
- 중복 ID, 안전한 카드 경로와 근거 참조 의미 검증
- 카탈로그에 연결되지 않은 Fitness Card 탐지와 카드 초안 연결 안내
- 입력 크기·문서 깊이 제한, 중복 키·YAML alias 거부
- 카탈로그 메타데이터와 카드의 디렉터리 이탈·심볼릭 링크 방어
- 읽기 전용 `DatasetCatalogService`와 저장소 통합 CLI
- 구조 상태와 공개 목표 인정·제외 ID 및 사유를 분리하는 보수적 `repository audit`
- 고정 `acceptance/records.jsonl`의 사람 검토·owner 승인 선언을 실제 카탈로그·카드 값과 대조하는 acceptance audit
- 고정 program evidence JSONL의 공식 adapter 승인·외부 사용자 session·월별 gate를 검증하는
  `kodfc evidence status`와 세 versioned JSON Schema
- program evidence의 artifact SHA-256·사람 identity·인증 query·누적 수량 교차 검증과
  symlink·FIFO·oversize·중복 키·깊이·rename 경합 방어
- 게시 릴리스 tag·commit·HTTPS URL·remote matrix·wheel/sdist/SHA256SUMS·재다운로드 checksum·
  독립 사람 승인을 한 record로 묶고 실제 로컬 Git·artifact 상태와 대조하는 release evidence
- release ledger 구조 검증과 실제 게시 snapshot 검증을 분리하고, 정확한 `v0.1.0`만 목표 수량으로
  인정하는 `kodfc evidence release --strict-publication` 및 전용 수동 workflow
- release ledger의 sdist hash 순환 참조를 제거하는 tag→게시 후 증거 commit 2단계 절차와,
  tag 이후 고정 evidence 경로·clean worktree·sdist/tag source byte를 강제하는 strict 검증
- wheel·sdist를 전체 메모리에 올리지 않고 같은 descriptor에서 hash·크기·archive 구조와
  `METADATA`/`PKG-INFO`의 package name·version을 함께 검사하는 공용 package core
- release ledger·matrix·artifact의 symlink·FIFO·hardlink·oversize·unsafe path·중복/대소문자
  키와 filename 충돌 방어, 실제 record가 없을 때 명시적인 0건·미준비 보고
- 정확한 Linux/macOS x Python 3.12/3.13 원격 CI job·동일 commit·사람 승인을 검증하는
  고정 matrix schema와 validator
- monthly manifest의 선택적 audit 지문·인정 ID snapshot을 실제 repository/execution/program
  증거와 대조하는 누적 최소치·선행 gate·최종 release readiness
- 월별 canonical gate check ID·명령 성공, MCP owner, 동일 repository CI/review URL과 깨끗한
  게시 후 증거 commit을 readiness에 결속하는 gate 계약 강화
- 7월 canonical torch-free 명령의 shell quote 수정, 새 wheel 프로파일러 smoke와 CI 명령
  일치 회귀 검사, `evidence readiness --month 2026-07` 월별 종료 코드
- profile 보고서의 안전 경로·크기·schema·dataset·실행환경·fingerprint 중복과 공개 해시 모드 audit
- 카드 반환 전 local profile·PyTorch 저장소 상대경로 의미 검증과 계획 artifact 존재 검사
- 외부 profile report에 생성기와 동일한 집계·샘플링·중복 및 선언 실행 한도 교차 불변식 적용
- PyTorch artifact의 비차단 경로·kind별 suffix·일반 파일 검증 및 CPU 실행 `not_verifiable` 분리
- 동일 입력 profile 2회 실행의 명령·환경·fingerprint·보고서/집계 SHA-256 재현성 audit
- profile 실행 명령의 단일 canonical 생성, 두 보고서의 서로 다른 inode·동일 실행 context와
  카드 evidence 2건 연결 검증
- profile·대규모 profile 실행의 repository/source commit 선언, 승인 PR repository 일치,
  두 보고서와 현재 Fitness Card의 정확한 Git blob 결속 및 최신 manifest·원격 CI 교차 검증
- 모든 profile run의 구조화된 자원 사용량과 1 GiB/100만 레코드 규모·1시간/8 GiB 상한을
  검증하는 별도 `large_profile_execution` 목표 1건 교집합
- 원본·절대경로·hostname·환경 변수·stdout을 금지하는 `pytorch-run-report` 스키마와 validator
- 합성 fixture와 승인 데이터 CPU 실행, 현재 카드·source digest, 사람 owner·PR·CI를 대조하는 실행 acceptance
- 승인 authority·입력 fingerprint·실제 PR/CI URL·40자 commit SHA·카드 실행환경·label mapping을
  끝까지 연결하는 PyTorch 실행 증거 검증
- PyTorch CPU 실행 증거를 CPython 3.12.x로 제한하고 실제 관측 batch 차원과 label별 output
  tensor 참조·dtype·공개 관측값 계약을 교차 검증
- 공개 profile 3건과 CPU PyTorch 예제 2건 목표의 증거 교집합을 직접 출력하는 repository audit
- MCP Python SDK v2 기반 로컬 stdio 읽기 전용 실험판
- MCP 인메모리 프로토콜 및 실제 stdio 프로세스 테스트
- 설치된 wheel의 `kodfc-mcp` 진입점을 실제 stdio client로 왕복하는 CI smoke 검사
- CI OS·Python 매트릭스에서 acceptance ledger와 repository audit 무결성 필수 검사
- 코어 설치와 분리된 PyTorch 2.x 선택 의존성 및 Ubuntu·Python 3.12 CPU 예제 CI
- AIHub 569·71565 공개 구조를 축약한 합성 fixture, 분리된 CPU `Dataset`·`DataLoader`,
  실제 데이터 검증과 구분되는 Fitness Card `planned` artifact 연결
- AIHub 71565 계획 loader에 구현되지 않은 retrieval output을 지원 task 계약에서 제외
- AIHub 공식 메타데이터 3건과 문서 기반 Fitness Card 초안 2건
- `reports/`의 비데이터 placeholder 구조와 sdist 포함 정책
- wheel·sdist를 모두 포함하는 결정적 `SHA256SUMS` 생성과 엄격 검증 스크립트
- 중복·경로 이탈·링크·변조를 거부하는 wheel·sdist 내용 검사와 sdist 안전 추출
- 물리 아카이브 512 MiB 상한, casefold 경로 충돌 거부와 고정 안전 추출 권한
- 배포 snapshot에서 repository status·acceptance audit·program evidence status를
  재실행하는 CI gate
- 실제 owner·URL·tag를 미지정으로 유지하는 릴리스·제한·유지보수·보안 정책 골격
- 수집 초안에 카드 경로를 no-clobber로 연결하고 공개용 profile report를
  `draft` Fitness Card에 보수적으로 연결하는 CLI
- 합성 input으로 collect → validate → profile → card 연결을 실행하는
  clean-room 튜토리얼과 완전 workflow·artifact SHA를 요구하는 외부 session 검증
- 테스트, 문서, GitHub 기여 템플릿
- `v0.1` 지원 범위, 월별 acceptance gate와 `v0.2` 이후 범위 명확화
