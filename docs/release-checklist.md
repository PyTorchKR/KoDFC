# KODFC 릴리스 체크리스트

이 문서는 배포 후보를 검증하는 절차입니다. 체크리스트가 존재하거나 로컬 명령이
통과했다는 사실만으로 릴리스가 완료되지는 않습니다.

2026-10-14 로컬 workflow가 추가되었습니다. 패키지 검사는 입력·CPU 계약 스키마,
실행 서비스와 사용 문서도 요구합니다. 대량 수집 작업의 로컬 이력인 `reports/inventory/`는
sdist에서 제외합니다. 해당 경로 및 `data/`를 가리키는 과거 조사 문서의 링크는 로컬
작업 기록이며 wheel·sdist에 데이터 목록 전체가 포함된다는 뜻이 아닙니다.

## 현재 차단 상태

`v0.1.0`은 아직 개발 중이며 다음 운영 정보가 지정·검증되지 않았습니다.

- release owner와 최종 승인자
- maintenance owner와 security owner
- 공식 저장소, 패키지 배포, 릴리스 페이지 URL
- 비공개 보안 연락 채널
- tag 서명 주체와 key 관리 절차

위 항목과 로드맵 acceptance gate가 충족되기 전에는 tag 생성, 패키지 업로드 또는
“릴리스 완료” 상태를 기록하지 않습니다. 최신 구현·acceptance 수량은
[로드맵 구현 상태](roadmap-status.md)에서 별도로 확인합니다.

## 1. 릴리스 후보 고정

- [ ] release·maintenance·security 책임자와 승인 기록이 지정되었습니다.
- [ ] 공식 저장소와 배포 대상 URL을 사람이 확인했습니다.
- [ ] 릴리스 후보 commit SHA를 기록했고 검증 중 코드를 변경하지 않았습니다.
- [ ] 로드맵의 catalog, Fitness Card, 실제 profile, CPU PyTorch, 외부 검증 gate가
      acceptance audit 근거와 일치합니다.
- [ ] `CHANGELOG.md`가 후보 commit의 실제 변경만 설명합니다.
- [ ] 제한 데이터, 승인 샘플, 개인정보, secret와 재배포 불가 파생물이 없습니다.

## 2. 같은 commit에서 품질 gate 실행

Python 3.12 이상과 `uv`를 사용해 다음을 실행합니다.

```bash
uv lock --check
uv sync --all-groups --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov=kodfc --cov-branch --cov-report=term-missing --cov-fail-under=80
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .
uv run kodfc evidence status --repository-root .
```

- [ ] Linux·macOS, CPython 3.12·3.13 원격 CI 결과를 후보 commit에서 확인했습니다.
- [ ] PyTorch 선택 의존성 job이 CPU에서 통과했으며 기본 설치에는 `torch`가 없습니다.
- [ ] 로컬 결과를 원격 CI 결과로 표현하지 않았습니다.

## 3. 깨끗한 배포 디렉터리에서 빌드

기존 파일이 없는 새 worktree 또는 새 작업 디렉터리를 사용합니다. checksum 도구는
`dist/`에 KODFC wheel, KODFC sdist, `SHA256SUMS`와 `uv build`가 만드는 정확히 한 바이트
`*` 내용의 `.gitignore` 외의 파일이 있으면 실패합니다. `.gitignore` 내용이 다르거나
링크이면 역시 실패합니다.

```bash
uv build --no-build-isolation --offline
uv run --frozen python scripts/release_artifacts.py checksums write --dist-dir dist
uv run --frozen python scripts/release_artifacts.py checksums verify --dist-dir dist
uv run --frozen python scripts/release_artifacts.py wheel inspect --dist-dir dist
```

`SHA256SUMS`는 파일명 오름차순, 소문자 SHA-256과 두 칸 구분자로 기록됩니다. checksum
파일 자체는 목록에서 제외합니다. 이 파일은 전송 중 변조 여부를 확인하지만 서명이나
배포 주체의 신원을 증명하지 않습니다.

## 4. sdist를 안전하게 검사하고 저장소 검증 재실행

검사기는 절대경로, `..`, 중복·casefold 충돌 경로, 링크·장치 멤버, 과도한 멤버 크기와
512 MiB를 넘는 물리 아카이브를 거부한 뒤 새 디렉터리에 일반 파일만 추출합니다. archive의
권한은 적용하지 않고 디렉터리 `0755`, 파일 `0644`로 고정합니다. `reports/README.md`,
program·execution evidence 파일, schema, examples, scripts, cards, catalog와 acceptance
ledger가 sdist에 있어야 합니다.

```bash
SDIST_ROOT="$(uv run --frozen python scripts/release_artifacts.py sdist inspect \
  --dist-dir dist --extract-to .sdist-inspect)"
uv run --frozen kodfc repository status --repository-root "$SDIST_ROOT"
uv run --frozen kodfc repository audit --repository-root "$SDIST_ROOT"
uv run --frozen kodfc evidence status --repository-root "$SDIST_ROOT"
uv run --frozen python scripts/release_artifacts.py checksums verify --dist-dir dist
```

- [ ] 추출된 snapshot의 구조 검사, acceptance audit와 program evidence 상태 검사가 모두
      통과했습니다.
- [ ] 실제 profile 또는 실행 evidence가 없다면 빈 placeholder를 완료 증거로 세지 않았습니다.

## 5. 기본 wheel 격리 smoke test

새 가상환경에 wheel만 설치해 CLI, schema와 실제 stdio MCP 왕복을 검사합니다. 기본 wheel에
PyTorch가 설치되지 않았음을 별도로 확인합니다. 정확한 명령은 CI workflow의
`설치본 CLI·MCP smoke test` 단계를 기준으로 합니다.

- [ ] 설치 대상 wheel의 SHA-256이 `SHA256SUMS`와 일치합니다.
- [ ] `kodfc --version`, `kodfc schema list`, `kodfc-mcp --help`가 동작합니다.
- [ ] 실제 stdio smoke test에서 문서화된 읽기 전용 도구 여섯 개만 노출됩니다.

## 6. 승인 후 배포와 사후 확인

다음 단계는 책임자, 공식 URL, 인증정보와 서명 정책이 지정된 뒤에만 구체화하고
실행합니다.

- [ ] release owner가 후보 commit, 원격 CI와 acceptance 증거를 최종 승인했습니다.
- [ ] 승인된 주체가 tag와 배포 아티팩트에 연결되는 provenance를 남겼습니다.
- [ ] wheel, sdist, `SHA256SUMS`, 변경 기록을 같은 릴리스에 게시했습니다.
- [ ] 게시물을 다시 내려받아 checksum과 wheel·sdist 내용을 재검사했습니다.
- [ ] tag에서 직접 분기한 게시 후 증거 branch에 실제 remote matrix, monthly gate와 release
      record만 commit했으며 코드·문서·schema는 tag와 같습니다.
- [ ] 재다운로드한 세 파일을 `dist/`에 둔 깨끗한 게시 후 증거 commit에서
      `kodfc evidence release --repository-root . --strict-publication`이 통과했습니다.
- [ ] 추출한 게시 sdist에서 `repository status`, `repository audit`, `evidence status`를
      다시 실행해 catalog·card·profile 연결을 확인했습니다.
- [ ] 설치 문서와 known limitations가 실제 게시 상태와 일치합니다.
- [ ] 실패 시 새 버전으로 수정하며 게시된 파일을 같은 이름으로 조용히 교체하지 않습니다.

현재는 이 섹션의 owner, URL, tag, 게시 성공을 주장할 근거가 없으므로 모두 미완료입니다.
