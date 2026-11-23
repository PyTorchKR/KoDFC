# KODFC 기존 설계 현황과 재설계 검토 기준

작성·확인일: **2026-09-16**

이 문서는 프로젝트 목적을 다시 설계하기 위해 기존 구상, 범위 변경, 구현과 산출물,
운영 가정을 한곳에 복원한 자료다. 새 목적이나 개발 계획을 확정하는 문서는 아니다.
라이선스·메타데이터 공개·데이터 접근 조건은 별도
[국내 공개데이터 이용·공개 검토](dataset-rights-review.md)에 정리한다.

조사 기준은 현재 작업 트리와 HEAD `4528ddc6fa5d61818147cd1e315cfe009088e95d`,
최초 커밋 `91911d4`, 범위를 조정한 커밋 `6f4db53`이다. 조사 시작 시 코드·설정·README에
기존 미커밋 변경이 있었으므로, 현재 구현을 HEAD의 확정 릴리스로 취급하지 않는다.
기존 [구현 상태 문서](roadmap-status.md)는 2026-08-01과 구현 커밋 `b60f536` 기준이다.
아래의 현재 검증 결과는 이 문서 작성 과정에서 다시 실행한 결과다.

## 1. 기존 프로젝트가 해결하려던 문제

**KODFC는 한국 공개·공공 AI 데이터셋을 실제 프로젝트에 쓰기 전에, 접근·이용 조건과
검토 근거를 확인하고 로컬에서 구조·품질 신호를 점검하게 하는 도구와 문서 체계다.**
이름은 Korean Public AI Dataset Fitness Cards이며 PyTorchKR 오픈소스 프로젝트로
정의되어 있다. [README](../README.md), [기존 로드맵](roadmap.md)

설계가 다루는 질문은 다음과 같다.

- 어떤 데이터가 있으며 어느 공식 출처에서 찾을 수 있는가?
- 신청·승인·이용 조건은 무엇이며, 확인하지 못한 조건은 무엇인가?
- 공식 설명, 공개 샘플, 실제 데이터 중 어디까지 검토했는가?
- 누락·형식 오류·정확 중복·분포 등 어떤 신호를 확인했는가?
- PyTorch에서 실제로 읽어 보았는가? 실행 환경과 재현 근거가 있는가?
- 어떤 용도와 제약을 고려해 사용자가 판단해야 하는가?

사용자에게 주려던 결과는 **근거와 한계가 있는 활용 판단 자료**다. 종합 품질점수나
순위를 제공하지 않으며, 원본 데이터를 재배포하는 제공처 역할도 맡지 않는다.
접근 가능, 상업 이용 가능, 재배포 가능은 각각 확인해야 한다.
[스키마 원칙](schema-v0.1.md), [데이터 이용 정책](data-usage-policy.md)

## 2. 대상 사용자와 아직 정하지 않은 우선순위

다음 사용자 구분은 README와 기여 절차를 토대로 복원한 해석이다. 별도 사용자 조사로
검증된 페르소나나 우선순위는 아니다.

| 사용자 | 기대했던 도움 | 현재 설계의 접점 |
|---|---|---|
| AI/ML 개발자·연구자 | 후보 탐색, 조건 확인, 직접 분석, 로딩 확인 | 검색 CLI, 카드, 프로파일러, PyTorch 예제 |
| 데이터셋·카드 기여자 | 여러 출처를 공통 형식으로 정리 | 오프라인 adapter, 카드 초안, 이슈·PR |
| reviewer·maintainer | 근거와 표현을 검토하고 상태를 승인 | 스키마, 저장소 audit, 승인 record |
| AI 개발 도구 사용자 | 클라이언트에서 카탈로그·카드 조회 | 로컬 읽기 전용 MCP |

