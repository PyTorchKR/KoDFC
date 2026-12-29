# KoDFC

**KoDFC(Korean Public AI Dataset Fitness Cards)** 는 AI 에이전트로 한국 공개 데이터셋을 찾고,
풀려는 문제에 맞는지 근거와 함께 검토하고, 본인 인증키로 내려받아 로컬에서 분석하고, 본인 데이터를
Hugging Face에 공개할 수 있게 하는 PyTorchKR 커뮤니티 오픈소스 도구입니다. MCP 서버와 에이전트
스킬, CLI로 구성됩니다.

> **상태: 개발 snapshot (2026-11).** 2026-11-24에 [에이전트 워크벤치 재설계](docs/redesign-2026-11.md)를
> 채택했습니다. 제공처 커넥터는 공개 문서·Swagger와 키 없는 실제 호출(2026-11-25)로 응답 형식을
> 확인했고, 테스트는 합성 응답으로 합니다. 인증키를 쓴 호출과 Hugging Face 실제 업로드는 아직
> 확인하지 못했습니다. PyPI에는 아직 게시하지 않았고, 소스는 공개 저장소
> [PyTorchKR/KoDFC](https://github.com/PyTorchKR/KoDFC)에 있습니다.

## 왜 만들었나

한국에는 공개 데이터가 많지만, 실제 프로젝트에 쓰려면 매번 같은 질문에서 시간을 씁니다.

- 신청·승인이 필요한지, 인증키만 있으면 되는지가 제공처와 데이터셋마다 다릅니다.
- "공개"와 "재배포·상업 이용 가능"은 다릅니다. 목록은 공공누리 표시인데 원본은 제3자 제공이
  제한되는 식으로, 대상마다 조건이 따로 있습니다.
- 설명에 적힌 건수·형식과 실제 파일이 같은지는 받아 보기 전에는 모릅니다.
- 누군가 "쓸 만하다"고 했을 때 문서만 봤는지, 실제 데이터를 분석했는지가 드러나지 않습니다.

KoDFC는 이 질문에 **점수 대신 근거와 미확인 항목**으로 답합니다. 제공처가 밝힌 이용조건 원문을
그대로 가져오고, 확인하지 못한 조건은 `unknown`으로 남기며, 내 컴퓨터에서 실제 파일을 분석한
통계로 요구조건을 대조합니다. 배경은 [프로젝트 소개](docs/project-overview.md)에 있습니다.

## 무엇을 할 수 있나

| 단계 | 에이전트에게 하는 말(예) | 쓰이는 도구 |
|---|---|---|
| 찾기 | "한국어 고객 상담 대화 데이터 찾아줘" | `search_live`, `get_live_dataset` |
| 맞는지 검토 | "상업적으로 써도 되고 질문·답변 필드가 있어야 해" | `assess_fit` |
| 받기 | "이 통계표 최근 24개월치 받아줘" | `list_dataset_files`, `download_dataset`, `get_job` |
| 분석 | "받은 파일이랑 내 데이터 구조 좀 봐줘" | `profile_data`, `preview_data` |
| 공개 | "내 데이터를 비공개로 Hub에 올려줘" | `prepare_publication`, `publish_dataset` |

지원 제공처: **공공데이터포털(data.go.kr), AI Hub, KOSIS, Hugging Face Hub**.
새 제공처를 더하는 방법은 [제공처 커넥터 안내](docs/providers.md)에 있습니다.

### 검토 결과는 이렇게 나옵니다

에이전트는 사용자가 말한 조건을 [`problem_spec`](skills/kodfc/references/problem-spec.md)으로 옮겨
`assess_fit`을 부릅니다. 요구조건마다 충족(`met`)·미충족(`not_met`)·미확인(`unknown`)과 근거,
다음에 할 일이 돌아옵니다(일부 필드 생략).

```json
{
  "conclusion": "needs_verification",
  "summary": {"must": {"met": 2, "not_met": 0, "unknown": 1}, "unverified_must": ["biz"]},
  "results": [
    {"requirement_id": "lang", "kind": "language", "status": "met", "observed": ["ko"]},
    {"requirement_id": "cols", "kind": "required_fields", "status": "met",
     "observed": {"missing": []}},
    {"requirement_id": "biz", "kind": "commercial_use", "status": "unknown",
     "next_action": "제공처 상세 페이지의 이용조건 원문을 확인하거나 제공처에 문의하세요."}
  ],
  "limits": "명시한 요구조건과 기록된 근거만 대조했습니다. 종합 점수가 아니며, …"
}
```

`conclusion`은 필수 조건 중 미충족이 있으면 `excluded`, 미확인이 남으면 `needs_verification`,
그 밖에는 `candidate`입니다. 점수나 순위가 아니며, 도메인 대표성·정답 정확성·모델 성능은
판단하지 않습니다.

## 지키는 원칙

- **키는 본인 것, 대화에 넣지 않음.** `kodfc auth set`이 터미널에서 직접 입력받아 본인 컴퓨터에만
  저장합니다. 응답·오류·기록 어디에도 키를 쓰지 않습니다.
- **추정하지 않음.** 이용조건·상업 이용·재배포·승인 여부는 근거가 없으면 `unknown`입니다.
- **점수·순위 없음.** 적합성은 요구조건별 충족·미충족·미확인과 근거로 답합니다.
- **경로를 가둠.** 도구는 작업공간과 사용자가 등록한 데이터 폴더 안의 위치만 받습니다.
- **원문은 사용자가 정한 만큼만.** 본인 데이터는 기본으로 통계만 에이전트에 전달하고, 열 이름과
  행은 `:preview`로 등록한 폴더에서만 보여 줍니다.
- **공개는 두 단계.** 점검과 계획을 사용자가 본 뒤 동의해야 올라가며, 기본은 비공개 저장소입니다.

## 빠른 시작

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
git clone https://github.com/PyTorchKR/KoDFC.git && cd KoDFC
uv tool install ".[hf]"          # kodfc, kodfc-mcp 설치 (Hub 업로드 포함)

kodfc auth set kosis             # 필요한 제공처만. 입력은 화면에 보이지 않습니다
kodfc auth status
```

Hugging Face 공개 자료와 AI Hub 이름 검색은 키 없이도 됩니다. `kodfc auth status`는 제공처별
설정 여부와 키 발급 안내 주소를 보여 줍니다. 키가 필요한 일은
[제공처 커넥터 안내](docs/providers.md#1-지원-제공처)에 정리했습니다.

Claude Code에 연결:

```bash
claude mcp add kodfc -- kodfc-mcp \
  --workspace ~/kodfc-workspace \
  --data-root mydata=/path/to/my/data \
  --enable network,download
```

Codex 등 다른 호스트 설정, 시작 인자, 스킬 설치는
[설치와 연결](skills/kodfc/references/setup.md)을 봅니다. 연결한 뒤 에이전트에게 이렇게 말해 보세요.

> KOSIS에서 시도별 인구 통계표를 찾아서, 월별 자료이고 2024년 이후까지 있는지 검토해 줘.

### 권한

| `--enable` | 켜지는 일 | 기본 |
|---|---|---|
| `network` | 제공처 실시간 검색·상세 조회 | 켜짐 |
| `download` | 작업공간으로 내려받기 | 꺼짐 |
| `publish` | Hugging Face 업로드 | 꺼짐 |

권한은 서버를 시작할 때만 정합니다. 에이전트가 대화 중에 켤 수 없습니다. 내려받기·프로파일·공개는
작업으로 실행되어, 오래 걸려도 호스트의 도구 시간 제한에 걸리지 않고 `get_job`으로 진행을 확인합니다.
워크벤치는 MCP로만 제공하며 CLI는 키 설정(`kodfc auth`)만 합니다.

## MCP 도구

`kodfc-mcp`는 두 묶음의 도구를 제공합니다. `--workspace`를 주면 워크벤치 도구가,
`--repository-root`나 `--inventory-index`를 주면 카탈로그 조회 도구가 켜지고, 둘 다 줄 수도 있습니다.

<details>
<summary>워크벤치 도구 13개</summary>

| 도구 | 하는 일 | 필요한 권한 |
|---|---|---|
| `get_setup_status` | 제공처별 키 설정 여부(값은 주지 않음), 작업공간, 켜진 권한 | 없음 |
| `search_live` | 제공처 실시간 검색 | `network` |
| `get_live_dataset` | 상세, 접근 조건, 이용조건 원문 | `network` |
| `list_dataset_files` | 받을 수 있는 파일과 크기 | `network` |
| `download_dataset` | 작업공간 `downloads/`로 받기(작업) | `download` |
| `list_workspace` | 작업공간과 데이터 루트의 파일 목록 | 없음 |
| `profile_data` | 구조·결측·중복·라벨 분포 프로파일(작업) | 없음 |
| `preview_data` | 열 이름과 앞부분 행(허용된 위치만) | 없음 |
| `assess_fit` | 문제 정의와 데이터 근거 대조 | `제공처:ID` 참조는 `network` |
| `prepare_publication` | 공개 전 점검, 카드 초안, 계획 저장(작업) | 없음 |
| `publish_dataset` | 저장된 계획을 Hugging Face에 올림(작업) | `publish` |
| `get_job` | 작업 상태 확인 | 없음 |
| `cancel_job` | 실행 중인 작업 취소 요청 | 없음 |

</details>

<details>
<summary>카탈로그 조회 도구 6개 (읽기 전용)</summary>

| 도구 | 하는 일 |
|---|---|
| `search_datasets` | 카탈로그·수집 색인 검색 |
| `get_dataset` | 출처, 접근 조건, 라이선스 원문 |
| `get_fitness_card` | Fitness Card의 검토 수준·근거·한계 |
| `get_catalog_status` | 카탈로그 상태 요약 |
| `get_schema` | 문서 형식의 JSON Schema |
| `get_taxonomy` | 분류 체계 |

계약과 실행 방법은 [카탈로그 MCP 안내](docs/mcp-preview.md)를 봅니다.

</details>

## 저장소 구성

```text
src/kodfc/
  secrets.py  http.py         인증키 보관, 허용 호스트만 호출하는 HTTP
  providers/                  제공처 커넥터(공통 계약 + 4개 구현)
  workspace.py  analysis.py   작업공간 경로 경계, 프로파일·미리보기
  fit.py                      문제 정의와 근거 대조
  publish.py                  공개 전 점검, 카드 초안, 업로드
  jobs.py                     오래 걸리는 일을 작업으로 실행
  workbench.py                위 기능을 묶은 서비스
  mcp_server.py  mcp_workbench.py   MCP 서버와 도구 등록
  catalog.py  repository.py  inventory_index.py  …   카탈로그·Fitness Card 검증과 조회
  program/                    지원사업 gate의 수락·증거 검증
skills/kodfc/                 에이전트 스킬(SKILL.md와 참고 문서)
schemas/                      모든 문서 형식의 JSON Schema
catalog/  cards/              카탈로그와 Fitness Card(현재 모두 draft)
acceptance/  evidence/        사람 승인 기록과 지원사업 증거 ledger
tests/                        테스트(실제 네트워크 호출 없음)
docs/                         문서. 목차는 docs/README.md
```

카탈로그·Fitness Card 검증 CLI(`kodfc catalog`, `kodfc card`, `kodfc profile`, `kodfc repository`)도
그대로 있습니다. 사용법은 [프로파일링 가이드](docs/profiling-guide.md)와
[클린룸 튜토리얼](docs/end-to-end-tutorial.md)을 봅니다.

## 알려진 한계

- 인증키를 쓴 제공처 호출은 아직 확인하지 못했습니다. 응답 형식이 다르면
  `PROVIDER_RESPONSE_INVALID`가 납니다. 재현 정보와 함께 이슈로 알려 주세요(키는 빼고).
- AI Hub는 키가 없으면 데이터셋 이름에서만 찾습니다. 내려받기는 누리집에서 승인된 데이터만 됩니다.
- 공공데이터포털은 포털이 자동 변환 API를 만든 파일데이터만 받습니다(데이터별 활용신청 필요).
  그 밖의 파일은 포털에서 직접 받아 데이터 루트에 두고 분석합니다. 기관 오픈API는 대신 호출하지
  않습니다.
- 프로파일 형식은 JSONL·CSV·TSV·TXT이고, 인코딩은 UTF-8·CP949(EUC-KR)·UTF-16(BOM 포함)입니다.
- 개인정보 점검은 주민·외국인등록번호, 휴대전화번호, 이메일 모양을 찾는 정규식 검사이며 통과가
  개인정보 없음을 보증하지 않습니다.
- 라이선스 조건은 널리 알려진 공개 라이선스 표기에서만 읽습니다. 법률 판단이 아닙니다.

더 자세한 경계는 [알려진 제한](docs/known-limitations.md)과
[재설계안 7절](docs/redesign-2026-11.md#7-검증-범위와-알려진-한계)에 있습니다.

## 자주 묻는 질문

**인증키가 에이전트나 LLM으로 넘어가나요?**
아니요. 키는 `kodfc auth set`이 터미널에서 받아 본인 컴퓨터의 설정 파일(소유자만 읽기)이나
환경변수에만 둡니다. MCP 도구는 키를 인자로 받지 않고, 응답·오류·기록에도 쓰지 않습니다.

**내 데이터가 클라우드로 가나요?**
파일은 본인 컴퓨터에서만 읽습니다. 다만 도구의 응답은 에이전트를 거쳐 그 에이전트가 쓰는 LLM에
전달됩니다. 그래서 기본으로는 건수·결측률 같은 통계만 돌려주고 열 이름과 라벨 값은 해시로
가립니다. 원문 일부는 `:preview`로 등록한 폴더와, 승인 절차 없이 받을 수 있는 자료(접근 조건이
공개 또는 인증키 방식)에서만 보여 줍니다. 민감한 데이터는 `:preview` 없이 등록하세요.

**라이선스를 판단해 주나요?**
아니요. 제공처가 밝힌 문구를 그대로 옮기고, 널리 알려진 라이선스 식별자와 정확히 같을 때만 상업
이용·재배포를 판정합니다. 그 밖은 `unknown`입니다. 법률 자문이 아닙니다.

**AI Hub 공식 MCP와 무엇이 다른가요?**
AI Hub 공식 MCP는 AI Hub의 메타데이터를 조회합니다. KoDFC는 여러 제공처를 한 흐름으로 묶고,
사용자의 요구조건을 제공처 표기와 실제 파일 통계에 대조하고, 받은 자료와 본인 데이터의 분석·공개까지
이어집니다. 이 차이가 실제 결정에 도움이 되는지는 아직 사용자 검증 전입니다.

**카탈로그와 Fitness Card는 무엇인가요?**
워크벤치보다 먼저 만든 층으로, 데이터셋별 공식 출처·접근 조건과 사람이 검토한 범위·근거·한계를
저장소 파일로 기록합니다. 지금 들어 있는 항목은 모두 자동화 보조 초안(`draft`)이며, 사람 검토를
거친 카드는 아직 없습니다.

## 참여하기

KoDFC는 기여를 환영합니다. 코드를 쓰지 않아도 할 수 있는 일이 많습니다.

| 지금 도움이 되는 일 | 필요한 것 |
|---|---|
| 본인 키로 제공처 커넥터를 써 보고 결과 알려 주기([확인 절차](docs/providers.md#실제-호출-확인-절차)) | 제공처 인증키 |
| 에이전트 호스트(Claude Code, Codex 등)에 연결해 본 경험과 막힌 곳 | 에이전트 호스트 |
| 문서 오류·불일치 수정 | 없음 |
| 새 제공처 커넥터 | 공식 API 문서 |
| 프로파일 형식 확대(Parquet·Excel·JSON) | Python |
| 카탈로그 `draft` 항목 추가, Fitness Card 근거 보강 | 공식 출처 |

개발 환경은 한 줄로 준비하고, PR 전에 네 가지 검사를 통과시킵니다.

```bash
uv sync --all-groups
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

시작 순서, 코드·데이터 규칙, PR 절차는 [기여 가이드](CONTRIBUTING.md)에 있습니다. 모든 참여자는
[행동강령](CODE_OF_CONDUCT.md)을 따릅니다. 보안 문제는 공개 이슈에 올리지 말고
[보안 정책](SECURITY.md)을 먼저 봐 주세요.

## 문서

- [문서 안내](docs/README.md): `docs/` 전체를 목적별로 묶은 목차
- [프로젝트 소개](docs/project-overview.md): 배경, 핵심 개념, 구조, 하지 않는 것
- [재설계안](docs/redesign-2026-11.md): 워크벤치 구조, 도구, 경계
- [제공처 커넥터 안내](docs/providers.md): 호출하는 API, 검증 상태, 새 커넥터 추가
- [현재 작업](docs/current-work.md): 남은 일과 기여 환영 항목
- [변경 기록](CHANGELOG.md)

## 라이선스

코드는 [Apache License 2.0](LICENSE)입니다. 각 데이터셋의 이용조건은 제공처를 따르며, KoDFC는
데이터 이용 권한을 주지 않습니다([데이터 이용 정책](docs/data-usage-policy.md)).
