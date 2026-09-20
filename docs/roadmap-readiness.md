# 로드맵 gate readiness

`kodfc evidence readiness --repository-root .`는 월별 manifest의 자체 선언 수량만으로 gate를
수락하지 않습니다. 현재 저장소의 `repository audit`, 실행 증거 교집합, adapter·외부 사용자
ledger, 고정 원격 CI matrix와 release publication ledger를 다시 검증해 같은 ID·commit·지문을
교차 확인합니다. 증거를 생성하거나 외부 URL을 요청하지 않는 읽기 전용 명령입니다.

```bash
uv run kodfc evidence remote-ci --repository-root .
uv run kodfc evidence readiness --repository-root . --month 2026-07
uv run kodfc evidence readiness --repository-root .
```

고정 evidence 파일이 없으면 해당 validator는 유효한 0건을 반환합니다. `remote-ci`는 파일
부재만으로 오류 종료하지 않지만, `readiness`는 최종 목표나 선행 gate가 하나라도 부족하면
종료 코드 1을 반환합니다. 현재 저장소에는 실제 원격 matrix·월별 승인·release publication이
없으므로 readiness는 `false`입니다. 로컬 테스트 결과나 이 문서의 예시를 실제 증거로 만들지
않습니다.

`--month 2026-07`처럼 월을 지정하면 JSON 전체 판정에 `requested_gate`와
`requested_gate_ready`를 추가하고, 그 월 gate의 준비 여부를 종료 코드로 반환합니다. 옵션을
생략하면 11월 최종 목표 전체를 종료 코드로 판정하는 기존 동작을 유지합니다. CI는
`monthly-gates.jsonl`이 생긴 PR부터 7월 월별 판정을 실행하고 Git ancestry 검사용 전체 history를
checkout합니다. readiness는 증명 commit 시점의 판정이므로, CI는 해당 변경이
`monthly-gates.jsonl`을 고친 경우에만 판정 실패를 CI 실패로 취급합니다. 그 뒤의 일반 commit에서는
최신 manifest의 audit 지문과 source 상태가 달라지는 것이 정상이어서 결과만 기록합니다.

## 원격 CI matrix

원격 CI 증거는 `evidence/program/remote-ci-matrix.json` 한 곳만 읽으며
`remote-ci-matrix-record` 스키마를 사용합니다. 다음 조건을 모두 만족해야 1건입니다.

- 정확히 Linux/macOS × CPython 3.12/3.13 네 조합입니다.
- 최상위와 네 cell의 40자리 소문자 commit SHA가 모두 같습니다.
- 각 cell은 `passed`, exit code 0인 다섯 canonical 명령을 모두 가집니다.
  - `uv run ruff check .`
  - `uv run ruff format --check .`
  - `uv run mypy`
  - `uv run pytest --cov=kodfc --cov-branch --cov-report=term-missing --cov-fail-under=80`
  - `uv lock --check`
- 각 조합은 서로 다른 개별 CI job URL을 사용하고 모든 check가 그 job URL을 참조합니다.
- repository, CI job과 PR은 같은 프로젝트의 query 없는 HTTPS URL입니다.
- `example.com`, `.test`, localhost, 비공개 IP와 `owner/project` 같은 예약·예시 주소는
  거부합니다.
- 자동화 식별자가 아니며 서로 다른 사람 reviewer와 owner, 실행 이후의 검토 시각과 PR이
  있습니다.

URL 형식과 프로젝트 일치는 로컬에서 검사하지만 URL을 열어 run 상태나 신원을 네트워크로
인증하지 않습니다. 실제 PR reviewer가 원격 run과 사람 승인을 마지막으로 확인해야 합니다.
테스트 fixture의 URL은 validator 회귀 검사용 합성 선언이며 program evidence가 아닙니다.

## 월별 manifest 교차 검증

`monthly-gate-manifest`에는 다음 선택 필드가 추가되었습니다.

- `repository_audit_sha256`: 같은 대상 상태에서 생성한 canonical `repository audit` JSON 지문
- `accepted_ids`: catalog, card, 실제 profile, CPU PyTorch, adapter, 외부 session, 대용량
  profile의 인정 ID snapshot