문서에는 탐색 시간 단축, 선택 실패 감소, 카드 재사용률처럼 **사용자에게 생긴 효과를
측정하는 기준**이 별도로 정리되어 있지 않다. 현재 성공 기준은 콘텐츠 수량, 사람 검토,
재현 실행, 외부 검증과 릴리스 수락에 집중되어 있다. 재설계에서는 누구의 어떤 결정이
얼마나 쉬워져야 하는지 먼저 정할 필요가 있다. [기여 절차](../CONTRIBUTING.md),
[성공 기준](roadmap.md)

## 3. 초기 구상에서 현재 계획까지의 변화

최초 README와 현재 README의 목적 문장은 동일하다. 변화의 중심은 목적 자체보다
**지원기간의 기술 범위를 줄이고 완료 인정 조건을 구체화한 것**이다.

| 구분 | 최초 설계: 2026-07-30, `91911d4` | 조정 후 현재 설계 |
|---|---|---|
| 중심 산출물 | 카탈로그·카드·로컬 분석·커뮤니티 | 동일 |
| 이미지·GPU | 9월 확장 목표에 이미지 프로파일러와 GPU 기술 검증 | `v0.2` 이후 |
| 오디오 | 10월 확장 목표에 제한 형식 기술 검증 | `v0.2` 이후 |
| 지원 데이터 유형 | 11월 확장 목표에 텍스트·표·이미지·오디오 | 지원기간 분석은 텍스트·표 |
| PyTorch | 로딩 예제와 확장 baseline 구상 | 지원기간은 CPU 로딩 검증 |
| MCP | 로컬 읽기 전용 실험, 원격·추천은 후속 | 같은 경계를 유지하며 6개 조회 도구로 고정 |
| 완료 조건 | 출처·사람 검토·재현성 원칙 | 승인 record, artifact 지문, 원격 CI, 월별 누적 gate |
| 확장 계획 | 콘텐츠 수량과 기술 종류 확대 | 수량 확대·두 번째 공식 adapter 중심 |

범위 조정은 `6f4db53`(2026-07-31)에서 확인할 수 있다. 이후에는 실행 증빙,
월별 readiness, 릴리스 무결성과 게시 증거 검증이 추가되었다.
[변경 기록](../CHANGELOG.md), [현재 로드맵](roadmap.md)

과거 문서는 저장소 루트에서 다음과 같이 확인한다.

```bash
git show 91911d4:README.md
git show 91911d4:docs/roadmap.md
git diff 91911d4 6f4db53 -- docs/roadmap.md
```

## 4. 사용 흐름과 시스템 구조

일반적인 이용 흐름은 후보 검색 → 카드의 조건·근거 확인 → 사용자가 권한을 확보한
데이터의 로컬 분석 → 필요한 경우 CPU 로딩 확인이다. 콘텐츠 기여 흐름은 메타데이터
정규화 → 카드 초안 → 사람 검토 → 근거 연결 → 공개 승인이다.

```mermaid
flowchart TD
    A[사용자가 확보한 공식 메타데이터] --> B[오프라인 정규화]
    B --> C[카탈로그 초안]
    C --> D[Fitness Card 초안]
    E[권한을 확보한 로컬 데이터] --> F[allowed_root 내부 프로파일링]
    F --> G[공개 가능성을 검토할 집계 보고서]
    G --> D
    H[PyTorch 예제와 실행 근거] --> D
    D --> I[사람의 출처·권리·범위 검토]
    I --> J[카탈로그·카드 공개 상태 승인]
    C --> K[Repository API]
    J --> K
    K --> L[CLI · 로컬 읽기 전용 MCP]
    J --> M[승인·실행 증빙 audit]
    M --> N[월별 gate · 릴리스 readiness]
```

초안도 구조 검증을 통과하면 조회할 수 있으므로 조회 가능 여부가 출판 완료를 뜻하지는
않는다. 이용자는 `status`, `review.status`, `review.level`을 함께 확인해야 한다.
[MCP 계약](mcp-preview.md), [연결된 예제 흐름](end-to-end-tutorial.md)

