# 변경 기록

이 프로젝트는 [Semantic Versioning](https://semver.org/)을 따릅니다.

## 0.1.0 - 개발 중

- KODFC 저장소와 Python 패키지 기본 구조
- 메타데이터 카탈로그 JSON Schema v0.1
- Dataset Fitness Card JSON Schema v0.1
- 로컬 프로파일 집계 보고서 JSON Schema v0.1
- 카탈로그·카드 검증, 카탈로그 검색과 카드 초안 CLI
- argparse 사용법 오류의 한국어 출력과 잘못 입력한 값·절대경로 비노출
- JSON·CSV 메타데이터 수집·정규화 프레임워크와 CLI
- 저장된 JSON·CSV만 처리하는 AIHub 고정 snapshot offline adapter와 전용 CLI
- NIA 공공데이터포털의 공식 AIHub 데이터셋 정보 6열 CSV를 읽는 고정 형식 offline adapter
- 자동 수집 결과를 사람 검토 전 `draft`로 유지하고 `last_verified_at`을 비워 두는 안전한 기본값
- 확인하지 못한 공개 샘플 여부를 `null`로 보존하고 샘플 URL과 제공 여부를 교차 검증
- JSONL·CSV·TSV·TXT 로컬 프로파일러와 JSON·YAML·Markdown 출력
- 프로파일 보고서의 결정적 실행 환경 스냅샷과 선택적 카탈로그 `dataset_id` 연결
- 새 증거 필드가 없는 초기 v0.1 프로파일 보고서의 스키마 호환성 유지
- 단일 안전 스냅샷 기반 프로파일링, 열 이름 기본 비공개 처리와 교차 필드 무결성 검증
- 카탈로그 공개 URL의 인증정보 차단과 경로 경합에 안전한 원자적 출력
- 분석 원본·분석 디렉터리 보호 및 기존 프로파일 보고서 no-clobber 출력
- 중복 ID, 안전한 카드 경로와 근거 참조 의미 검증
- 카탈로그에 연결되지 않은 Fitness Card 탐지와 카드 초안 연결 안내
- 입력 크기·문서 깊이 제한, 중복 키·YAML alias 거부
- 카탈로그 메타데이터와 카드의 디렉터리 이탈·심볼릭 링크 방어
- 읽기 전용 `DatasetCatalogService`와 저장소 통합 CLI
- 구조 상태와 공개 목표 인정·제외 ID 및 사유를 분리하는 보수적 `repository audit`
- 고정 `acceptance/records.jsonl`의 사람 검토·owner 승인 선언을 실제 카탈로그·카드 값과 대조하는 acceptance audit
- 고정 program evidence JSONL의 공식 adapter 승인·외부 사용자 session·월별 gate를 검증하는
  `kodfc evidence status`와 세 versioned JSON Schema
- program evidence의 artifact SHA-256·사람 identity·인증 query·누적 수량 교차 검증과
  symlink·FIFO·oversize·중복 키·깊이·rename 경합 방어
- 게시 릴리스 tag·commit·HTTPS URL·remote matrix·wheel/sdist/SHA256SUMS·재다운로드 checksum·
  독립 사람 승인을 한 record로 묶고 실제 로컬 Git·artifact 상태와 대조하는 release evidence
- release ledger 구조 검증과 실제 게시 snapshot 검증을 분리하고, 정확한 `v0.1.0`만 목표 수량으로
  인정하는 `kodfc evidence release --strict-publication` 및 전용 수동 workflow
- release ledger의 sdist hash 순환 참조를 제거하는 tag→게시 후 증거 commit 2단계 절차와,
  tag 이후 고정 evidence 경로·clean worktree·sdist/tag source byte를 강제하는 strict 검증
- wheel·sdist를 전체 메모리에 올리지 않고 같은 descriptor에서 hash·크기·archive 구조와
  `METADATA`/`PKG-INFO`의 package name·version을 함께 검사하는 공용 package core
- release ledger·matrix·artifact의 symlink·FIFO·hardlink·oversize·unsafe path·중복/대소문자
  키와 filename 충돌 방어, 실제 record가 없을 때 명시적인 0건·미준비 보고
- 정확한 Linux/macOS x Python 3.12/3.13 원격 CI job·동일 commit·사람 승인을 검증하는
  고정 matrix schema와 validator
- monthly manifest의 선택적 audit 지문·인정 ID snapshot을 실제 repository/execution/program
  증거와 대조하는 누적 최소치·선행 gate·최종 release readiness
- 월별 canonical gate check ID·명령 성공, MCP owner, 동일 repository CI/review URL과 깨끗한
  게시 후 증거 commit을 readiness에 결속하는 gate 계약 강화
- 7월 canonical torch-free 명령의 shell quote 수정, 새 wheel 프로파일러 smoke와 CI 명령
  일치 회귀 검사, `evidence readiness --month 2026-07` 월별 종료 코드
- profile 보고서의 안전 경로·크기·schema·dataset·실행환경·fingerprint 중복과 공개 해시 모드 audit
- 카드 반환 전 local profile·PyTorch 저장소 상대경로 의미 검증과 계획 artifact 존재 검사
- 외부 profile report에 생성기와 동일한 집계·샘플링·중복 및 선언 실행 한도 교차 불변식 적용
- PyTorch artifact의 비차단 경로·kind별 suffix·일반 파일 검증 및 CPU 실행 `not_verifiable` 분리
- 동일 입력 profile 2회 실행의 명령·환경·fingerprint·보고서/집계 SHA-256 재현성 audit
- profile 실행 명령의 단일 canonical 생성, 두 보고서의 서로 다른 inode·동일 실행 context와
  카드 evidence 2건 연결 검증
- 모든 profile run의 구조화된 자원 사용량과 1 GiB/100만 레코드 규모·1시간/8 GiB 상한을
  검증하는 별도 `large_profile_execution` 목표 1건 교집합
- 원본·절대경로·hostname·환경 변수·stdout을 금지하는 `pytorch-run-report` 스키마와 validator
- 합성 fixture와 승인 데이터 CPU 실행, 현재 카드·source digest, 사람 owner·PR·CI를 대조하는 실행 acceptance
- 승인 authority·입력 fingerprint·실제 PR/CI URL·40자 commit SHA·카드 실행환경·label mapping을
  끝까지 연결하는 PyTorch 실행 증거 검증
- PyTorch CPU 실행 증거를 CPython 3.12.x로 제한하고 실제 관측 batch 차원과 label별 output
  tensor 참조·dtype·공개 관측값 계약을 교차 검증
- 공개 profile 3건과 CPU PyTorch 예제 2건 목표의 증거 교집합을 직접 출력하는 repository audit
- MCP Python SDK v2 기반 로컬 stdio 읽기 전용 실험판
- MCP 인메모리 프로토콜 및 실제 stdio 프로세스 테스트
- 설치된 wheel의 `kodfc-mcp` 진입점을 실제 stdio client로 왕복하는 CI smoke 검사
- CI OS·Python 매트릭스에서 acceptance ledger와 repository audit 무결성 필수 검사
- 코어 설치와 분리된 PyTorch 2.x 선택 의존성 및 Ubuntu·Python 3.12 CPU 예제 CI
- AIHub 569·71565 공개 구조를 축약한 합성 fixture, 분리된 CPU `Dataset`·`DataLoader`,
  실제 데이터 검증과 구분되는 Fitness Card `planned` artifact 연결
- AIHub 71565 계획 loader에 구현되지 않은 retrieval output을 지원 task 계약에서 제외
- AIHub 공식 메타데이터 3건과 문서 기반 Fitness Card 초안 2건
- `reports/`의 비데이터 placeholder 구조와 sdist 포함 정책
- wheel·sdist를 모두 포함하는 결정적 `SHA256SUMS` 생성과 엄격 검증 스크립트
- 중복·경로 이탈·링크·변조를 거부하는 wheel·sdist 내용 검사와 sdist 안전 추출
- 물리 아카이브 512 MiB 상한, casefold 경로 충돌 거부와 고정 안전 추출 권한
- 배포 snapshot에서 repository status·acceptance audit·program evidence status를
  재실행하는 CI gate
- 실제 owner·URL·tag를 미지정으로 유지하는 릴리스·제한·유지보수·보안 정책 골격
- 수집 초안에 카드 경로를 no-clobber로 연결하고 공개용 profile report를
  `draft` Fitness Card에 보수적으로 연결하는 CLI
- 합성 input으로 collect → validate → profile → card 연결을 실행하는
  clean-room 튜토리얼과 완전 workflow·artifact SHA를 요구하는 외부 session 검증
- 테스트, 문서, GitHub 기여 템플릿
- `v0.1` 지원 범위, 월별 acceptance gate와 `v0.2` 이후 범위 명확화
