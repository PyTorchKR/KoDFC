# KODFC 로드맵 구현 상태

기준일: **2026-07-31**

구현 검증 기준 commit: `ac59ab7b00a962fd9f2641b862b3f5b0c5b6358b`

이 문서는 [v0.1 로드맵](roadmap.md)의 목표와 위 commit의 저장소 증거를 대조한
스냅샷입니다. 문서 정합성 수정 자체는 위 구현 commit 바로 다음의 별도 commit에
기록합니다. 문서가 자기 자신의 아직 만들어지지 않은 commit SHA를 주장하지 않도록
구현 검증 기준과 문서 commit을 구분합니다.

**구현됨**, **로컬 검증됨**, **원격 CI 검증됨**, **목표 수락됨**은 서로 다른 상태입니다.
구조 검증을 통과한 초안이나 자동화 fixture를 사람 검토·실제 데이터 분석·공식 제공처
adapter로 계산하지 않습니다.

현재 checkout에는 Git remote가 없습니다. GitHub Actions workflow는 Linux·macOS와
CPython 3.12·3.13 matrix를 정의하지만, 이 환경에서는 원격 실행 URL이나 branch protection을
확인할 수 없습니다. 따라서 7월 gate와 이후 릴리스 gate는 수락하지 않습니다.

## 구현과 acceptance 상태

| 영역 | 구현 상태 | 로컬 증거 | 목표 acceptance |
|---|---|---|---|
| 패키지·스키마·CLI | 구현됨·검증됨 | Python 3.12.13에서 lock, lint, format, type, test, build 통과 | 원격 CI 미검증 |
| CI 자동화 | workflow 구현됨 | Linux·macOS × Python 3.12·3.13 matrix, repository status·audit, 설치 wheel CLI와 실제 MCP stdio 왕복 smoke 정의 | 원격 실행 0회 |
| 저장소·acceptance audit | 구현됨·검증됨 | 구조 상태, 고정 승인 레코드, card snapshot 무결성, catalog·card·profile·PyTorch 판정을 결정적 JSON으로 분리 | 실제 승인 레코드 0건 |
| 수집기 | 구현 후보 1개 | 범용 JSON/CSV mapping과 KODFC 정의 AIHub offline snapshot adapter, 안전한 `draft` 기본값 | 공식 제공처 형식 확인·owner 승인 adapter 0개 |
| 카탈로그 콘텐츠 | 구조상 유효한 초안 3건 | schema·의미·저장소 검증 통과 | `indexed`/`reviewed` 및 owner 승인 항목 0건 |
| Fitness Card | 구조상 유효한 초안 2건 | 연결·근거·한계 검증 통과 | 사람 검토 0건, `published` 0건 |
| 로컬 프로파일러 | 구현됨·검증됨 | JSONL·CSV·TSV·TXT, 결정적 샘플링, JSON·YAML·Markdown, 실행환경·`dataset_id` 증거 | 실제 데이터 profile card 0건 |
| artifact audit | 구현됨·검증됨 | profile 안전 경로·schema·중복 검사, PyTorch 일반 파일 정적 검사, 경합·FIFO 방어 | 연결된 실제 profile 0건, CPU 실행 검증 0건 |
| CPU PyTorch 예제 | 미구현 | 카드 schema와 정적 artifact 검사만 존재 | `loader_verified` 0건 |
| MCP 실험판 | 구현됨·범위 동결 | 로컬 stdio 읽기 전용 6개 도구, 설치 wheel의 실제 프로토콜 핸드셰이크 통과 | 원격 MCP는 v0.1 범위 밖 |
| 사용자 검증·릴리스 | 미수행 | 기여·유지보수 문서 골격 존재 | 검증 세션 0회, tag 0개, release 0개 |

AIHub adapter는 네트워크·로그인·API 키 없이 KODFC가 정의한 JSON/CSV snapshot 계약을
처리하는 **구현 후보**입니다. 공식 AIHub API 또는 내보내기 형식과 같다는 증거, 공개 가능한
실제 snapshot 대조, catalog owner 승인이 아직 없습니다. 따라서 현재 제공처 adapter 목표
수량은 1이 아니라 **0**입니다.

## 현재 저장소 판정

`kodfc repository status --repository-root .`의 구조적 결과는 다음과 같습니다.

| 구조 지표 | 현재 값 |
|---|---:|
| 카탈로그 데이터셋 | 3 |
| 연결된 Fitness Card | 2 |
| 유효한 Fitness Card | 2 |
| 무결성 문제 | 0 |

`kodfc repository audit --repository-root .`의 목표 판정은 다음과 같습니다.