구현은 파일 기반 Python 패키지다. 핵심 저장소는 JSONL·YAML·JSON 문서이며, 별도 웹
대시보드나 데이터베이스 서비스는 현재 구현의 중심에 없다. CLI와 MCP는 같은
`DatasetCatalogService`를 사용한다. [Repository API](../src/kodfc/repository.py),
[CLI](../src/kodfc/cli.py), [MCP 서버](../src/kodfc/mcp_server.py)

## 5. 정보 모델: 사실, 검토, 실행 증거의 분리

| 산출물 | 역할 | 주요 정보·저장 위치 |
|---|---|---|
| Catalog | 검색에 필요한 공통 사실 | 안정 ID, 출처, 태그, 언어, 접근·라이선스, 확인일; `catalog/datasets.jsonl` |
| Fitness Card | 활용 조건과 수행한 검토 | 근거, 검토 범위, 품질 신호, PyTorch, 활용처·한계; `cards/<source>/` |
| Profile report | 로컬 분석의 집계 결과 | 입력 지문, 샘플링, 한도, 통계, 실행 환경, 재현 명령; 공개 기여 시 `reports/profiles/<dataset-id>/` |
| PyTorch run report | 로더 실행 결과의 증빙 | CPU 환경, batch·tensor, label mapping, source commit·artifact 지문 |
| Acceptance record | 콘텐츠·실행의 검토·승인 선언 | catalog, card, 일반·대규모 profile, PyTorch 실행; `acceptance/records.jsonl` |
| Program evidence | 사업 일정과 공개 수락 증거 | adapter, 외부 사용자, 월별 gate, 원격 CI, 게시 릴리스; `evidence/program/` |

현재 번들 스키마는 위 모델을 세분한 10종이다(2026-09-20에 분석 후보 record가 더해져 11종). 공개된 원본의 권리를 KODFC의 코드
라이선스로 바꾸는 구조는 없다. [스키마 상세](schema-v0.1.md),
[스키마 등록부](../src/kodfc/schema_store.py)

Fitness Card에는 서로 다른 세 축이 있다.

- **검토 상태:** `draft`, `in_review`, `published`, `needs_update`.
- **검토 범위:** `metadata`, `documentation`, `public_sample`, `local_profile`, `baseline`.
- **항목별 확인 상태:** `verified`, `partially_verified`, `not_verified`,
  `not_assessed`, `not_applicable`.

검토 범위가 높다고 좋은 데이터라는 뜻은 아니다. `baseline` 같은 스키마 값이 있다고
실제 baseline 기능이나 실험 결과가 준비된 것도 아니다. 불명확한 권리는 `unknown`이나
`null`, 확인하지 않은 품질은 `not_assessed`로 남긴다.
[Fitness Card 스키마](../schemas/fitness-card.schema.json)

## 6. 실제 구현된 기능과 경계

