# KODFC 프로젝트 소개

작성 기준일: **2026-09-26** · 기준 commit: `931c082` (branch `audit-fixes-2026-09`)

이 문서는 KODFC가 왜 시작되었고, 무엇을 해결하려 하며, 지금 어떤 구조로 만들어져 있는지를
처음 보는 사람에게 설명합니다. 일정과 수락 기준은 [로드맵](roadmap.md), 현재 수치는
[로드맵 구현 상태](roadmap-status.md), 진행 중인 일은 [현재 작업](current-work.md)을 봅니다.

## 1. 한 문장 요약

**KODFC(Korean Public AI Dataset Fitness Cards)는 한국의 공개·공공 AI 데이터셋을 실제
프로젝트에 쓰기 전에 "이 데이터를 써도 되는가, 무엇을 근거로 그렇게 말할 수 있는가, 아직
무엇을 모르는가"를 기록하고 검증하는 오픈소스 도구와 문서 체계입니다.** PyTorchKR 커뮤니티
프로젝트이며, 2026년 7월 1일부터 11월 30일까지의 지원기간 동안 `v0.1.0` 공개를 목표로
개발하고 있습니다.

## 2. 배경: 어떤 문제가 있었나

AIHub, 공공데이터포털, 지자체 열린데이터광장 등에는 수많은 한국어·한국 도메인 데이터가
공개되어 있습니다. 그러나 개발자나 연구자가 실제로 데이터를 도입하려고 하면 다음 질문에서
시간을 많이 씁니다.

| 실무에서 막히는 지점 | 구체적인 예 |
|---|---|
| 접근 조건이 흩어져 있음 | 신청·승인이 필요한지, 내국인만 가능한지, API Key가 필요한지가 제공처·데이터셋마다 다름 |
| "공개"와 "재배포 가능"이 다름 | 목록 CSV는 공공누리 제2유형이지만 연결된 원본은 제3자 제공이 제한되는 식으로 대상마다 권리가 다름 |
| 설명과 실제 파일이 다를 수 있음 | 제공처가 밝힌 건수·형식과 내려받은 파일의 구조·결측·중복이 일치하는지 확인해야 함 |
| 검토 범위가 드러나지 않음 | 누군가 "좋은 데이터"라고 했을 때 문서만 봤는지, 샘플을 봤는지, 전체를 분석했는지 알 수 없음 |
| 재현이 어려움 | 품질 분석이나 로딩 확인을 해도 입력 지문·설정·환경이 남지 않아 다른 사람이 다시 확인할 수 없음 |

권리 조건 조사 결과는 [국내 공개데이터의 이용·공개 조건 검토](dataset-rights-review.md)에
자세히 정리되어 있습니다. 요약하면, 국내 공개데이터나 그 메타데이터를 자유롭게 복제·
재배포할 수 있다는 전제는 성립하지 않으며, 대상마다 허락 범위를 따로 기록해야 합니다.
AI Hub 외에 서울시·기상청·국립국어원·KOSIS 등의 접근 방식과 PyTorch 연결 후보는
[여러 제공처 통합 가능성 조사](multi-source-feasibility.md)에 정리했습니다.
공통 카탈로그·검토 근거를 바탕으로 여러 취득 경로를 연결하는 방향이며,
새 제공처의 자동 다운로드나 실제 학습 검증이 이미 구현됐다는 뜻은 아닙니다.

## 3. 목적: 무엇을 제공하려 하나

KODFC가 사용자에게 주려는 것은 **근거와 한계가 붙은 활용 판단 자료**입니다. 순위나 점수가
아닙니다.

- **카탈로그:** 여러 제공처의 데이터셋을 같은 형식으로 정리하고, 공식 출처 URL과 확인일을
  붙입니다.
- **Fitness Card:** 데이터셋마다 접근·이용 조건, 문서화 수준, 구조, 확인된 품질 신호,
  PyTorch 활용 가능성, 권장·비권장 활용처와 한계를 **근거와 함께** 기록합니다.
