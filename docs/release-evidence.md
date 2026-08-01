# 게시 릴리스 증거

`kodfc evidence status --repository-root .`는
`evidence/program/release-publications.jsonl`의 각 행을
`release-publication-record` 스키마와 로컬 저장소 상태에 대조합니다. 릴리스 URL이나 계획 문구만
기록해서는 게시 릴리스로 인정하지 않습니다. 파일이 없으면 유효한 0건이며 `release_ready`는
`false`입니다.

## 한 레코드가 묶는 근거

한 행은 다음 정보를 모두 포함합니다.

- `v0.1.0` 형태의 SemVer tag와 40자리 소문자 commit SHA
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

## 로컬 실재 대조

validator는 network 요청이나 release 생성을 수행하지 않습니다. 대신 다음 로컬 실재 조건을
모두 확인합니다.

1. `git rev-parse refs/tags/<tag>^{commit}` 결과가 record의 commit SHA와 같습니다.
2. 적어도 한 로컬 Git remote URL이 record의 HTTPS repository URL과 같습니다. 끝의 `.git`과
   `/` 차이만 정규화합니다.
3. 고정 remote matrix 파일이 존재하고 기록한 파일 SHA-256·commit·repository와 일치하며,
   Linux/macOS와 Python 3.12/3.13 네 cell이 같은 commit에서 `passed`입니다.
4. 세 `dist/` 파일이 실제 일반 파일이고 현재 byte 크기·SHA-256이 최초 게시 및 재다운로드
   기록과 같습니다.

이 검사는 tag와 remote가 로컬 Git에 구성됐고 재다운로드한 파일이 실제로 존재한다는 것까지만
증명합니다. URL의 원격 게시물, CI 실행 주체와 사람 신원은 network로 인증하지 않습니다. 독립
reviewer는 PR에서 tag·release 페이지, CI run과 재다운로드 절차를 직접 확인해야 합니다.

## 안전 경계

- CLI는 repository root만 받고 ledger, matrix 또는 artifact 임의 경로를 받지 않습니다.
- ledger는 2 MiB·100행, matrix는 2 MiB, wheel·sdist는 각 512 MiB,
  `SHA256SUMS`는 64 KiB로 제한합니다.
- 고정 파일은 descriptor 기반 no-follow 방식으로 읽고 symlink, FIFO, 비일반 파일, hardlink와
  읽는 중 inode·크기·시각 변경을 거부합니다.
- 저장소 상대경로의 절대경로, `..`, 역슬래시와 제어문자를 거부합니다.
- JSON의 같은 키 중복과 대소문자만 다른 키 충돌, 32단계를 넘는 중첩을 거부합니다.
- artifact와 checksum filename은 대소문자를 무시해도 고유해야 합니다.
- URL은 HTTPS만 허용하며 userinfo, credential성 query, 모든 query·fragment, localhost,
  example·test·invalid 예약 host와 문서용 placeholder 경로를 거부합니다.
- Git 검사는 prompt와 optional lock 없이 읽기 전용 명령만 실행하고 출력 크기·시간을 제한합니다.

실제 tag, remote matrix, 게시 artifact와 사람 승인 전에는 ledger를 만들지 않습니다. schema 예시나
합성 파일을 실제 게시 근거로 커밋하지 않습니다.
