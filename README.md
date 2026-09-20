# KODFC

**KODFC(Korean Public AI Dataset Fitness Cards)**는 한국의 공개·공공 AI 데이터셋을
실제 AI/ML 프로젝트에서 활용하기 전에 필요한 정보를 일관된 형식으로 정리하고,
로컬에서 데이터 구조와 품질 신호를 점검할 수 있게 하는 PyTorchKR 오픈소스 프로젝트입니다.

KODFC는 데이터셋에 단일 점수나 순위를 부여하지 않습니다. 대신 데이터 접근 조건,
이용 조건, 문서화 수준, 데이터 구조, 확인된 품질 신호, PyTorch 활용 가능성,
추천 활용처와 주의사항을 근거와 함께 기록합니다.

> 현재 상태: `v0.1` 개발 단계. 스키마·CLI·범용 수집기·텍스트·표 로컬 프로파일러,
> 읽기 전용 Repository API와 로컬 stdio MCP 실험판은 로컬 검증을 통과했습니다.
> 이 개발 snapshot의 구조 검증은 사람 검토, 실제 데이터 품질 검증이나 원격 CI
> acceptance를 뜻하지 않습니다. 최신 수량과 증거는 [로드맵 구현 상태](docs/roadmap-status.md)를
> 확인하세요.

프로젝트 목적을 다시 검토하기 위한 자료는
[기존 설계 현황과 재설계 검토 기준](docs/existing-design-review.md),
[국내 공개데이터의 메타데이터·접근·외부 공개 조건 검토](docs/dataset-rights-review.md),
[공개데이터 갱신·로컬 분석·에이전트 MCP 로드맵 조정안](docs/mcp-workflow-roadmap.md)에
정리되어 있습니다. 조정안은 주기적 변경 확인, 허용된 다운로드·분석, 메타데이터 갱신과
에이전트용 스킬을 새 제품의 핵심 흐름으로 제안합니다. 아래 기능 목록과 MCP 범위는
현재 구현을 설명합니다.

사용자가 해결하려는 문제와 데이터의 요구조건을 대조하는 기능은
[문제별 Fitness 분석 설계](docs/problem-fitness-assessment.md)에 정리했습니다.
현재 카드의 활용 후보·근거를 확장하는 제안이며, 해당 분석 도구는 아직 구현되지 않았습니다.

## 주요 기능

- 여러 국내 데이터 제공처의 메타데이터를 공통 형식으로 관리하는 카탈로그
- 데이터셋의 활용 조건과 검토 결과를 기록하는 Fitness Card 스키마
- JSONL 카탈로그와 YAML/JSON 카드의 형식을 검사하는 CLI
- 로컬 JSON·CSV 메타데이터와 명시적 mapping 설정을 사용하는 범용 수집·정규화 CLI
- 저장된 AIHub 고정 snapshot을 읽는 전용 offline adapter와 CLI
- NIA가 공공데이터포털에 공개한 AIHub 데이터셋 정보 CSV의 고정 형식 offline adapter
- 검증된 카탈로그 항목에서 사람이 검토할 Fitness Card 초안을 만드는 CLI
- 카탈로그에 카드 경로를 no-clobber로 연결하고 공개용 profile report를
  카드 초안에 보수적으로 연결하는 clean-room workflow
- 중복 ID, 분류체계 참조, 카드 경로·ID와 근거 참조를 확인하는 의미 검증
- 출처·모달리티·태스크·검색어 기반 카탈로그 검색
- JSONL·CSV·TSV·TXT를 읽기 전용으로 분석하는 결정적 로컬 프로파일러
- 원문을 포함하지 않는 JSON·YAML·Markdown 집계 보고서와 JSON Schema
- 경로 탈출과 심볼릭 링크 이탈을 차단하는 읽기 전용 Repository API
- 구조 상태와 카탈로그·카드·profile·PyTorch 목표 인정/제외 근거를 분리하고,
  고정 JSONL 승인 레코드를 실제 값과 대조하는 acceptance audit
- 공식 adapter 승인·외부 사용자 session·월별 누적 gate·게시 릴리스를 고정 JSONL에서 검증하는
  읽기 전용 program evidence status
- Linux/macOS × Python 3.12/3.13 원격 CI record와 repository 실제 acceptance를 교차하는
  월별 roadmap readiness
- 데이터셋 검색·조회, 카드·상태·스키마·분류체계 조회용 MCP 실험판
- 이슈와 Pull Request를 통한 커뮤니티 데이터셋 등록·검토 절차

