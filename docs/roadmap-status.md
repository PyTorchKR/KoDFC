# KODFC 로드맵 구현 상태

기준일: **2026-07-31**

구현 기준 commit: `91911d448c768ffa1d6ca7943eb8a0af3781aa4e`

이 문서는 `docs/roadmap.md`의 목표와 현재 저장소 증거를 대조한 스냅샷입니다. **구현됨**,
**로컬 검증됨**, **원격 CI 검증됨**을 구분하며, 구조 검증을 통과한 초안을 사람 검토 또는
출판 완료로 계산하지 않습니다.

현재 로컬 checkout에는 Git remote가 설정되어 있지 않습니다. GitHub Actions workflow는
저장소에 있지만 이 환경에서는 원격 실행 결과와 branch protection을 확인할 수 없습니다.
아래 품질 결과는 구현 기준 commit과 이 범위 재정립 작업트리에서 수행한 로컬 검증입니다.
최종 commit을 만들면 이 SHA와 원격 CI 증거를 새 clean `HEAD` 기준으로 다시 고정해야 합니다.

## 구현과 acceptance 상태

| 영역 | 구현 상태 | 로컬 증거 | 원격·콘텐츠 acceptance |
|---|---|---|---|
| 패키지·스키마·CLI | 구현됨 | Python 3.12.13에서 lint·type·test·build 통과 | 원격 CI 미검증 |
| 저장소 의미 검증·acceptance audit | 2단계 구현됨 | 고정 JSONL 승인 레코드의 schema·ID·현재 값·사람 reviewer 대조, 실제 golden repository 문제 0건 | 실제 승인 레코드와 profile·PyTorch artifact audit가 없어 목표 인정 0건 |
| 수집기 | 구현됨 | 범용 JSON/CSV mapping과 AIHub 고정 snapshot offline adapter, 안전한 기본 `draft`, 중복·부분 실패·출처 테스트 | AIHub 실제 snapshot과 입력 계약에 대한 owner 검토 증거 없음 |
| 카탈로그 콘텐츠 | 초안 3건 | 스키마·저장소 검증 통과 | `indexed`/`reviewed` 목표 인정 항목 0건 |
| Fitness Card | 유효 초안 2건 | 연결·근거 참조 검증 통과 | 사람 검토 카드 0건, `published` 0건 |
| 로컬 프로파일러 | 구현됨 | JSONL·CSV·TSV·TXT, 결정적 샘플링과 3개 출력 형식 테스트 통과 | 실제 데이터 profile report 0건 |
| CPU PyTorch 예제 | 미구현 | 카드 필드와 설계만 존재 | `loader_verified` 0건 |
| MCP 실험판 | 구현됨·범위 동결 | 로컬 stdio 읽기 전용 6개 도구와 프로토콜 테스트 통과 | 원격 MCP는 v0.1 범위 밖 |
| 사용자 검증·릴리스 | 미수행 | 기여 템플릿과 기본 문서 존재 | 저장소 기록 세션 0회, 로컬 tag 0개, 원격 release URL 미평가 |

현재 golden slice의 구조적 저장소 상태는 데이터셋 **3건**, 연결 카드 **2건**, 유효 카드
**2건**, 무결성 문제 **0건**입니다. 세 항목은 모두 `draft`이고 두 카드는 AIHub 공식 상세
페이지를 정리한 `codex-assisted-draft`입니다. 따라서 새 로드맵의 카탈로그·사람 검토 카드
수량에는 아직 포함되지 않습니다. 보수적 acceptance audit도 카탈로그 인정 **0건**, 카드
인정 **0건**과 항목별 상태·자동화 reviewer·승인 증거 부재 사유를 결정적으로 보고합니다.

패키지 metadata의 `0.1.0`은 목표 버전으로 예약된 값이며, tag와 릴리스 acceptance가 없는
현재 wheel·sdist는 안정 공개 릴리스로 간주하지 않습니다.

## 월별 gate 상태

| gate | 상태 | 현재 증거 | 수락을 막는 항목 |
|---|---|---|---|
| 7월 기반 | 차단 | 로컬 품질·빌드·MCP 검증 통과 | owner 미지정, remote·원격 CI·tested matrix 증거 없음 |
| 8월 수집·사람 검토 | 계획 | 범용 collector, AIHub offline adapter와 보수적 acceptance audit·owner 기록 형식 구현 | 실제 snapshot 검토·승인 레코드·30개/5개 콘텐츠 없음 |
| 9월 실제 분석·CPU PyTorch | 계획 | 텍스트·표 프로파일러와 실행환경·dataset 연결 schema 구현 | artifact audit, 실제 report 2개, CPU loader 1개 없음 |
| 10월 규모·사용성 | 계획 | 제한·샘플링·출력 기능 선행 구현 | 예약 규모 검증, 튜토리얼 검증, 사용자 세션 없음 |
| 11월 감사·공개 | 계획 | 문서·패키지 골격 존재 | 이전 gate, 공개 수량, 외부 검증과 release 증거 없음 |

## 누적 gate 기준선

| 월말 | 공개 대상 카탈로그 | 사람 검토 카드 | 실제 profile 카드 | CPU PyTorch 예제 | 제공처 adapter | 사용자 검증 |
|---|---:|---:|---:|---:|---:|---:|
| 현재 | 0 | 0 | 0 | 0 | 1 | 0 |
| 8월 | 30 | 5 | 0 | 0 | 1 | 0 |
| 9월 | 75 | 10 | 2 | 1 | 1 | 0 |
| 10월 | 90 | 12 | 3 | 2 | 1 | 1 |
| 11월 | 100 | 12 `published` | 3 `published` | 2 | 1 | 2 |

