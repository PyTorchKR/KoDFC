# KODFC 로드맵 구현 상태

기준일: **2026-08-01**

구현 검증 기준 commit: `5ba1f81e5e2c3b1b2cdd48fa045f7b636df3c2f4`

이 문서는 [v0.1 로드맵](roadmap.md)의 조정된 gate와 위 commit의 저장소 증거를 대조한
스냅샷입니다. 문서 정합성 수정은 위 구현 commit 다음의 별도 commit으로 기록합니다.

## 결론

지원기간에 필요한 **저장소 측 기능과 검증 장치**는 구현했습니다. 카탈로그·카드·프로파일·
PyTorch·program evidence·원격 CI matrix·clean-room 재현·릴리스 게시 증거를 각각 고정
스키마와 읽기 전용 audit로 검증할 수 있고, 로컬 stdio MCP는 6개 조회 도구로 동결했습니다.

그러나 `v0.1.0`의 **실제 acceptance는 준비되지 않았습니다**. 현재 결과는 다음과 같습니다.

- `kodfc evidence readiness --repository-root .`: `is_valid: true`, `is_ready: false`, 종료 코드 `1`
- 공개 대상 카탈로그, 사람 검토 카드, 실제 profile, 승인된 CPU 실행, 공식 adapter 승인,
  외부 사용자 세션, 대규모 실행, 원격 CI matrix, 게시 릴리스: 모두 인정 `0`
- Git remote와 tag: 없음
- release/catalog/card/profiling/PyTorch/MCP/community owner: 미지정
- 실제 데이터, 사람 승인, 외부 세션, 원격 CI URL 또는 릴리스 게시를 합성 증거로 대신하지 않음

따라서 이 상태는 “로드맵을 판정하고 안전하게 수행할 코드가 준비됨”이며 “로드맵 결과가
수락됨”은 아닙니다.

## 구현 상태

| 영역 | 저장소 측 구현 | 현재 acceptance |
|---|---|---|
| 패키지·스키마·CLI | Python 3.12+, `uv`, 번들 schema 10개, 검증·검색·audit CLI | 로컬 검증 통과, 원격 matrix 0건 |
| CI | Linux/macOS × CPython 3.12/3.13, branch coverage, repository/evidence/build/install/MCP smoke, 별도 PyTorch job | workflow만 존재, 실제 원격 job URL 0건 |
| 공식 제공처 adapter | NIA AIHub 공식 카탈로그 6열 오프라인 형식, 합성 fixture, 결정적 변환·부분 실패·중복 검증 | owner 승인 adapter 0건 |
| 카탈로그 | schema·의미·출처·상태·승인 record audit | 유효한 `draft` 3건, 공개 인정 0건 |
| Fitness Card | schema·연결·근거·한계·사람 reviewer·owner 승인 audit | 유효한 자동화 초안 2건, `published` 0건 |
| 로컬 프로파일러 | JSONL·CSV·TSV·TXT, 결정적 샘플링, JSON/YAML/Markdown, 실행 환경·`dataset_id`, 자원 사용량 | 실제 공개 report·재현 실행 0건 |
| 대규모 프로파일 | 1 GiB/100만 레코드 기준과 60분·8 GiB 예산, 두 실행·교집합 검증 | 실제 제한 내 실행 0건 |
| CPU PyTorch | `aihub-569`, `aihub-71565` 합성 `Dataset`·`DataLoader`, 선택 의존성, CPU 테스트 | 계획 artifact 2건, 승인된 실행 교집합 0건 |
| 실행 증거 | 동일 입력 두 실행, UTC instant, source commit·Git blob digest, 같은 repository의 PR·CI, label redaction 검증 | profile/PyTorch 실행 record 0건 |
| Program evidence | adapter 승인, 외부 세션, 월별 manifest, 원격 4-cell matrix, 누적 gate·선행 gate 교차 검증 | 모든 ledger·matrix 0건 |
| Clean-room 재현 | collect → validate → profile → link → card init → validate → status의 정확한 명령·산출물 chain 검증 | 외부 사용자 세션 0건 |
| 릴리스 | wheel·sdist·SHA256SUMS 안전 검사, 동일 descriptor hash+archive 검증, tag·remote·재다운로드 게시 증거 분리 | 로컬 build 검증 통과, 게시 tag/release 0건 |
| MCP 실험판 | 로컬 stdio 읽기 전용 6개 도구와 설치 wheel 프로토콜 왕복 | 지원 범위 구현됨, 원격 MCP는 범위 밖 |

adapter와 PyTorch 예제의 합성 fixture는 구현·회귀 테스트용입니다. 공식 형식 owner 승인이나
승인된 실제 데이터 실행을 대신하지 않으므로 목표 수량에는 포함하지 않습니다. 카드의
`pytorch.status`도 두 건 모두 `planned`이고 `tested_environments`는 비어 있습니다.