| 영역 | 현재 구현 | 해석·제약 |
|---|---|---|
| 메타데이터 입력 | 로컬 JSON/CSV + YAML mapping, AIHub snapshot adapter, NIA 공식 6열 CSV adapter | 로그인·승인·라이브 수집·원본 다운로드를 수행하지 않음 |
| 검색 | 검색어 부분 일치와 제공처·모달리티·태스크·언어·접근 필터 | 의미 검색·품질 순위·개별 요구조건 추천은 없음 |
| 카드 | 초안 생성, 형식 검사, 카탈로그 경로 연결, 공개용 profile 연결 | 자동 초안과 보고서 연결만으로 사람 검토·출판을 인정하지 않음 |
| 프로파일러 | JSONL·CSV·TSV·TXT, 단일 파일·디렉터리, 결정적 표본 추출 | 이미지·오디오·비디오·의미 품질·GPU 분석은 범위 밖 |
| 분석 신호 | 파일·레코드·빈 값·오류, 길이·열·라벨 통계, 정확 중복 | 표본 통계를 전체 데이터 품질로 일반화할 수 없음 |
| 보고서 | JSON·YAML·한국어 Markdown, 입력 지문·환경·한도·재현 명령 | 해시 마스킹이 익명성이나 공개 권한을 보장하지 않음 |
| Repository API | ID·출처·분류·카드·근거 참조와 안전 경로 검사 | 구조 검증과 활용 적합성 판정은 별개 |
| PyTorch | AIHub 569·71565의 Dataset/DataLoader 예제 | 합성 fixture 중심; 실제 승인 데이터 실행은 별도 증빙 필요 |
| MCP | 로컬 stdio의 6개 읽기 도구 | 원본·artifact·외부 URL을 열지 않고 프로파일러를 실행하지 않음 |
| Audit·evidence | 승인·실행·월별 목표·CI·릴리스의 파일 및 지문 교차 검사 | 실제 외부 활동을 대신 수행하거나 사람 신원을 인증하지 않음 |
| 배포 | wheel·sdist·checksum 검사, 설치본 smoke와 CI workflow | 코드 버전 `0.1.0`이 게시 릴리스의 존재를 뜻하지 않음 |

기술 기준은 Python 3.12 이상, `uv`, `src/kodfc` 구조다. 주요 의존성은 `jsonschema`,
`PyYAML`, `mcp`이며 `torch`는 선택 의존성이다. 목표 원격 지원 조합은 Linux/macOS ×
CPython 3.12/3.13이다. [패키지 설정](../pyproject.toml)

주요 구현 근거: [수집기](../src/kodfc/collectors/),
[프로파일러](../src/kodfc/profilers/local.py), [카드 초안](../src/kodfc/card_template.py),
[PyTorch 예제](../examples/pytorch/README.md), [릴리스 검사](release-evidence.md)

MCP 도구는 `search_datasets`, `get_dataset`, `get_fitness_card`, `get_catalog_status`,
`get_schema`, `get_taxonomy`다. `plan_dataset_selection`은 정적인 확인 절차를 제공하는
prompt이며 서버 내부 추천·LLM 실행 기능은 아니다. [MCP 문서](mcp-preview.md)

## 7. 기존 일정과 성공 기준

지원기간은 **2026-07-01~2026-11-30**이며 월별 목표는 누적 최소량이다.
아래는 기존 계획의 복원이며 새 일정에 대한 약속은 아니다. [로드맵](roadmap.md)

| 월 | 카탈로그 | 카드 | 실제 profile 카드 | CPU 예제 | 추가 핵심 조건 |
|---|---:|---:|---:|---:|---|
| 7월 | 수량 목표 없음 | 수량 목표 없음 | — | — | 기반, 로컬 검증, 설치본 smoke, 원격 4조합 CI |
| 8월 | 30 | 5 | — | — | 공식 adapter 1, 실제 분석 후보·공개 대체 후보 |
| 9월 | 75 | 10 | 2 | 1 | 동일 입력 재현 실행과 승인된 CPU 실행 |
| 10월 | 90 | 12 | 3 | 2 | 제한 내 대규모 실행 1, 외부 사용자 검증 1 |
| 11월 | 100 | 12 | 3 | 2 | 카드 published, 외부 검증 누적 2, 최종 감사·릴리스 |

카탈로그는 `indexed` 또는 `reviewed`와 출처 대조·승인이 필요하다. 카드는 중간 gate에서
사람 검토를 거친 `in_review` 또는 `published`, 최종에는 `published`여야 한다.
공식 adapter 승인 1개, 로컬 MCP 실험판 1개, 원격 CI matrix와 게시 릴리스도 요구한다.

대규모 분석은 1GiB 이상 또는 100만 레코드 이상의 입력을 60분·메모리 8GiB·임시 디스크
8GiB 안에서 처리하는 목표다. 합성 대규모 데이터로 확장성은 검사할 수 있지만 실제
데이터 분석 카드 수량을 대신하지는 못한다.

