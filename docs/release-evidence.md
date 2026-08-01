# 게시 릴리스 증거

`kodfc evidence status --repository-root .`와 `kodfc evidence release --repository-root .`는
`evidence/program/release-publications.jsonl`의 각 행을
`release-publication-record` 스키마와 고정 원격 matrix에 대조합니다. 일반 소스 checkout과
추출한 sdist에서는 이 구조 검증만으로 종료 코드 0을 반환할 수 있지만 게시 릴리스 수량은
늘지 않습니다. 파일이 없으면 유효한 0건이며 `release_ready`는 `false`입니다.

실제 게시 확인은 release 페이지에서 다시 받은 세 파일을 `dist/`에 놓고 **tag에서 직접 분기한
게시 후 증거 commit**에서 다음 strict 명령으로 수행합니다. tag·remote·재다운로드 파일 또는
증거 commit의 불변 조건 중 하나라도 없거나 다르면 실패합니다.

```bash
uv run kodfc evidence release --repository-root . --strict-publication
```

## 한 레코드가 묶는 근거

한 행은 다음 정보를 모두 포함합니다.

- SemVer tag와 40자리 소문자 commit SHA. 로드맵 완료 수량에는 정확한 `v0.1.0`만 포함
- credential, query, fragment, 예시·예약 주소가 없는 HTTPS repository·tag·release URL
- `evidence/program/remote-ci-matrix.json`의 고정 경로, 파일 SHA-256과 같은 commit SHA
- `dist/` 아래 wheel, sdist, `SHA256SUMS` 각각의 정확한 filename·SHA-256·byte 크기
- 게시 시각과 게시물을 다시 내려받아 검증한 시각·세 artifact의 재검증 결과
- 자동화 identity가 아닌 release owner와 그 owner와 다른 reviewer, 승인 시각과 공개 PR/MR URL

현재 배포 이름은 tag와 정확히 연결합니다. 예를 들어 `v0.1.0`은
`kodfc-0.1.0-py3-none-any.whl`, `kodfc-0.1.0.tar.gz`, `SHA256SUMS` 세 파일을 요구합니다.
`SHA256SUMS` 자체의 SHA-256과 크기도 record에 기록하며, 파일 내용은 wheel과 sdist의 lowercase
SHA-256 두 행만 포함해야 합니다.

`redownload_verification.artifacts`는 최초 게시한 `artifacts`의 filename·SHA-256·크기와 정확히
같아야 합니다. 운영자는 release 페이지에서 세 파일을 새 작업 디렉터리로 다시 내려받아 계산한
값만 기록하고, 검증할 저장소의 `dist/`에도 바로 그 byte를 놓아야 합니다. 빌드 직후의 파일을
다시 내려받은 파일처럼 선언해서는 안 됩니다.

## 구조 검증과 로컬 게시 실재 대조

validator는 network 요청이나 release 생성을 수행하지 않습니다. 구조 단계는 공용
`remote-ci-matrix-record` validator 전체를 그대로 실행해 schema, canonical 명령, 개별 CI job URL,
사람 reviewer·owner와 네 cell을 검증합니다. 그 validator가 인정한 고정 파일 SHA-256, commit,
repository가 release record와 모두 같아야 합니다. 일부 필드만 다시 해석하는 축약 검사는
사용하지 않습니다.

로컬 게시 실재를 확인할 수 있는 환경에서는 다음 조건도 모두 확인합니다.

1. `git rev-parse refs/tags/<tag>^{commit}` 결과가 record의 commit SHA와 같습니다.
2. 현재 HEAD는 tag commit의 후손이면서 tag 자체와 달라야 합니다. tag 이후 변경은
   `remote-ci-matrix.json`, `monthly-gates.jsonl`, `release-publications.jsonl` 세 고정 경로만
   허용하고, release ledger가 실제 commit되어야 하며 worktree는 깨끗해야 합니다.
3. 적어도 한 로컬 Git remote URL이 record의 HTTPS repository URL과 같습니다. 끝의 `.git`과
   `/` 차이만 정규화합니다.
4. 세 `dist/` 파일이 실제 일반 파일이고 현재 byte 크기·SHA-256이 최초 게시 및 재다운로드
   기록과 같습니다.
