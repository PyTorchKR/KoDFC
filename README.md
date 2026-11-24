# KoDFC

**KoDFC(Korean Public AI Dataset Fitness Cards)** 는 AI 에이전트로 한국 공개 데이터셋을 찾고,
풀려는 문제에 맞는지 근거와 함께 검토하고, 본인 인증키로 내려받아 로컬에서 분석하고, 본인 데이터를
Hugging Face에 공개할 수 있게 하는 PyTorchKR 오픈소스 도구입니다. MCP 서버와 에이전트 스킬,
CLI로 구성됩니다.

> **상태: 개발 snapshot (2026-11).** 2026-11-24에 [에이전트 워크벤치 재설계](docs/redesign-2026-11.md)를
> 채택했습니다. 제공처 커넥터는 공개 문서·Swagger로 형식을 확인하고 합성 응답으로 테스트했으며,
> 실제 키를 쓴 호출 검증은 아직 진행 전입니다. PyPI 게시와 공식 원격 저장소도 아직 없습니다.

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
git clone <이 저장소 주소> && cd KoDFC
uv tool install ".[hf]"          # kodfc, kodfc-mcp 설치 (Hub 업로드 포함)

kodfc auth set kosis             # 필요한 제공처만. 입력은 화면에 보이지 않습니다
kodfc auth status
```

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

## 구성

```text
src/kodfc/
  secrets.py  http.py         인증키 보관, 허용 호스트만 호출하는 HTTP
  providers/                  제공처 커넥터(공통 계약 + 4개 구현)
  workspace.py  analysis.py   작업공간 경로 경계, 프로파일·미리보기
  fit.py                      문제 정의와 근거 대조
  publish.py                  공개 전 점검, 카드 초안, 업로드
  workbench.py                위 기능을 묶은 서비스 (CLI·MCP 공용)
  mcp_server.py  mcp_workbench.py   MCP 서버와 도구 등록
  catalog.py  repository.py  inventory_index.py  …   카탈로그·Fitness Card 검증과 조회
  program/                    지원사업 gate의 수락·증거 검증
skills/kodfc/                 에이전트 스킬(SKILL.md)
schemas/  catalog/  cards/    스키마와 검토된 카탈로그·Fitness Card
```

카탈로그·Fitness Card 검증 CLI(`kodfc catalog`, `kodfc card`, `kodfc profile`, `kodfc repository`)와
읽기 전용 카탈로그 MCP 도구 6개는 그대로 있습니다. 사용법은 [MCP 안내](docs/mcp-preview.md)와
[프로파일링 가이드](docs/profiling-guide.md)를 봅니다.

## 알려진 한계

- 제공처 커넥터의 실제 호출은 아직 검증하지 못했습니다. 응답 형식이 다르면
  `PROVIDER_RESPONSE_INVALID`가 납니다. 재현 정보와 함께 이슈로 알려 주세요(키는 빼고).
- AI Hub는 키가 없으면 데이터셋 이름에서만 찾습니다. 내려받기는 누리집에서 승인된 데이터만 됩니다.
- 공공데이터포털은 포털이 자동 변환 API를 만든 파일데이터만 받습니다(데이터별 활용신청 필요).
  그 밖의 파일은 포털에서 직접 받아 데이터 루트에 두고 분석합니다. 기관 오픈API는 대신 호출하지
  않습니다.
- 프로파일 형식은 JSONL·CSV·TSV·TXT입니다.
- 개인정보 점검은 정규식 검사이며 통과가 개인정보 없음을 보증하지 않습니다.
- 라이선스 조건은 널리 알려진 공개 라이선스 표기에서만 읽습니다. 법률 판단이 아닙니다.

## 문서

- [재설계안](docs/redesign-2026-11.md): 구조, 도구, 경계
- [제공처 커넥터 안내](docs/providers.md): 호출하는 API, 실제 호출 확인 절차, 새 커넥터 추가
- [기여 가이드](CONTRIBUTING.md), [행동강령](CODE_OF_CONDUCT.md), [보안 정책](SECURITY.md)
- [로드맵](docs/roadmap.md)과 [구현 상태](docs/roadmap-status.md): 지원사업 gate 기준과 현황
- [2026-10 수집 PoC 기록](docs/history/readme-2026-10.md), [최종 분석 보고서](docs/final-analysis-report.md)

## 라이선스

코드는 [Apache License 2.0](LICENSE)입니다. 각 데이터셋의 이용조건은 제공처를 따릅니다.