11월 일반 목표 범위는 카탈로그 100~150건·카드 12~20건이며, 추가 인력이 있을 때의
확장 목표는 카탈로그 150~200건·카드 20~30건 등으로 별도 관리한다. 확장 목표는
핵심 gate가 지연되면 중단한다.

현재 `readiness`는 2026년 7~11월에 결합되어 있다. 앞선 월이 수락되지 않으면 후속 월도
수락되지 않으며, manifest의 선언 수량을 실제 audit·실행·CI 증거와 다시 대조한다.
[readiness 계약](roadmap-readiness.md), [구현](../src/kodfc/program/roadmap_readiness.py)

## 8. 2026-09-16에 확인한 실제 현황

| 항목 | 현재 파일·구현 | 기존 목표에서 인정되는 수량 |
|---|---|---:|
| 카탈로그 | 3건, 모두 `draft` | 0 |
| 연결된 카드 | 2건, 모두 자동화 보조 `draft` | 0 |
| 공개 profile | 실제 보고서 없음 | 0 |
| PyTorch 예제 | 합성 Dataset/DataLoader 2종, 카드 상태 `planned` | 승인 CPU 실행 0 |
| acceptance | `records.jsonl` 비어 있음 | 0 |
| 공식 adapter 승인 | 구현·fixture 존재, 실제 승인 ledger 없음 | 0 |
| 외부 사용자·월별 gate | 실제 ledger 없음 | 각 0 |
| 원격 CI | workflow 존재, 실제 matrix record 없음 | 0 |
| 게시 릴리스 | 배포 검사 코드 존재, 게시 record 없음; 로컬 remote·tag 없음 | 0 |

카탈로그의 세 항목은 `aihub-71565`(표 정보 질의응답 데이터), `aihub-569`(행정 문서
대상 기계독해 데이터), `aihub-116`(한국어 대화)다. 앞의 두 항목만 카드가 있다.
세 항목의 기존 라이선스·재배포·상업 이용 판단은 미확인 상태다. 이번 외부 정책 조사는
별도 검토 문서에 기록하고 카탈로그 상태를 임의로 승격하지 않았다.
[카탈로그](../catalog/datasets.jsonl), [카드](../cards/aihub/)

등록된 출처는 AIHub, 공공데이터포털, 서울 열린데이터광장, 커뮤니티 추천 출처다.
실제 카탈로그 콘텐츠는 모두 AIHub이며, 분류체계에 여러 모달리티가 있다는 사실이
모든 모달리티의 분석 지원을 뜻하지는 않는다.
[출처](../catalog/sources.yaml), [분류체계](../catalog/taxonomy.yaml)

현재 상태는 **검증·조회 도구는 갖추었지만, 사람 검토 콘텐츠와 실제 데이터 활용 효과는
아직 증명되지 않은 개발 snapshot**으로 해석하는 것이 타당하다. 이는 코드가 없다는
뜻도, 실제 공개 목표를 달성했다는 뜻도 아니다.

### 이번에 다시 실행한 검증

- `uv sync --all-groups`, `uv lock --check`: 통과.
- `uv run ruff check .`, `uv run ruff format --check .`: 통과.
- `uv run mypy`: 42개 source file 통과.
- `uv run pytest`: **687 passed, 2 skipped**. `torch` 미설치로 PyTorch 테스트 모듈 2개 제외.
- 카탈로그와 두 카드 검증: 통과.
- `repository status`: dataset 3, linked card 2, valid card 2, issue 0.
- `repository audit`, `evidence status`, `evidence remote-ci`, `evidence release`:
  구조 검사 통과, 목표 인정 수량 0.
- `evidence readiness`: `is_valid: true`, `is_ready: false`, 종료 코드 1.

