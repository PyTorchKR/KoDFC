# 제공처 커넥터 안내

워크벤치는 제공처마다 커넥터 하나를 둡니다. 커넥터는 사용자의 인증키로 제공처의 공개 API를
호출하고 결과를 공통 형식으로 옮깁니다. 이용조건과 접근 조건은 제공처가 밝힌 대로만 옮기고,
밝히지 않은 것은 `unknown`으로 둡니다.

## 1. 지원 제공처

| 제공처 | ID | 키가 필요한 일 | 키 환경변수 |
|---|---|---|---|
| 공공데이터포털 | `data-go-kr` | 검색, 내려받기 | `DATA_GO_KR_KEY` |
| AI Hub | `aihub` | 내려받기. 키가 있으면 키워드 검색·상세 조회도 됨 | `AIHUB_APIKEY` |
| KOSIS | `kosis` | 전부 | `KOSIS_API_KEY` |
| Hugging Face Hub | `huggingface` | 비공개·gated 자료, 업로드 | `HF_TOKEN` |

### 호출하는 API

| 제공처 | 기능 | 호출 | 근거 |
|---|---|---|---|
| 공공데이터포털 | 검색 | `GET api.odcloud.kr/api/15077093/v1/dataset` (`Authorization: Infuser 키`, `cond[title::LIKE]`) | "목록개방현황 조회서비스"의 [공개 Swagger](https://infuser.odcloud.kr/oas/docs?namespace=15077093/v1). 활용신청 필요 |
| | 상세 | `GET www.data.go.kr/catalog/{id}/fileData.json` (또는 `openapi.json`) | 포털이 공개하는 schema.org JSON |
| | 파일 목록 | `GET infuser.odcloud.kr/oas/docs?namespace={id}/v1` | 파일데이터 자동 변환 API의 Swagger |
| | 내려받기 | `GET api.odcloud.kr/api/{id}/v1/uddi:…?page=&perPage=1000` → CSV로 저장. `max_rows`(기본 10만 행)에서 끊기면 결과와 출처 기록에 표시 | 위 Swagger의 경로. 데이터별 활용신청 필요 |
| AI Hub | 검색·상세(키 있음) | `GET aihub.or.kr/mcp/dataSetList.do`, `dataSetDetail.do` (`X-API-KEY`, `X-MCP-Tool` 헤더) | 공식 MCP 서버가 쓰는 메타데이터 API |
| | 목록(키 없음) | `GET api.aihub.or.kr/info/dataset.do` | 공식 `aihubshell`이 쓰는 API |
| | 파일 구조 | `GET api.aihub.or.kr/info/{datasetkey}.do` | 위와 같음 |
| | 내려받기 | `GET api.aihub.or.kr/down/0.6/{datasetkey}.do?fileSn=…` (`apikey` 헤더) | 위와 같음. tar 응답 |
| KOSIS | 검색 | `GET kosis.kr/openapi/statisticsSearch.do?method=getList` | [통합검색 개발가이드](https://kosis.kr/openapi/devGuide/devGuide_0701List.do) |
| | 상세 | `GET kosis.kr/openapi/statisticsData.do?method=getMeta&type=TBL\|PRD\|ITM` | 통계표설명 개발가이드 |
| | 내려받기 | `GET kosis.kr/openapi/Param/statisticsParameterData.do?method=getList` | [통계자료 개발가이드](https://kosis.kr/openapi/devGuide/devGuide_0201List.do) |
| Hugging Face | 검색·상세·파일 | `GET huggingface.co/api/datasets[/{id}[/tree/{sha}]]` (파일 목록은 `Link: rel="next"`를 따라감) | [Hub API](https://huggingface.co/docs/hub/api) |
| | 내려받기 | `GET huggingface.co/datasets/{id}/resolve/{sha}/{path}` | 위와 같음 |

AI Hub API 형식은 공식 Shell 안내와 커뮤니티 명세
[AIHub4All](https://github.com/acidsound/aihub4all)(aihubshell v0.6 소스, 공식 MCP 서버 소스,
2026-11-08 실측 기록)을 근거로 했습니다.

## 2. 검증 상태 (2026-11-25)

**커넥터 테스트는 합성 응답만 씁니다.** 실제 키를 쓴 호출은 아직 하지 못했습니다. 아래 표는 공개
자료와 키 없는 실제 호출로 형식을 확인한 것과 아직 확인하지 못한 것입니다.

| 제공처 | 공개 자료로 확인한 것 | 실제 호출로 확인이 필요한 것 |
|---|---|---|
| 공공데이터포털 | 검색 API의 인증·필터·행 필드 이름(공개 Swagger), 상세 JSON의 키(실제 문서 1건), 상세 JSON의 `license`가 schema.org `CreativeWork` 객체(`name`·`url`)라는 것(키 없는 호출) | 자동 변환 API Swagger의 경로 형식(`/{id}/v1/uddi:…`)과 자료 응답의 `data`·`totalCount`, 활용신청이 안 된 경우의 응답 상태 |
| AI Hub | 경로, 헤더, 메타데이터 API의 응답 포장, tar 조각 이름(`.part<바이트 위치>`) (AIHub4All 기록). 키 없는 호출로 `/info`가 502와 함께 본문을 주는 동작, 목록 줄 형식, 파일 구조가 `├─`·`└─` 트리이고 폴더만 다르고 이름이 같은 파일이 있다는 것 | 승인이 안 된 내려받기의 응답, 키를 쓴 메타데이터 API 응답 |
| KOSIS | 통합검색·통계자료의 요청 인자와 응답 필드, `getMeta`의 `type` 값(TBL·PRD·ITM 등)과 `TBL_NM`, 수록주기 값(Y·H·Q·M·D·IR) (공식 개발가이드) | `getMeta`의 PRD·ITM 응답 필드, 분류 단계 수 계산, 오류 코드와 오류 응답 모양 |
| Hugging Face | 사용하는 `huggingface_hub` 1.33의 업로드 함수 시그니처, 공개 자료의 검색·상세·파일 목록(키 없는 호출). 없는 저장소는 토큰 없이 401을 주므로 `PROVIDER_ACCESS_NOT_APPROVED`로 나옴 | gated 자료의 응답 상태, CDN 리다이렉트 호스트(`*.hf.co` 밖이면 차단됨), 실제 업로드 |

### 실제 호출 확인 절차

키를 설정한 본인 컴퓨터에서 실행합니다. 출력에 키는 나오지 않습니다.

```bash
kodfc auth status
kodfc-mcp --workspace ~/kodfc-workspace --enable network,download   # 호스트에 연결한 뒤
```

수집 색인도 함께 쓴다면 먼저 `kodfc mcp verify-index --inventory-index DIR`을 한 번 실행합니다.

에이전트에게 제공처별로 "검색 → 상세 → 파일 목록 → 작은 파일 하나 받기 → 프로파일"을 시키고,
`PROVIDER_RESPONSE_INVALID`나 빈 결과가 나오면 다음을 이슈에 적어 주세요.

- 제공처와 호출한 도구, 오류 코드
- 응답의 **필드 이름과 구조**(값은 가려도 됩니다). 인증키, 개인정보, 원문 데이터는 넣지 않습니다.

확인된 내용으로 커넥터와 합성 fixture를 고치고 이 표를 갱신합니다.

## 3. 새 제공처 커넥터 추가

1. `src/kodfc/providers/<이름>.py`에 [`Provider`](../src/kodfc/providers/base.py) 계약을 구현합니다.

   | 메서드 | 돌려주는 것 |
   |---|---|
   | `search(query, limit, offset)` | `SearchResult` (요약용 `ProviderDataset` 목록) |
   | `get(dataset_id)` | `ProviderDataset` (접근 조건·이용조건 표기 포함) |
   | `list_files(dataset_id)` | `ProviderFile` 목록 |
   | `download(dataset_id, file_ids, destination, max_bytes, options)` | `SavedFile` 목록 |

2. 지켜야 할 것
   - HTTP는 [`HttpClient`](../src/kodfc/http.py)만 씁니다. 생성할 때 그 제공처의 호스트만 허용합니다.
   - 키는 `SecretStore.require()`/`get()`으로 받고 헤더로 보냅니다. 쿼리로 보내야 하는 API라면
     오류 문구에 URL을 넣지 않습니다(`raise_for_status`가 쿼리를 지웁니다).
   - 이용조건·상업 이용·재배포를 추정하지 않습니다. 제공처가 밝힌 문구만 `license_text`에 넣습니다.
   - 제공처가 준 파일 이름은 `safe_segment`/`safe_relative_path`를 거쳐 저장합니다.
   - 내려받기는 `max_bytes`를 넘지 않고, 있는 파일을 덮어쓰지 않습니다.
   - 오류는 `KODFCError("CODE: 설명")`로 냅니다. 기존 코드(`PROVIDER_*`, `DOWNLOAD_*`)를 씁니다.
3. `src/kodfc/providers/__init__.py`의 `_FACTORIES`와 `src/kodfc/secrets.py`의
   `SECRET_ENV_NAMES`·`KEY_ISSUE_URLS`에 등록합니다.
4. `tests/test_providers.py`에 합성 응답 테스트를 더합니다. 실제 응답을 녹화한 파일이나 키는
   커밋하지 않습니다. 검색·상세·파일 목록·내려받기·오류(키 없음, 거부, 형식 오류)·경로 탈출을
   다룹니다.
5. 이 문서의 표와 `skills/kodfc/SKILL.md`의 검색 요령을 갱신합니다.

제안하고 싶은 제공처가 있으면 "제공처 커넥터 제안" 이슈 템플릿을 써 주세요.