지원기간에는 MCP를 **로컬 stdio 읽기 전용 실험판**으로만 제공합니다. 원격 운영,
데이터셋 비교·추천, MCP를 통한 로컬 경로 분석, LLM·GPU 작업 연동은 카탈로그와 분석
도구가 안정화된 이후의 후속 마일스톤입니다.

## 빠른 시작

최소 Python 3.12와 [uv](https://docs.astral.sh/uv/)가 필요합니다. `v0.1` 릴리스의 목표
tested matrix는 CPython 3.12·3.13과 Linux·macOS입니다. 상위 Python과 Windows는 같은 CI
gate를 통과하기 전까지 미검증 범위입니다.

```bash
uv sync --all-groups
uv run kodfc schema list
uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc catalog search catalog/datasets.jsonl --task retrieval --language ko
uv run kodfc card validate tests/fixtures/card-valid.yaml
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .
uv run kodfc evidence status --repository-root .
uv run kodfc evidence remote-ci --repository-root .
uv run kodfc evidence readiness --repository-root . --month 2026-07
uv run kodfc evidence readiness --repository-root .
uv run kodfc profile sample.csv --allowed-root examples/profiling --output-format markdown
```

개발 검증은 다음 명령으로 실행합니다.

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## CLI

```text
kodfc schema list
kodfc schema show acceptance-record
kodfc schema show adapter-approval-record
kodfc schema show analysis-candidate-record
kodfc schema show external-user-session
kodfc schema show monthly-gate-manifest
kodfc schema show release-publication-record
kodfc schema show remote-ci-matrix-record
kodfc schema show catalog
kodfc schema show fitness-card
kodfc schema show profile-report
kodfc schema show pytorch-run-report
kodfc catalog collect <metadata.json|csv> --config <mapping.yaml> --collected-at YYYY-MM-DD
kodfc catalog collect-aihub <snapshot.json|csv> --format <json|csv> --collected-at YYYY-MM-DD
kodfc catalog collect-nia-aihub <official.csv> --collected-at YYYY-MM-DD [--encoding utf-8-sig|cp949]
kodfc catalog link-card <catalog.jsonl> --dataset-id <id> --card-path <path> --output <new.jsonl>
kodfc catalog validate <catalog.jsonl>
kodfc catalog search <catalog.jsonl> [filters]
kodfc card validate <card.yaml>
kodfc card init --repository-root <path> --dataset-id <id> --reviewer <name>
    [--reviewed-at YYYY-MM-DD] [--profile-report <path>] [--force]
kodfc profile <input> --allowed-root <path> [limits/output options]
kodfc repository status --repository-root <path>
kodfc repository audit --repository-root <path>
kodfc repository search --repository-root <path> [--query <text>] [--source <id>]
    [--modality <m>] [--task <t>] [--language <tag>] [--access-type <type>]
    [--offset N] [--limit N] [--max-results N]
kodfc repository get --repository-root <path> <dataset-id>
kodfc repository card --repository-root <path> <dataset-id>
kodfc evidence status --repository-root <path>
kodfc evidence remote-ci --repository-root <path>
kodfc evidence candidates --repository-root <path>
kodfc evidence release --repository-root <path> [--strict-publication]
kodfc evidence readiness --repository-root <path> [--month 2026-07|2026-08|2026-09|2026-10|2026-11]
kodfc mcp serve --repository-root <path> [--max-results N]
```

CLI의 출력과 오류 메시지는 한글을 기본으로 하며, 명령어·스키마 필드·Python 공개 API는
영어 식별자를 사용합니다. 필수 인수 누락, 허용되지 않은 명령·선택값, 잘못된 정수 같은
사용법 오류는 종료 코드 2를 유지하며, 오류 메시지에 사용자가 입력한 값이나 절대경로를
다시 출력하지 않습니다.

## 저장소 구조

```text
.
├── acceptance/              # 사람 검토·owner 승인 JSONL 레코드
├── evidence/program/        # adapter·외부 session·월별 gate·원격 CI·게시 릴리스 증거
├── catalog/                 # 데이터셋 목록, 출처, 분류체계
├── cards/                   # 출처별 Fitness Card
├── reports/                 # 공개 검토 전에는 비어 있는 집계 보고서 구조
├── schemas/                 # JSON Schema v0.1
├── examples/                # 수집 mapping과 프로파일링용 가상 예제
├── scripts/                 # 릴리스 아티팩트 검사와 설치본 MCP smoke 스크립트
├── benchmarks/              # 검증 경로 표준 라이브러리 벤치마크
├── src/kodfc/               # 수집기, 프로파일러, Repository API, CLI와 MCP
├── tests/                   # 스키마·CLI·수집·프로파일링·MCP 테스트
├── docs/                    # 스키마, 정책, 로드맵 문서
└── .github/                 # 이슈·PR 템플릿과 CI
```

## 스키마 v0.1의 원칙

1. **근거 우선**: 판단에는 출처 문서, 공개 샘플, 로컬 분석 결과 등의 근거를 연결합니다.
2. **검토 범위 명시**: 문서만 검토했는지, 샘플이나 전체 데이터를 분석했는지 구분합니다.
3. **단일 점수 금지**: 종합 점수 대신 항목별 상태와 주의사항을 제공합니다.
4. **미확인 상태 허용**: 확인하지 못한 정보를 추정하여 채우지 않고 `not_assessed`로 남깁니다.
5. **원본 데이터 비포함**: 승인·이용 제한이 있는 원본 데이터는 저장소에 재배포하지 않습니다.

자세한 필드와 작성 규칙은 [스키마 v0.1 문서](docs/schema-v0.1.md)를 참고하세요.

## 배포 아티팩트 무결성

빌드 결과는 표준 라이브러리만 사용하는 스크립트로 wheel·sdist 내용과 checksum을
검사합니다. `SHA256SUMS`는 checksum 파일 자체와 `uv build`의 고정 `dist/.gitignore`
marker를 제외하고 KODFC wheel과 sdist를 파일명 순서대로 기록합니다. 검증 시 중복·안전하지
않은 파일명, 누락·추가 파일과 바뀐 바이트를 거부합니다.

```bash
uv build --no-build-isolation --offline
uv run --frozen python scripts/release_artifacts.py checksums write --dist-dir dist
uv run --frozen python scripts/release_artifacts.py checksums verify --dist-dir dist
uv run --frozen python scripts/release_artifacts.py wheel inspect --dist-dir dist
uv run --frozen python scripts/release_artifacts.py sdist inspect --dist-dir dist
uv run --frozen kodfc evidence release --repository-root .
```

archive 검사는 wheel `METADATA`와 sdist `PKG-INFO`의 package name·version도 파일명에 묶습니다.
checksum은 아티팩트 무결성을 확인하지만 배포자 신원이나 빌드 재현성을 증명하지 않습니다.
실제 게시물을 다시 받은 뒤에는 tag에서 분기한 게시 후 증거 commit에서
`kodfc evidence release --repository-root . --strict-publication`을 실행합니다. 이 commit은
고정 program evidence 세 경로만 tag 이후 변경할 수 있으며, 검증기는 sdist source byte도 tag
Git tree와 대조합니다.
현재 release·maintenance·security owner, 공식 배포 URL과 비공개 보안 채널은 미지정이며
게시된 `v0.1.0` 릴리스를 주장하지 않습니다. 배포 전에는
[릴리스 체크리스트](docs/release-checklist.md),
[알려진 제한 사항](docs/known-limitations.md)과
[유지보수·보안 정책](docs/maintenance-security-policy.md)을 확인하세요.

## 메타데이터 수집과 로컬 프로파일링

수집기는 외부 사이트에 직접 접속하지 않습니다. 범용 경로는 사용자가 확보한 로컬
JSON·CSV 파일과 명시적인 YAML mapping으로 결정적인 ID와 v0.1 카탈로그 항목을 만듭니다.

```bash
uv run kodfc catalog collect examples/collectors/metadata.example.json \
  --config examples/collectors/mapping.example.yaml \
  --collected-at 2026-07-30
```

AIHub 고정 snapshot v0.1 형식은 별도 mapping 없이 전용 adapter로 읽습니다. 예제는 실제
AIHub 데이터셋이 아닌 합성 메타데이터이며 네트워크·로그인·API 키·다운로드를 사용하지
않습니다.

```bash
uv run kodfc catalog collect-aihub examples/collectors/aihub-metadata.example.json \
  --format json \
  --collected-at 2026-07-31
```

공식 제공처 형식 경로는 NIA가 공공데이터포털에 공개한 여섯 열 CSV를 읽습니다. 저장소의
예제는 공식 행을 복제하지 않고 같은 헤더만 사용한 완전 합성 메타데이터입니다. 출력은
항상 `draft`이고 개별 데이터셋의 접근·이용 조건을 추론하지 않습니다.

```bash
uv run kodfc catalog collect-nia-aihub \
  examples/collectors/nia-aihub-catalog.example.csv \
  --collected-at 2026-08-01
```

프로파일러는 `--allowed-root` 안의 지원 파일만 안전한 스냅샷으로 읽습니다. 원본
레코드는 보고서에 포함하지 않으며 라벨 값과 열 이름은 기본적으로 SHA-256 식별자로
대체합니다. 분석 입력과 분석 디렉터리 내부에는 보고서를 쓸 수 없고 기존 출력도
덮어쓰지 않습니다. 새 보고서는 Python·플랫폼 실행 환경을 자동으로 기록하며, 저장소에
기여할 때는 `--dataset-id`로 카탈로그 항목을 연결합니다.

```bash
uv run kodfc profile sample.csv \
  --allowed-root examples/profiling \
  --dataset-id <dataset-id> \
  --output-format json \
  --output /tmp/kodfc-profile.json
```

설정 형식과 안전 경계는 [수집 가이드](docs/collection-guide.md)와
[프로파일링 가이드](docs/profiling-guide.md)를 참고하세요. 처음부터 연결된
합성 예제를 실행하려면
[collect → validate → profile → card 클린룸 튜토리얼](docs/end-to-end-tutorial.md)을
따르세요.

## 데이터 이용 원칙

KODFC 저장소에는 데이터셋의 메타데이터, 공개 문서에 근거한 평가 카드, 분석 코드와
재현 절차만 포함합니다. 원본 데이터, 승인받은 샘플, 개인정보 또는 이용 조건상
재배포할 수 없는 파생 데이터는 포함하지 않습니다. 자세한 내용은
[데이터 이용 정책](docs/data-usage-policy.md)을 참고하세요.

## 기여하기

새 데이터셋 등록, 카드 작성, 출처 확인, 스키마 개선, 프로파일러 개발, PyTorch 예제와
문서 개선을 환영합니다. 시작하기 전에 [CONTRIBUTING.md](CONTRIBUTING.md)와
[행동강령](CODE_OF_CONDUCT.md)을 확인해 주세요.
민감한 보안 정보는 공개 이슈에 게시하지 말고, 현재 연락 채널 상태는
[SECURITY.md](SECURITY.md)를 확인해 주세요.

## MCP 읽기 전용 실험판

MCP 서버는 저장소 위치를 암묵적으로 추측하지 않습니다. `catalog/`와 `cards/`가 있는
저장소 경로를 명시해야 하며, 호스트 설정에서는 절대경로 사용을 권장합니다.

```bash
uv run kodfc mcp serve --repository-root /absolute/path/to/KoDFC
```

또는 전용 진입점을 사용할 수 있습니다.

```bash
uv run kodfc-mcp --repository-root /absolute/path/to/KoDFC
```

제공하는 MCP 도구는 `search_datasets`, `get_dataset`, `get_fitness_card`,
`get_catalog_status`, `get_schema`, `get_taxonomy`입니다. 여기서 카드는 편집·출판 완료를
뜻하는 것이 아니라 스키마·연결 무결성 검사를 통과한 문서입니다. 서버는 원본 데이터나 카드에
기록된 artifact를 열지 않고, 외부 URL을 요청하지 않으며, 카탈로그에 안전하게 연결된
카드만 읽습니다. `get_schema`는 카탈로그·카드·프로파일 리포트·PyTorch run report·acceptance·
program evidence 스키마를 조회할 수 있지만, MCP에서 로컬 프로파일러나 evidence status를
실행하지는 않습니다.
설정 예시와 보안 경계는
[MCP 실험판 문서](docs/mcp-preview.md)를 참고하세요.

## 로드맵

지원기간의 `v0.1.0`은 공식 출처 카탈로그, 사람이 검토한 Fitness Card, JSONL·CSV·TSV·TXT
로컬 프로파일링, CPU PyTorch 로딩 예제와 커뮤니티 기여 체계에 집중합니다. 제공처별
수집은 사용자가 확보한 공식 메타데이터 파일을 읽는 오프라인 adapter로 한정합니다.
이미지·오디오·비디오 프로파일링, GPU 작업, 라이브 수집, 운영형 MCP, 추천·비교와 LLM
연동은 `v0.2` 이후 마일스톤입니다.
세부 일정은 [개발 로드맵](docs/roadmap.md)에, 최신 근거 기반 진행 상태는
[로드맵 구현 상태](docs/roadmap-status.md)에 정리되어 있습니다.
기계 판독 가능한 gate 교차 검증 규칙은
[로드맵 gate readiness](docs/roadmap-readiness.md)에 정리되어 있습니다.

## 라이선스

코드는 [Apache License 2.0](LICENSE)으로 배포합니다. 데이터셋 메타데이터와 평가 문서에
적용되는 원출처의 이용 조건은 별도로 확인해야 하며, KODFC의 코드 라이선스가 원본
데이터의 이용 권한을 부여하지 않습니다.