환경은 macOS·CPython 3.12.13이다. coverage, 별도 torch 환경, 원격 CI, wheel 재빌드와
게시 검증은 이번 조사에서 재실행하지 않았다. 기존 상태 문서의 686개 테스트·85.66%
coverage·별도 CPU 테스트 11개는 과거 기록으로 구분한다.

## 9. 안전 경계와 공개 책임

기존 설계는 원본·승인 샘플·개인정보·제한 파생물을 저장소에서 제외한다. 프로파일링은
사용자가 승인받은 로컬 환경의 명시적 `allowed_root` 안에서만 수행하며, 경로 이탈과
symlink, 과도한 입력 크기를 제한한다. 보고서는 입력을 덮어쓰거나 기존 출력에 덮어쓰지
않는다. [프로파일링 가이드](profiling-guide.md)

공개 보고서의 라벨·열 이름은 기본적으로 해시 식별자로 치환하지만, 이것만으로
익명화·제3자 제공·국외 이전·파생 결과 공개가 허가되는 것은 아니다. 권리와 공개 범위는
별도로 검토해야 한다. 특히 메타데이터 파일의 이용허락과 연결된 원본 데이터의
이용허락은 구분해야 한다. [이용·공개 검토](dataset-rights-review.md)

현재 validator는 파일·참조·지문·선언의 정합성을 검사한다. 외부 PR·CI를 직접 방문해
실재를 증명하거나 사람 신원을 인증하지 않는다. 코드가 통과시킨 record에도 실제
검토 내용을 대조하는 사람의 책임이 남는다. [acceptance audit](acceptance-audit.md),
[program evidence](program-evidence.md)

## 10. 운영 가정과 문서상 남은 간극

로드맵은 주당 카탈로그 8~12건, 카드 1~2건을 처리하고 catalog owner와 별도 사람
reviewer가 있다는 가정에 기초한다. 현재 담당자는 지정되어 있지 않다.
유지보수·릴리스·보안 책임과 비공개 연락 채널도 미정이다.
[운영 가정](roadmap.md), [유지보수·보안 정책](maintenance-security-policy.md)

월별 manifest가 요구하는 역할은 `catalog`, `fitness_cards`, `local_profiles`, `pytorch`,
`mcp`, `provider_adapters`, `external_validation`, `release`의 **8개**다.
한 사람이 여러 역할을 맡을 수 있지만 독립 검토가 필요한 증거는 별도 사람을 요구한다.
[실제 역할 계약](../schemas/monthly-gate-manifest.schema.json)

재설계 전에 인지할 기존 문서·구현 간 차이는 다음과 같다.

| 차이 | 현재 확인 | 재설계에 주는 의미 |
|---|---|---|
| 상태 문서의 기준일 | 조사 시점에는 2026-08-01 기준. 2026-09-18에 일정 위험을 포함해 재발행 | 과거 테스트 수와 남은 작업을 현재값으로 복사하면 안 됨 |
| 역할 표 | 실제 manifest는 8개. `docs/roadmap.md`는 2026-09-18에 8개로 정정했고, `docs/roadmap-status.md`도 같은 날 8개 역할로 재발행 | provider adapter 책임을 포함해 역할과 운영 비용을 다시 정의해야 함 |
| acceptance 소개 | `acceptance/README.md`가 4 scope만 소개하던 불일치는 2026-09-18에 실제 계약의 5 scope로 정정 | 입문 문서가 실제 절차 복잡도를 다 설명하지 못함 |
| 공개 API 검증 | 상태 문서에는 잔여 과제. 2026-09-18에 `tests/test_public_api_surface.py`로 이름을 맞추고 `__all__` snapshot을 추가 | 일부 구현과 최종 API 감사·호환성 계약 완료를 구분해야 함 |
| 콘텐츠와 검사 기반 | 초안 3/2건에 비해 여러 증빙·릴리스 validator가 구현됨 | 사용자 가치와 사업 증빙을 별도 우선순위로 판단할 필요가 있음 |