수량 인정 조건은 `docs/roadmap.md`의 **상태와 수량 해석**을 따릅니다. `dataset_count`,
`valid_card_count`는 구조적 현황이며 위 표의 공개·사람 검토 수량과 같은 지표가 아닙니다.

## 지원·검증 matrix

| 항목 | 최소·목표 범위 | 현재 증거 |
|---|---|---|
| Python 설치 최소 | 3.12 이상 | package metadata와 로컬 3.12.13 |
| v0.1 tested Python | CPython 3.12·3.13 | workflow 정의만 존재, 원격 실행 미평가 |
| v0.1 tested OS | Linux·macOS | 로컬 macOS 통과, Linux·macOS workflow 정의, 원격 실행 미평가 |
| Windows·상위 Python | 미검증 | 지원 acceptance 없음 |
| 기본 설치 | `torch` 비필수 | core dependency에 `torch` 없음, 설치본 CLI·MCP stdio 프로토콜 smoke workflow 정의·원격 미평가 |

## 담당 역할

| 역할 | 현재 담당자 | 다음 조치 |
|---|---|---|
| release owner | 미지정 | remote·CI·지원 matrix와 릴리스 증거 책임자 지정 |
| catalog owner | 미지정 | AIHub offline adapter 검토와 30건 콘텐츠 책임자 지정 |
| card review owner | 미지정 | 사람 reviewer 배정과 5개 카드 검토 책임자 지정 |
| profiling owner | 미지정 | 실제 데이터 후보·보고서 연결 규칙 책임자 지정 |
| pytorch owner | 미지정 | CPU loader 예제와 테스트 책임자 지정 |
| MCP owner | 미지정 | 현재 읽기 전용 범위의 회귀 테스트 책임자 지정 |
| community owner | 미지정 | 10~11월 사용자 검증과 기록 책임자 지정 |

한 사람이 여러 역할을 맡을 수 있지만, 담당자가 지정되지 않은 gate는 `수락`으로 바꾸지
않습니다.

## 다음 우선순위

1. **7월 gate 닫기:** 담당 역할을 지정하고 배포 대상 remote를 연결한 뒤 동일 SHA의
   Python 지원 matrix GitHub Actions 성공 URL을 기록합니다. wheel 설치본 CLI·stdio MCP
   smoke도 CI gate로 승격합니다.
2. **첫 공식 수집 경로 검토:** 구현된 AIHub offline adapter와 비민감 고정 fixture를
   catalog owner가 검토하고, 공개 가능한 실제 snapshot으로 결과를 대조합니다. 라이브
   scraping, 로그인과 API 키 사용은 포함하지 않습니다.
3. **콘텐츠 검토:** 카탈로그 항목을 `indexed`/`reviewed`로 승격할 근거 검토를 진행하고,
   기존 카드 초안 2건부터 실제 사람 reviewer가 출처·한계·확인일을 검토합니다.
4. **9월 입력 준비:** 이용 조건이 명확하고 승인된 로컬 환경에서 분석할 수 있는 실제
   데이터셋 2건과 대체 후보를 정합니다. 원본이나 승인 샘플은 저장소에 추가하지 않습니다.
5. **보고서 연결 규칙:** 첫 실제 분석 전에 `reports/profiles/<dataset-id>/` 경로, 카드의
   `local_profile` evidence, `execution_environment`와 선택적 `dataset_id` schema 필드,
   안전한 저장소 상대경로와 artifact 존재 검증을 구현합니다.
6. **Acceptance audit:** 구현된 `kodfc repository audit --repository-root .`는 구조 수치와
   목표 인정 수치를 결정적으로 분리합니다. 고정 `acceptance/records.jsonl`의 schema,
   중복, dataset ID, status·URL·날짜·reviewer 일치와 자동화 식별자를 검사합니다. 실제
   golden 승인 레코드는 없으므로 공식 출처 대조·owner 승인과 사람 reviewer 여부는
   `not_verifiable`로 제외합니다. 다음 단계에서는 profile·PyTorch 연결 검사를 추가합니다.

MCP는 위 작업을 위해 기능 범위를 넓히지 않습니다. 카탈로그와 카드가 증가할 때 검색·조회,
결과 수 제한과 오류 처리 회귀만 확인합니다.

## v0.1 범위 동결

다음 항목은 지원기간의 구현·수량 gate에서 제외하고 `v0.2` 이후에 검토합니다.

- 이미지·오디오·비디오 프로파일러
- GPU 임베딩, 근접 중복과 일반 이상치 탐지
- 라이브 제공처 API·HTML 수집과 원본 자동 다운로드
- 원격 MCP, MCP를 통한 로컬 프로파일링, 인증과 운영 배포
- 데이터셋 비교·추천, LLM 호출과 모델 학습 baseline

## 로컬 재현 명령

저장소 루트(`pyproject.toml`이 있는 디렉터리)를 현재 디렉터리로 두고 실행합니다.

```bash
uv lock --check
uv sync --all-groups --frozen

uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc card validate cards/aihub/aihub-71565.yaml
uv run kodfc card validate cards/aihub/aihub-569.yaml
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .

uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov=kodfc --cov-report=term-missing --cov-fail-under=80
uv build --no-build-isolation --offline
```

구현 기준 commit과 이 작업트리의 로컬 결과는 전체 테스트 **235개 통과**, branch coverage를
포함한 coverage **84.24%**, Ruff·mypy·저장소 무결성·acceptance audit와 wheel·sdist 빌드
통과입니다. 이 수치는 정확한
명령과 commit에 연결된 스냅샷이며, 장기 acceptance 기준은 coverage **80% 이상**입니다.
원격 CI 성공 증거는 아직 없습니다.