- **로컬 프로파일러:** 사용자가 권한을 가진 데이터를 자기 컴퓨터에서 읽기 전용으로 분석해,
  원문 없이 집계만 담긴 재현 가능한 보고서를 만듭니다.
- **CPU PyTorch 예제:** 데이터가 실제로 `Dataset`·`DataLoader`로 읽히는지 확인하는 최소 예제를
  제공합니다.
- **검증 도구와 조회 인터페이스:** 위 문서들의 형식·연결·증거를 검사하는 CLI와, AI 개발
  도구에서 카탈로그·카드를 조회하는 로컬 읽기 전용 MCP 서버를 제공합니다.

카드가 답하려는 질문은 다음과 같습니다.

1. 어떤 데이터가 있으며 어느 공식 출처에서 찾을 수 있는가?
2. 신청·승인·이용 조건은 무엇이고, 확인하지 못한 조건은 무엇인가?
3. 공식 설명, 공개 샘플, 실제 데이터 중 어디까지 검토했는가?
4. 누락·형식 오류·정확 중복·분포 같은 신호 중 무엇을 확인했는가?
5. PyTorch에서 실제로 읽어 보았는가? 실행 환경과 재현 근거가 있는가?
6. 어떤 용도에는 적합하고 어떤 용도에는 주의가 필요한가?

## 4. 누구를 위한 도구인가