- `accepted_counts.large_profiles`: 대용량 실행 교집합의 누적 수량

기존 manifest의 수량·ID 의미는 유지되지만, 현재 스키마는 MCP owner와 command `check_id`를
추가로 요구합니다. readiness에는 위 snapshot과 audit 지문도 반드시 필요합니다. 각
`accepted_counts`는 대응하는 ID 배열 길이와 같아야 합니다. 과거 월 ID는 현재
검증된 ID의 부분집합이어야 하고, 최신 월은 현재 audit·실행·program ledger의 ID와 정확히
같아야 합니다. 따라서 수량만 올리거나 ID를 바꾼 선언은 gate를 통과하지 못합니다.

최신 manifest의 audit SHA-256은 현재 `repository audit`의 결정적 JSON과 같아야 합니다.
최신 manifest와 원격 matrix의 commit SHA도 같아야 하며, 11월 gate에서는 같은 commit의
검증된 `v0.1.0` release publication이 추가로 필요합니다. readiness는 원격 matrix를 한 번만 읽어
release 검증과 gate 판정에 같은 snapshot을 씁니다.

manifest는 대상 commit을 자기 자신 안에 넣을 수 없으므로 대상 source commit 뒤의 별도 증거
commit에 기록합니다. readiness는 대상 commit이 로컬에 실제로 존재하고 현재 HEAD의 조상이며,
그 사이 변경이 고정 `evidence/program/` attestation 경로뿐인지 확인합니다. monthly gate 파일은
실제로 commit되어 있어야 하고 worktree는 깨끗해야 합니다. 존재하지 않는 SHA, 대상 이후의
코드·문서 변경 또는 미커밋 증거가 있으면 `latest_source_state_matches`가 false입니다.

각 월의 canonical check ID가 모두 성공하고, 모든 manifest command가 통과하며, 사람 MCP owner가
있어야 합니다. CI·review URL은 remote matrix와 같은 repository여야 하고 11월 release URL도
같은 repository의 tag release여야 합니다.

CPU PyTorch ID는 repository audit가 노출한 dataset별 source commit과 repository URL이
검증된 원격 matrix 및 최신 manifest의 commit·repository와 모두 같을 때만 월별 gate 입력으로
인정합니다. 아홉 최종 목표의 CPU 2건은 이 교집합에 더해 최신 manifest가 11월 최종
snapshot일 때만 인정합니다.

월별 누적 최소값은 로드맵과 동일합니다.

| gate | catalog | card | 실제 profile | CPU 예제 | adapter | 외부 session | 대용량 profile |
|---|---:|---:|---:|---:|---:|---:|---:|
| 7월 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 8월 | 30 | 5 | 0 | 0 | 1 | 0 | 0 |
| 9월 | 75 | 10 | 2 | 1 | 1 | 0 | 0 |
| 10월 | 90 | 12 | 3 | 2 | 1 | 1 | 1 |
| 11월 | 100 | 12 published | 3 published 교집합 | 2 | 1 | 2 | 1 |

한 월이 준비되지 않으면 이후 모든 gate의 `prerequisite_gates_ready`가 `false`입니다. 최종
보고서는 catalog 100, published card 12, 실제 profile 교집합 3, CPU 실행 교집합 2, adapter
승인 1, 외부 session 2, 대용량 profile 1, 원격 matrix 1, release record 1의 아홉 목표를 각각
출처·인정 ID·남은 수량과 함께 표시합니다. 단일 종합 품질 점수나 데이터셋 순위는 만들지
않습니다.

## 안전 경계

원격 matrix는 2 MiB 이하의 UTF-8 단일 JSON이어야 합니다. 저장소 루트부터 고정 경로를
descriptor 기반 no-follow 방식으로 열고 symlink, hardlink, FIFO, 다른 특수 파일, 중복 JSON 키,
비표준 `NaN`/`Infinity`, 32단계를 넘는 문서와 읽는 중 교체된 snapshot을 거부합니다. 출력에는
파일 내용, 절대경로, URL query 값이 포함되지 않습니다.