| 목표 지표 | 후보/검사 수 | 인정 수 | 핵심 제외 사유 |
|---|---:|---:|---|
| 공개 대상 카탈로그 | 3 | 0 | 모두 `draft`, 검증된 catalog acceptance record 없음 |
| 사람 검토 Fitness Card | 2 | 0 | 모두 `draft`, 자동화 reviewer, owner 승인 record 없음 |
| 정적 profile report artifact | 0 | 0 | 연결된 실제 보고서 없음 |
| 정적 PyTorch artifact | 0 | 0 | `loader_verified` 주장과 연결 artifact 없음 |
| 최종 실제 profile card | 0 | 0 | card acceptance와 정적 report acceptance의 교집합 없음 |
| 실제 CPU PyTorch 예제 | 0 | 0 | 별도 실행 증거 형식과 실행 결과 없음 |

`acceptance/records.jsonl`은 존재하고 형식상 유효하지만 비어 있습니다. 정적 profile artifact
통과 수량은 사람 reviewer·card owner 승인까지 포함한 최종 로드맵 수량이 아닙니다. 최종
실제 profile card는 `fitness_cards`와 `profile_reports`의 인정 ID 교집합으로 산정해야 하며,
실제 CPU 실행은 정적 파일 존재만으로 추론하지 않습니다.

`artifact_snapshot_integrity`는 연결 카드 2개를 artifact 검사 뒤 같은 경로에서 다시 열어
파일 identity와 전체 상태가 유지됐는지 확인했고, 현재 `is_valid: true`, 불안정 카드 0건을
보고합니다. 일반 artifact 미인정은 실행 오류가 아니지만, 감사 도중 카드가 교체되면 해당
Fitness Card를 제외하고 audit 종료 코드가 `1`이 됩니다. 승인 ledger FIFO도 nonblocking으로
열어 일반 파일이 아니면 즉시 거부합니다.

패키지 metadata의 `0.1.0`은 목표 버전으로 예약된 값입니다. tag, release URL과 동일 commit의
원격 CI 증거가 없으므로 현재 wheel·sdist는 안정 공개 릴리스로 간주하지 않습니다.

## 월별 gate 상태

| gate | 상태 | 이미 구현·검증한 기반 | 수락을 막는 항목 |
|---|---|---|---|
| 7월 기반 | 차단 | 로컬 품질·빌드·설치 wheel CLI·실제 MCP stdio smoke 통과, 원격 matrix workflow 정의 | owner 미지정, remote·원격 CI URL·branch protection 증거 없음 |
| 8월 수집·사람 검토 | 계획 | offline adapter 후보, 보수적 audit, 고정 승인 레코드 schema 구현 | 공식 제공처 형식 대조, owner 승인, 카탈로그 30건·카드 5건 없음 |
| 9월 실제 분석·CPU PyTorch | 계획 | 실행환경·`dataset_id` schema와 profile·PyTorch artifact audit 구현 | 실제 report 2건, 사람 검토 연결, CPU loader 1건과 실행 증거 없음 |
| 10월 규모·사용성 | 계획 | 제한·결정적 샘플링·비공개 출력 기능 구현 | 예약 규모 검증, 튜토리얼 독립 재현, 사용자 세션 없음 |
| 11월 감사·공개 | 계획 | 문서·패키지·검증 골격 구현 | 선행 gate, 공개 수량, 외부 검증, tag와 release 증거 없음 |

## 누적 gate 기준선

| 월말 | 공개 대상 카탈로그 | 사람 검토 카드 | 실제 profile 카드 | CPU PyTorch 예제 | 제공처 adapter | 사용자 검증 |
|---|---:|---:|---:|---:|---:|---:|
| 현재 인정 | 0 | 0 | 0 | 0 | 0 | 0 |
| 현재 구현 후보 | 3개 초안 | 2개 초안 | 0 | 0 | 1 | 0 |
| 8월 최소 | 30 | 5 | 0 | 0 | 1 | 0 |
| 9월 최소 | 75 | 10 | 2 | 1 | 1 | 0 |
| 10월 최소 | 90 | 12 | 3 | 2 | 1 | 1 |
| 11월 최소 | 100 | 12 `published` | 3 `published` | 2 | 1 | 2 |

`dataset_count`와 `valid_card_count`는 구조 수치이며 공개·사람 검토 목표 수량이 아닙니다.
adapter 구현 후보도 공식 형식 fixture와 owner 검토 증거가 생기기 전까지 acceptance 수량에
포함하지 않습니다.

## 지원·검증 matrix

| 항목 | 최소·목표 범위 | 현재 증거 |
|---|---|---|
| Python 설치 최소 | 3.12 이상 | package metadata와 로컬 CPython 3.12.13 |
| v0.1 tested Python | CPython 3.12·3.13 | workflow 정의, 로컬 3.12.13만 실행 |
| v0.1 tested OS | Linux·macOS | 로컬 macOS 통과, 두 OS workflow 정의, 원격 실행 미평가 |
| Windows·상위 Python | 미검증 | 지원 acceptance 없음 |
| 기본 설치 | `torch` 비필수 | core dependency에 `torch` 없음, 새 환경 wheel 설치·CLI·MCP stdio smoke 통과 |