현재 문서가 남겨 둔 개발 과제에는 분석 후보·공개 대체 후보 ledger, adapter와 profile의
source commit 결속 보강, 최종 API·감사 계약이 있다. 정확한 착수 범위는 기존 미커밋
변경을 정리한 후 다시 대조해야 한다. [기존 잔여 작업](roadmap-status.md)

## 11. 재설계에서 먼저 결정할 질문

아래는 조사에서 도출한 질문이며 채택된 새 방향은 아니다.

| 결정할 항목 | 기존 설계의 선택·상태 | 다시 물어야 할 질문 |
|---|---|---|
| 핵심 사용자 | 개발자·연구자·기여자·reviewer·AI 도구 사용자가 병존 | 첫 번째 사용자가 반드시 끝낼 일은 무엇인가? |
| 핵심 산출물 | 카탈로그·카드·프로파일러·예제·MCP를 함께 제공 | 가장 먼저 가치를 증명할 산출물 하나는 무엇인가? |
| 판단 맥락 | 일반적인 활용 조건과 한계를 기록 | 어떤 태스크·조직·이용 목적의 결정을 도울 것인가? |
| 차별성 | 여러 출처 공통 형식, 사람 검토, 로컬 근거 | 공식 메타데이터 조회 기능 위에 무엇을 더할 것인가? |
| 공개 범위 | 원본 제외, 카드·메타데이터·집계 중심 | 항목별 권리 확인 비용을 감당할 범위를 어디까지로 할 것인가? |
| 운영 방식 | Git 기반 기여·사람 승인 | 지속적으로 검토·갱신할 사람과 시간이 확보되는가? |
| 성공 지표 | 수량·검증·월별 gate·릴리스 | 실제 이용자의 시간·실패·재현성 개선을 어떻게 관찰할 것인가? |
| 사업 절차 | 특정 월별 gate가 패키지 기능에 포함 | 제품 기능과 지원사업 증빙을 함께 유지할 필요가 있는가? |
| 기술 확대 | 이미지·GPU·추천·원격·LLM은 후속 | 사용자 근거가 생기기 전까지 보류할 기능은 무엇인가? |

외부 조사에서는 AIHub가 이미 API Key 기반 메타데이터 조회용 공식 MCP를 안내하고
있음을 확인했다. 따라서 ‘AIHub 메타데이터를 MCP로 조회한다’는 기능만으로 차별성을
가정하기 어렵다. 이는 현재 공식 기능에서 도출한 해석이며, 기존 KODFC의 오프라인
읽기 전용 지원범위를 바꾸는 결정은 아니다.
[AIHub 공식 안내](https://aihub.or.kr/devsport/apimcp/list.do?currMenu=527&topMenu=100),
[공식 MCP 저장소](https://github.com/aihub-git/AIHub-MCP)

## 12. 원문을 찾아볼 때

| 확인 목적 | 우선 읽을 문서 |
|---|---|
| 목적·기능 개요 | [README](../README.md) |
| 범위·목표·지원기간 이후 | [로드맵](roadmap.md) |
| 과거 구현·수락 상태 | [로드맵 구현 상태](roadmap-status.md) |
| 모델과 상태 의미 | [스키마](schema-v0.1.md) |
| 입력·분석·연결 경험 | [수집](collection-guide.md), [프로파일링](profiling-guide.md), [튜토리얼](end-to-end-tutorial.md) |
| 공개 승인·증빙·월별 판정 | [audit](acceptance-audit.md), [program evidence](program-evidence.md), [readiness](roadmap-readiness.md) |
| 권리·외부 공개·접근 | [기존 정책](data-usage-policy.md), [이번 공식 출처 검토](dataset-rights-review.md) |
| 운영·배포 | [알려진 한계](known-limitations.md), [유지보수](maintenance-security-policy.md), [릴리스](release-checklist.md) |