5. wheel과 sdist가 실제 archive이고 필수 파일을 포함하며 wheel `METADATA`와 sdist `PKG-INFO`의
   `Name: kodfc`, `Version`이 tag와 같습니다.
6. sdist의 배포 범위·각 source byte가 tag Git tree와 정확히 같고, 추출 snapshot의 repository
   status·acceptance·card/profile audit가 유효합니다.

## 왜 게시 후 증거 commit이 필요한가

`release-publications.jsonl`은 게시된 sdist의 SHA-256과 `SHA256SUMS` 자체의 SHA-256을
기록합니다. 이 ledger를 tag의 sdist 안에 넣으면 ledger 변경이 sdist hash를 바꾸고, 바뀐 hash를
다시 ledger에 써야 하는 순환 참조가 생깁니다. 따라서 tag는 빌드·게시 대상 source만 고정하고,
원격 CI와 게시물 재다운로드가 끝난 뒤 tag에서 새 증거 commit을 만듭니다. 게시 sdist에 release
ledger 경로가 들어 있으면 내용이 비어 있어도 strict 검증은 실패합니다.

증거 branch에는 위 세 고정 경로 외의 코드·문서·schema 변경을 섞지 않습니다. 수정이 필요하면
게시 파일을 교체하지 말고 새 release candidate와 새 버전을 만듭니다.

`dist/`, Git metadata 또는 tag가 전혀 없는 정상 source/sdist 환경에서는 구조 오류로 만들지 않고
`publication_verification_status: not_verifiable`, `accepted_count: 0`으로 보고합니다. 일부 dist만
있거나 archive·hash·remote가 틀린 경우에는 `failed`입니다. 일반 `evidence status`는 구조 오류에
대해 실패하고, strict 명령은 `not_verifiable`과 `failed`에도 실패합니다.

이 검사는 tag와 remote가 로컬 Git에 구성됐고 재다운로드한 파일이 실제로 존재한다는 것까지만
증명합니다. URL의 원격 게시물, CI 실행 주체와 사람 신원은 network로 인증하지 않습니다. 독립
reviewer는 PR에서 tag·release 페이지, CI run과 재다운로드 절차를 직접 확인해야 합니다.

## 안전 경계

- CLI는 repository root만 받고 ledger, matrix 또는 artifact 임의 경로를 받지 않습니다.
- ledger는 2 MiB·100행, matrix는 2 MiB, wheel·sdist는 각 512 MiB,
  `SHA256SUMS`는 64 KiB로 제한합니다.
- 고정 파일은 descriptor 기반 no-follow 방식으로 읽고 symlink, FIFO, 비일반 파일, hardlink와
  읽는 중 inode·크기·시각 변경을 거부합니다.
- wheel·sdist의 SHA-256·크기와 archive 구조는 같은 열린 descriptor에서 streaming 방식으로
  검증합니다. 전체 archive를 메모리에 올리거나 hash snapshot과 구조 snapshot을 따로 열지 않습니다.
- 저장소 상대경로의 절대경로, `..`, 역슬래시와 제어문자를 거부합니다.
- JSON의 같은 키 중복과 대소문자만 다른 키 충돌, 32단계를 넘는 중첩을 거부합니다.
- artifact와 checksum filename은 대소문자를 무시해도 고유해야 합니다.
- URL은 HTTPS만 허용하며 userinfo, credential성 query, 모든 query·fragment, localhost,
  example·test·invalid 예약 host와 문서용 placeholder 경로를 거부합니다.
- Git 검사는 prompt와 optional lock 없이 읽기 전용 명령만 실행하고 출력 크기·시간을 제한합니다.

실제 tag, remote matrix, 게시 artifact와 사람 승인 전에는 ledger를 만들지 않습니다. schema 예시나
합성 파일을 실제 게시 근거로 커밋하지 않습니다.

`.github/workflows/release-publication-verify.yml`은 일반 PR CI와 분리된 수동 게시 검증 job입니다.
선택한 게시 후 증거 commit의 전체 Git history와 tag를 checkout하고 공개 release의 세 파일을 빈
`dist/`에 다시 받은 뒤 strict 명령을 실행합니다. 이어 sdist를 안전하게 추출해 repository status,
audit와 program evidence 구조를 다시 검사합니다. 이 저장소 변경 과정에서는 해당 다운로드나
network 검증을 실행하지 않습니다.