## 현재 저장소 판정

`kodfc repository status --repository-root .` 결과입니다.

| 구조 지표 | 현재 값 |
|---|---:|
| 카탈로그 데이터셋 | 3 |
| 연결된 Fitness Card | 2 |
| 유효한 Fitness Card | 2 |
| 무결성 문제 | 0 |

`kodfc repository audit --repository-root .` 결과입니다.

| 판정 항목 | 검사/후보 | 인정 | 주요 제외 이유 |
|---|---:|---:|---|
| 공개 대상 카탈로그 | 3 | 0 | 모두 `draft`, 공식 출처 대조·owner 승인 record 없음 |
| 사람 검토 Fitness Card | 2 | 0 | 모두 `draft`, 자동화 reviewer, owner 승인 record 없음 |
| 정적 profile report | 0 | 0 | 연결된 공개 보고서 없음 |
| 재현 profile 실행 | 0 | 0 | 실행 record 없음 |
| 제한 내 대규모 profile 실행 | 0 | 0 | 실행 record 없음 |
| 정적 PyTorch artifact | 2 | 0 | 카드 상태 `planned`, CPU 환경·실행 증거 없음 |
| 승인된 PyTorch 실행 | 0 | 0 | 실행 record 없음 |
| 최종 실제 profile 카드 | 목표 3 | 0 | published 카드·정적 report·재현 실행 교집합 없음 |
| 최종 CPU PyTorch 예제 | 목표 2 | 0 | 사람 승인·loader status·Git-bound CPU 실행 교집합 없음 |
| 최종 대규모 실행 | 목표 1 | 0 | published 카드·정적 report·bounded 실행 교집합 없음 |

`acceptance/records.jsonl`은 형식상 유효하지만 비어 있습니다. audit는 카드 2개의 파일
identity·상태를 artifact 검사 뒤 다시 확인했고 `artifact_snapshot_integrity.is_valid: true`를
보고합니다. 정적 파일의 존재만으로 사람 검토나 실제 실행을 추정하지 않습니다.

## Program evidence와 최종 목표

`kodfc evidence status`, `evidence remote-ci`, `evidence release`는 모두 구조상 유효한 0건을
반환합니다. 파일 부재는 조작된 증거가 아니라 “아직 수행되지 않음”으로 보존됩니다.

| 최종 readiness 항목 | 목표 | 현재 인정 | 남음 |
|---|---:|---:|---:|
| 공개 카탈로그 | 100 | 0 | 100 |
| `published` Fitness Card | 12 | 0 | 12 |
| 최종 실제 profile 교집합 | 3 | 0 | 3 |
| CPU 실행 교집합 | 2 | 0 | 2 |
| 공식 adapter 승인 | 1 | 0 | 1 |
| 외부 사용자 세션 | 2 | 0 | 2 |
| 제한 내 대규모 profile 실행 | 1 | 0 | 1 |
| 동일 commit 원격 CI matrix | 1 | 0 | 1 |
| `v0.1.0` 게시 릴리스 record | 1 | 0 | 1 |

CPU 실행은 현재 source commit의 실제 Git commit object와 Dataset/DataLoader blob SHA-256,
실행 보고서의 repository URL, 승인 PR, 서로 다른 CI job을 함께 확인합니다. 최종 2건은
11월 manifest·동일 commit 원격 matrix·동일 repository와도 일치해야 합니다.

릴리스 검증은 구조와 게시 실재를 분리합니다. 일반 `evidence release`는 ledger 구조를
검사하고, 게시 후 전용 workflow의 `--strict-publication`은 정확한 `v0.1.0` tag, 같은 remote,
재다운로드한 wheel·sdist·SHA256SUMS까지 모두 확인해야 성공합니다.

## 월별 gate 상태

| gate | 현재 상태 | 저장소 측 기반 | 수락을 막는 실제 항목 |
|---|---|---|---|
| 7월 기반 | 차단 | 로컬 품질·build·설치 wheel·MCP protocol·4-cell workflow 구현 | owner, monthly manifest, remote, 실제 4-cell CI 증거 없음 |
| 8월 수집·사람 검토 | 선행 gate로 차단 | 공식 형식 adapter·audit·clean-room 검증 구현 | 카탈로그 30, 카드 5, adapter 승인 1 모두 0 |
| 9월 분석·CPU PyTorch | 선행 gate로 차단 | profile·실행·Git blob·PyTorch 검증 구현 | 카탈로그 75, 카드 10, profile 2, CPU 1 모두 미달 |
| 10월 규모·사용성 | 선행 gate로 차단 | 대규모 예산·재현·외부 세션 검증 구현 | 카탈로그 90, 카드 12, profile 3, CPU 2, 대규모 1, 세션 1 미달 |
| 11월 감사·공개 | 선행 gate로 차단 | 최종 교집합·archive·게시 검증 구현 | 최종 수량, 세션 2, 원격 matrix, tag·release 모두 없음 |