## 담당 역할

| 역할 | 현재 담당자 | 다음 조치 |
|---|---|---|
| release owner | 미지정 | remote·CI·지원 matrix와 릴리스 증거 책임자 지정 |
| catalog owner | 미지정 | AIHub 후보 계약을 공식 형식과 대조하고 30건 콘텐츠 검토 |
| card review owner | 미지정 | 사람 reviewer 배정과 5개 카드 검토 |
| profiling owner | 미지정 | 실제 데이터 후보·보고서·재현 증거 검토 |
| pytorch owner | 미지정 | CPU loader 예제와 실행 테스트 책임자 지정 |
| MCP owner | 미지정 | 현재 읽기 전용 범위와 원격 CI 회귀 증거 관리 |
| community owner | 미지정 | 10~11월 사용자 검증과 기록 책임자 지정 |

한 사람이 여러 역할을 맡을 수 있지만, 담당자와 증거가 없는 gate를 `수락`으로 바꾸지
않습니다.

## 다음 우선순위

1. **7월 gate 닫기:** 담당 역할과 배포 remote를 정하고 동일 SHA의 Linux·macOS ×
   Python 3.12·3.13 CI 성공 URL을 기록합니다. 설치 wheel CLI와 실제 stdio MCP smoke를
   필수 check로 확인합니다.
2. **첫 공식 adapter 검증:** AIHub 후보 계약을 제공처가 문서화한 형식 또는 공개 가능한
   실제 snapshot과 대조하고 catalog owner의 검토 결과와 pull request 증거를 남깁니다.
   현재 dataset별 acceptance record를 adapter 승인 기록으로 대신 사용하지 않습니다. 라이브
   scraping, 로그인과 API 키 사용은 포함하지 않습니다.
3. **콘텐츠 검토:** 카탈로그를 `indexed`/`reviewed`로 승격할 공식 근거를 확인하고 기존 카드
   초안 2건부터 실제 사람 reviewer가 출처·한계·확인일을 검토합니다.
4. **첫 실제 보고서:** 이용 조건이 명확하고 승인된 로컬 환경에서 데이터셋 2건을 분석해
   `reports/profiles/<dataset-id>/`에 공개 집계 보고서를 연결합니다. 원본이나 승인 샘플은
   저장소에 추가하지 않습니다.
5. **CPU 실행 증거:** `examples/pytorch/<dataset-id>/`에 CPU `Dataset`·`DataLoader` 예제를
   만들고 합성/재배포 가능한 fixture 및 승인된 실제 환경에서 한 batch 실행 결과를
   기록합니다. 정적 artifact audit만으로 완료 처리하지 않습니다.

MCP는 위 작업을 위해 기능 범위를 넓히지 않습니다. 카탈로그와 카드가 증가할 때 검색·조회,
결과 수 제한과 오류 처리만 회귀 검증합니다.

## v0.1 범위 동결

다음 항목은 지원기간의 구현·수량 gate에서 제외하고 `v0.2` 이후에 검토합니다.

- 이미지·오디오·비디오 프로파일러
- GPU 임베딩, 근접 중복과 일반 이상치 탐지
- 라이브 제공처 API·HTML 수집과 원본 자동 다운로드
- 원격 MCP, MCP를 통한 로컬 프로파일링, 인증과 운영 배포
- 데이터셋 비교·추천, LLM 호출과 모델 학습 baseline

## 로컬 재현 명령과 결과

저장소 루트(`pyproject.toml`이 있는 디렉터리)에서 실행합니다.

```bash
uv lock --check
uv sync --all-groups --frozen

uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov=kodfc --cov-report=term-missing --cov-fail-under=80

uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc card validate cards/aihub/aihub-569.yaml
uv run kodfc card validate cards/aihub/aihub-71565.yaml
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .
uv build --no-build-isolation --offline

uv venv .venv-smoke --python 3.12
uv pip install --python .venv-smoke/bin/python --offline dist/kodfc-*.whl
.venv-smoke/bin/kodfc --version
.venv-smoke/bin/kodfc schema list
.venv-smoke/bin/python scripts/smoke_installed_mcp.py --repository-root .
```

구현 검증 기준 commit에서 다음 결과를 확인했습니다.

- 전체 테스트 **266개 통과**
- branch coverage를 포함한 coverage **85.12%**
- Ruff lint·format과 strict mypy 통과
- 카탈로그 3건, 카드 2건과 저장소 무결성·acceptance audit 통과
- offline wheel·sdist 빌드 통과
- 새 Python 3.12 환경에 wheel을 설치해 `kodfc --version`, 4개 번들 schema 조회,
  설치된 `kodfc-mcp`의 실제 stdio 초기화·6개 tool 목록·`get_catalog_status` 왕복 통과

원격 CI 성공 증거는 아직 없습니다. 위 로컬 결과는 원격 tested matrix와 사람·콘텐츠
acceptance를 대신하지 않습니다.
