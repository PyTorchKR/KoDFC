# 제공처 커넥터 안내

워크벤치는 제공처마다 커넥터 하나를 둡니다. 커넥터는 사용자의 인증키로 제공처의 공개 API를
호출하고 결과를 공통 형식으로 옮깁니다. 이용조건과 접근 조건은 제공처가 밝힌 대로만 옮기고,
밝히지 않은 것은 `unknown`으로 둡니다.

## 1. 지원 제공처

| 제공처 | ID | 키가 필요한 일 | 키 환경변수 |
|---|---|---|---|
| 공공데이터포털 | `data-go-kr` | 검색 | `DATA_GO_KR_KEY` |
| AI Hub | `aihub` | 내려받기 | `AIHUB_APIKEY` |
| KOSIS | `kosis` | 전부 | `KOSIS_API_KEY` |
| Hugging Face Hub | `huggingface` | 비공개·gated 자료, 업로드 | `HF_TOKEN` |

### 호출하는 API

| 제공처 | 기능 | 호출 | 근거 |
|---|---|---|---|
| 공공데이터포털 | 검색 | `GET api.odcloud.kr/api/15077093/v1/dataset` (`Authorization: Infuser 키`, `cond[title::LIKE]`) | 포털의 "목록개방현황 조회서비스" Swagger. 활용신청 필요 |
| | 상세·파일 | `GET www.data.go.kr/catalog/{id}/fileData.json` (또는 `openapi.json`) | 포털이 공개하는 schema.org JSON |
| AI Hub | 목록 | `GET api.aihub.or.kr/info/dataset.do` | 공식 `aihubshell`이 쓰는 API |
| | 파일 구조 | `GET api.aihub.or.kr/info/{datasetkey}.do` | 위와 같음 |
| | 내려받기 | `GET api.aihub.or.kr/down/0.6/{datasetkey}.do?fileSn=…` (`apikey` 헤더) | 위와 같음. tar 응답 |
| KOSIS | 검색 | `GET kosis.kr/openapi/statisticsSearch.do?method=getList` | [통합검색 개발가이드](https://kosis.kr/openapi/devGuide/devGuide_0701List.do) |
| | 상세 | `GET kosis.kr/openapi/statisticsData.do?method=getMeta&type=TBL\|PRD\|ITM` | 통계표설명 개발가이드 |
| | 내려받기 | `GET kosis.kr/openapi/Param/statisticsParameterData.do?method=getList` | [통계자료 개발가이드](https://kosis.kr/openapi/devGuide/devGuide_0201List.do) |
| Hugging Face | 검색·상세·파일 | `GET huggingface.co/api/datasets[/{id}[/tree/{sha}]]` | [Hub API](https://huggingface.co/docs/hub/api) |
| | 내려받기 | `GET huggingface.co/datasets/{id}/resolve/{sha}/{path}` | 위와 같음 |

## 2. 검증 상태 (2026-11-24)

**모든 커넥터는 합성 응답으로만 테스트했습니다.** 개발 환경이 제공처에 연결할 수 없어 실제 키를
쓴 호출은 하지 못했습니다. 특히 아래는 실제 응답으로 확인이 필요합니다.

| 제공처 | 확인이 필요한 것 |
|---|---|
| 공공데이터포털 | `/v1/dataset` 응답 행의 필드 이름(ID·제목·기관·확장자). 후보 이름을 순서대로 찾도록 해 두었고 원래 행은 `provider_metadata.row`에 남깁니다. `fileData.json`의 `distribution.contentUrl` 유무 |
| AI Hub | 목록·파일 구조 텍스트의 줄 형식, 내려받기 API 버전(`0.6`), tar 안 조각 이름 규칙(`.part숫자`) |
| KOSIS | `getMeta`의 `type` 값과 필드, 분류 단계 수 계산, 오류 코드 |
| Hugging Face | gated 자료의 응답 상태, CDN 리다이렉트 호스트(`*.hf.co` 밖이면 차단됨) |

### 실제 호출 확인 절차

키를 설정한 본인 컴퓨터에서 실행합니다. 출력에 키는 나오지 않습니다.

```bash
kodfc auth status
kodfc-mcp --workspace ~/kodfc-workspace --enable network,download   # 호스트에 연결한 뒤
```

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