모든 월의 `monthly-gates.jsonl` snapshot이 없고 7월 gate가 준비되지 않았으므로 후속 gate의
`prerequisite_gates_ready`도 `false`입니다. 선행 gate를 건너뛰어 11월만 수락할 수 없습니다.

## 담당 역할

| 역할 | 현재 담당자 | 필요한 다음 조치 |
|---|---|---|
| release owner | 미지정 | remote·branch protection·CI matrix·릴리스 게시 책임 지정 |
| catalog owner | 미지정 | 공식 adapter fixture 대조와 카탈로그 승격 승인 |
| card review owner | 미지정 | 실제 사람 reviewer 배정과 카드 출판 승인 |
| profiling owner | 미지정 | 적법한 실제 데이터 분석·재현·대규모 실행 검토 |
| pytorch owner | 미지정 | 승인 환경 CPU 실행과 label mapping 검토 |
| MCP owner | 미지정 | 6개 읽기 전용 기능의 원격 CI 회귀 관리 |
| community owner | 미지정 | clean-room 사용자 세션 2회와 처리 결과 기록 |

## 다음 실행 순서

1. 담당 owner와 배포 remote를 지정하고 동일 commit의 Linux/macOS × Python 3.12/3.13
   성공 job URL을 `remote-ci-matrix.json`에 기록합니다.
2. NIA AIHub adapter fixture를 공식 문서화 형식과 대조하고 별도 사람 reviewer·owner의
   adapter 승인 record를 남깁니다.
3. 공식 1차 출처를 검토해 8월 누적 카탈로그 30건과 카드 5건부터 실제 acceptance record로
   승격합니다. 불명확한 이용 조건은 계속 `unknown`으로 둡니다.
4. 승인된 로컬 환경에서 실제 데이터 profile 두 번 실행과 CPU 합성+승인 범위 실행을 남기고,
   공개 집계 보고서만 저장소에 연결합니다. 원본·승인 샘플·라벨 원문은 커밋하지 않습니다.
5. 문서만 제공한 외부 참여자의 clean-room 세션을 기록하고 발견 이슈의 처리 결과를 연결합니다.
6. 각 월 manifest에 현재 audit SHA-256과 인정 ID snapshot을 기록해 순서대로 gate를 닫습니다.
7. 모든 최종 수량을 충족한 동일 commit에서만 `v0.1.0`을 게시하고 전용 재다운로드 검증을
   실행합니다.

MCP 범위는 이 작업을 위해 넓히지 않습니다. 원격 transport, 비교·추천, 임의 경로 profile,
LLM 호출과 GPU 작업은 계속 지원기간 이후 범위입니다.

## 검증 기준과 결과

저장소 루트에서 사용하는 기준 명령입니다.

```bash
uv lock --check
uv sync --all-groups --frozen

uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov=kodfc --cov-branch --cov-report=term-missing --cov-fail-under=80

uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc card validate cards/aihub/aihub-569.yaml
uv run kodfc card validate cards/aihub/aihub-71565.yaml
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .
uv run kodfc evidence status --repository-root .
uv run kodfc evidence remote-ci --repository-root .
uv run kodfc evidence release --repository-root .
uv run kodfc evidence readiness --repository-root .

uv build --no-build-isolation --offline
uv run --frozen python scripts/release_artifacts.py checksums write --dist-dir dist
uv run --frozen python scripts/release_artifacts.py checksums verify --dist-dir dist
uv run --frozen python scripts/release_artifacts.py wheel inspect --dist-dir dist
uv run --frozen python scripts/release_artifacts.py sdist inspect --dist-dir dist --extract-to .sdist-inspect
```

구현 검증 기준 commit에서 확인한 결과입니다.

- macOS, CPython **3.12.13**
- 전체 테스트 **641개 통과**, 기본 환경의 PyTorch 테스트 **2개 skip**
- branch coverage **85.92%**
- Ruff lint·format, strict mypy, `uv lock --check` 통과
- 별도 CPU PyTorch 환경에서 예제 테스트 **11개 통과**
- catalog 3건, card 2건의 schema·repository status·audit 통과
- program/remote/release evidence 구조 검증 통과, 인정 수량은 모두 0
- wheel·sdist build, SHA256SUMS write/verify, wheel/sdist 안전 검사 통과
- `evidence readiness`는 구조상 유효하지만 목표 미달을 정확히 나타내며 종료 코드 `1`

원격 CI 성공, 사람·콘텐츠 acceptance와 공개 릴리스는 아직 검증하지 않았습니다. 위 로컬 결과는
그 외부 증거를 대신하지 않습니다.