아래 구분은 설계 문서에서 도출한 가정이며, 별도 사용자 조사로 검증된 우선순위는 아닙니다.
어느 사용자를 첫 번째로 둘지는 [로드맵의 결정 대기 항목](roadmap.md#6-결정-대기-항목)에
남아 있습니다.

| 사용자 | 하려는 일 | KODFC와의 접점 |
|---|---|---|
| AI/ML 개발자·연구자 | 후보 탐색, 조건 확인, 직접 분석, 로딩 확인 | `catalog search`, 카드, `profile`, PyTorch 예제 |
| 데이터셋·카드 기여자 | 여러 출처를 공통 형식으로 정리 | 오프라인 수집기, `card init`, 이슈·PR |
| reviewer·maintainer | 근거와 표현을 검토하고 공개 상태를 승인 | 스키마, `repository audit`, acceptance record |
| AI 개발 도구 사용자 | 에이전트에서 카탈로그·카드를 조회 | 로컬 stdio MCP 6개 도구 |

## 5. 핵심 개념

### 5.1 정보 모델: 사실, 검토, 실행 증거를 분리한다

| 산출물 | 담는 것 | 위치 |
|---|---|---|
| Catalog entry | 검색용 공통 사실: 안정 ID, 출처, 태그, 언어, 접근·라이선스, 확인일 | `catalog/datasets.jsonl` |
| Fitness Card | 활용 조건과 실제로 수행한 검토, 근거, 한계 | `cards/<source>/<dataset-id>.yaml` |
| Profile report | 로컬 분석의 집계 결과, 입력 지문, 샘플링, 한도, 실행 환경, 재현 명령 | `reports/profiles/<dataset-id>/` |
| PyTorch run report | CPU 로더 실행 결과, batch·tensor·label mapping, source commit | 실행 증거로 연결 |
| Acceptance record | 사람이 검토·승인했다는 선언 | `acceptance/records.jsonl` |
| Program evidence | adapter 승인, 외부 사용자 세션, 월별 gate, 원격 CI, 게시 릴리스 | `evidence/program/` |

모든 문서 형식은 `schemas/`의 JSON Schema 11종으로 정의됩니다(`uv run kodfc schema list`).

### 5.2 카드의 세 가지 축

Fitness Card는 한 줄 평가 대신 서로 독립적인 세 축을 기록합니다.

- **검토 상태** (`review.status`): `draft` → `in_review` → `published`, 원본이 바뀌면 `needs_update`
- **검토 범위** (`review.level`): `metadata` → `documentation` → `public_sample` →
  `local_profile` → `baseline`
- **항목별 확인 상태**: `verified`, `partially_verified`, `not_verified`, `not_assessed`,
  `not_applicable`

검토 범위가 높다고 좋은 데이터라는 뜻이 아닙니다. `verified`도 "그 항목의 근거를 확인했다"는
뜻이지 "내 문제에 적합하다"는 뜻이 아닙니다.

### 5.3 신뢰 모델: 세 단계의 "통과"는 서로 다르다

KODFC에서 가장 자주 오해되는 부분이라 따로 적습니다.

| 단계 | 검사하는 것 | 명령 | 이 단계가 **보장하지 않는** 것 |
|---|---|---|---|
| 구조 검증 | 스키마, 중복 ID, 참조, 안전한 경로 | `catalog validate`, `card validate`, `repository status` | 내용이 사실인지, 사람이 검토했는지 |
| acceptance audit | 사람 reviewer, 승인 record, artifact 연결, 실행 증거 교집합 | `repository audit` | 외부 PR·CI의 실재, 사람의 실제 신원 |
| readiness | 월별 누적 목표, 원격 CI matrix, 릴리스 게시 | `evidence readiness` | 데이터의 품질이나 특정 문제에 대한 적합성 |

그래서 MCP나 CLI로 조회되는 카드도 "구조 검사를 통과한 문서"일 뿐 출판 완료를 뜻하지
않습니다. 이용자는 `status`, `review.status`, `review.level`을 함께 확인해야 합니다.
증거와 승인 record는 사람이 PR에서 검토하는 선언이며, 목표를 통과시키려고 생성해서는
안 됩니다.

## 6. 시스템 구조

KODFC는 파일 기반 Python 패키지입니다. 별도 서버나 데이터베이스 없이 저장소 안의
JSONL·YAML·JSON 문서를 읽고 검증합니다. 검증기와 카탈로그 서비스는 네트워크에 접속하지 않고,
검증하는 저장소 트리에 쓰지 않습니다. 2026-11-24에 채택한 워크벤치만 사용자가 켠 권한 안에서
제공처를 호출하고 작업공간에 씁니다([재설계안](redesign-2026-11.md)).

```mermaid
flowchart TD
    A[사용자가 확보한 공식 메타데이터 파일] --> B[오프라인 수집기·정규화]
    B --> C[카탈로그 초안 draft]
    C --> D[Fitness Card 초안]
    E[권한을 확보한 로컬 데이터] --> F[allowed_root 안에서 프로파일링]
    F --> G[원문 없는 집계 보고서]
    G --> D
    H[CPU PyTorch 예제·실행 기록] --> D
    D --> I[사람의 출처·권리·범위 검토]
    I --> J[acceptance record와 상태 승격]
    C --> K[DatasetCatalogService]
    J --> K
    K --> L[CLI · 로컬 읽기 전용 MCP]
    J --> M[acceptance audit]
    M --> N[월별 gate · 릴리스 readiness]
```

| 영역 | 주요 모듈 | 요점 |
|---|---|---|
| 스키마 | `schemas/*.schema.json`, `schema_store.py` | 모든 문서 형식의 기준. wheel에 `kodfc/schemas`로 포함 |
| 검증 | `validation.py`, `json_safety.py`, `urls.py`, `artifact_paths.py` | JSON Schema 뒤에 중복 키·깊이·비유한 수·URL·경로 같은 의미 검사 |
| 저장소 서비스 | `repository.py` | no-follow 디렉터리 descriptor, 크기·개수 제한, 읽은 뒤 identity 재확인 |
| 수집기 | `collectors/` | 범용 JSON·CSV mapping, AIHub snapshot, NIA AIHub 공식 6열 CSV. 출력은 항상 `draft` |
| 프로파일러 | `profilers/local.py`, `profile_output.py` | JSONL·CSV·TSV·TXT, 결정적 샘플링, 라벨·열 이름 해시, no-clobber |
| 증거 스택 | `acceptance*.py`, `artifact_audit.py`, `execution_evidence.py`, `program_evidence.py`, `roadmap_readiness.py` | 승인·실행·월별 gate·원격 CI·릴리스를 교차 검증 |
| 인터페이스 | `cli.py`, `cli_parser.py`, `mcp_server.py` | 한국어 CLI 메시지, 6개 읽기 전용 MCP 도구 |

더 자세한 코드 구조는 [CLAUDE.md](../CLAUDE.md)의 Architecture 절과
[기여 가이드](../CONTRIBUTING.md#4-코드-기여)를 봅니다.

## 7. 설계 원칙

1. **근거 우선.** 판단에는 공식 문서, 공개 샘플, 로컬 분석 결과 등 확인 가능한 근거를 연결합니다.
2. **검토 범위 명시.** 문서만 봤는지, 샘플이나 전체 데이터를 분석했는지 구분합니다.
3. **단일 점수·순위 금지.** 항목별 상태와 주의사항만 기록합니다.
4. **모르는 것은 모른다고 기록.** 확인하지 못한 권리는 `unknown`·`null`, 확인하지 않은 품질은
   `not_assessed`로 남깁니다.
5. **원본 비포함.** 원본 데이터, 승인 샘플, 개인정보, 제한 파생물은 저장소에 넣지 않습니다.
6. **자동화는 초안까지.** 수집기와 초안 생성기의 출력은 `draft`이며, 사람의 검토와 승인
   record 없이 공개 상태로 승격하지 않습니다.
7. **로컬·읽기 전용 기본값.** 프로파일링은 명시적 `allowed_root` 안에서만, MCP는 조회만 합니다.
8. **사용자 대면 문서와 메시지는 한국어, 식별자는 영어.**

## 8. 하지 않는 것과 그 이유

| 하지 않는 것 | 이유 |
|---|---|
| 데이터셋 순위·종합 품질 점수 | 목적마다 적합성이 다르고, 점수는 검토 범위의 차이를 가림 |
| 원본 재배포·미러링 | 제공처·자료별 권리가 다르며, KODFC는 현재 원본 대신 검토 근거와 로컬 활용을 연결함 |
| 불명확한 라이선스의 추정 | 잘못된 "사용 가능" 표시는 이용자에게 법적 위험을 넘김 |
| 라이브 스크래핑·자동 다운로드 (v0.1) | 제공처 약관·호출 제한·승인 절차를 우회할 위험. 오프라인 고정 파일만 처리 |
| 이미지·오디오·비디오 분석, GPU 작업 (v0.1) | 지원기간 역량을 텍스트·표와 근거 체계에 집중 |
| 원격 MCP, 비교·추천, LLM 호출 (v0.1) | 별도 threat model과 데이터 전송 정책이 먼저 필요 |
| 제한 데이터를 외부 LLM API로 전송 | 로컬 분석이라도 도구 응답이 클라우드 모델로 전달될 수 있음 |

## 9. 지금 어디까지 왔나

2026-09-26 기준 요약입니다. 자세한 수치는 [로드맵 구현 상태](roadmap-status.md)를 봅니다.

- **도구는 대부분 준비됨.** 스키마 11종, 검증·검색·audit·evidence CLI, 오프라인 수집기 3종,
  텍스트·표 프로파일러, 합성 fixture 기반 CPU PyTorch 예제 2종, 6개 도구의 MCP 서버,
  릴리스 아티팩트 검사가 로컬에서 동작합니다. 테스트 763개 통과, branch coverage 86.27%.
- **콘텐츠와 사람 검토는 아직 없음.** 카탈로그 3건과 카드 2건이 모두 자동화 보조 `draft`이고,
  로드맵 목표로 인정된 수량은 모든 항목에서 0입니다.
- **운영 기반이 비어 있음.** Git remote, 원격 CI 실행 기록, tag, 담당 owner, 보안 연락 채널이
  지정되지 않았습니다.
- **일정이 밀려 있음.** 8월 gate 기한이 지났고 9월 gate 기한(2026-09-30)도 곧 지납니다.

즉 KODFC는 **검증·조회 도구를 갖춘 개발 snapshot**이며, 사람 검토 콘텐츠와 실제 데이터
활용 효과는 아직 증명되지 않았습니다.

## 10. 아직 열려 있는 질문

2026-09-16 재설계 검토에서 다음 질문이 제기되었고, 아직 결정되지 않았습니다.

- **차별성.** AIHub는 이미 API Key 기반의 공식 메타데이터 조회 MCP를 제공합니다
  ([공식 저장소](https://github.com/aihub-git/AIHub-MCP)). "메타데이터를 MCP로 조회한다"만으로는
  KODFC의 가치를 설명하기 어렵습니다. 제공처를 넘나드는 권리·접근 기록, 사람의 검토 범위,
  재현 가능한 로컬 분석 근거가 실제로 사용자의 결정을 돕는지 검증해야 합니다.
- **문제별 적합성.** 현재 카드는 데이터셋 일반의 활용 조건을 기록합니다. 사용자의 구체적인
  문제 정의와 요구조건을 데이터셋 근거와 대조하는 기능은
  [문제별 Fitness 분석 설계](problem-fitness-assessment.md)에 제안만 되어 있습니다.
- **갱신과 실행형 워크플로.** 공개데이터 변경을 주기적으로 확인하고, 허가된 범위에서
  다운로드·분석해 근거를 갱신하는 흐름과 에이전트용 스킬은
  [로드맵 조정안](mcp-workflow-roadmap.md)에 제안되어 있습니다. 채택하려면 `AGENTS.md`,
  MCP 범위, 스키마, CI 기준을 함께 바꿔야 합니다.
- **운영 인력.** 로드맵은 주당 카탈로그 8~12건과 카드 1~2건의 처리량, 그리고 서로 다른 사람
  reviewer와 owner를 가정합니다. 현재 기여자는 사실상 한 명입니다.

이 질문들의 처리 방향은 [로드맵 6절](roadmap.md#6-결정-대기-항목)과
[현재 작업](current-work.md)에서 추적합니다.

## 11. 더 읽을 문서

| 알고 싶은 것 | 문서 |
|---|---|
| AI Hub 외 제공처의 접근·권리·PyTorch 연결 가능성 | [다중 제공처 조사](multi-source-feasibility.md) |
| INNORIX 설치 파일의 기능·설치 동작·제약 | [패키지 정적 분석](innorix-agent-analysis.md) |
| 일정·수락 기준·범위 | [로드맵](roadmap.md) |
| 현재 수치와 gate 상태 | [로드맵 구현 상태](roadmap-status.md) |
| 진행 중인 일과 도움이 필요한 일 | [현재 작업](current-work.md) |
| 기여 방법 | [기여 가이드](../CONTRIBUTING.md) |
| 필드와 작성 규칙 | [스키마 v0.1](schema-v0.1.md) |
| 처음부터 따라 해 보기 | [클린룸 튜토리얼](end-to-end-tutorial.md) |
| 수집·분석 사용법 | [수집 가이드](collection-guide.md), [프로파일링 가이드](profiling-guide.md) |
| 권리·데이터 이용 | [데이터 이용 정책](data-usage-policy.md), [권리 검토](dataset-rights-review.md) |
| MCP 경계 | [MCP 실험판](mcp-preview.md) |
| 증거·승인 체계 | [acceptance audit](acceptance-audit.md), [program evidence](program-evidence.md), [readiness](roadmap-readiness.md) |
| 설계 이력과 재검토 | [기존 설계 재검토](existing-design-review.md) |
| 한계와 운영 | [알려진 제한](known-limitations.md), [유지보수·보안 정책](maintenance-security-policy.md) |
