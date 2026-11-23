# 지원 프로그램 실행 증거

`kodfc evidence status`는 로드맵의 adapter 승인, 외부 사용자 검증, 월별 gate와 게시 릴리스를
코드 존재나 계획 문구에서 추정하지 않고 고정된 저장소 증거로 확인합니다. 이 기능은 증거를
생성하거나 외부 서비스에서 가져오지 않는 읽기 전용 validator입니다.

## 고정 경로와 현재 상태

저장 위치는 다음 네 JSONL 파일로 고정됩니다.

- `evidence/program/adapter-approvals.jsonl`
- `evidence/program/external-user-sessions.jsonl`
- `evidence/program/monthly-gates.jsonl`
- `evidence/program/release-publications.jsonl`

파일이 없으면 오류가 아니라 증거 0건입니다. 현재 저장소에는 네 파일 모두 없으므로 adapter
승인 0건, 외부 사용자 session 0건, monthly gate 0건, 게시 릴리스 0건으로 보고합니다.
README나 `.gitkeep`은 레코드가 아니며 수량에 포함하지 않습니다.

```bash
uv run kodfc evidence status --repository-root .
```

명령은 네 파일별 존재 여부, 검사 행 수, 유효 레코드 수, 최신 gate 월·누적 수량, 릴리스
준비 여부, 제외 문제와 통합 `is_valid`를 JSON으로 출력합니다. 파일 한 곳에 문제가 있으면 그
파일의 모든 레코드 `accepted_count`는 0입니다.

## Adapter 승인 record

`schemas/adapter-approval-record.schema.json`의 한 레코드는 다음 근거를 모두 요구합니다.

- 안정적인 `adapter_id`와 제공처 ID·이름
- 공개 HTTP(S) 공식 source URL
- 제공처 snapshot의 정확한 이름과 날짜
- `tests/fixtures/` 아래 `.synthetic.` fixture의 상대경로와 SHA-256
- `src/kodfc/collectors/` 아래 Python 구현의 상대경로와 SHA-256
- snapshot 날짜 이후의 `verified_at`
- 자동화 식별자가 아닌 reviewer와 owner, 공개 PR URL

validator는 fixture와 구현을 no-follow 방식으로 다시 읽어 현재 SHA-256을 비교합니다. 합성
fixture를 통과한 구현은 **승인 후보**일 뿐이며 실제 사람 record가 없으면 공식 adapter 목표
수량은 계속 0입니다. 원 제공처 데이터, 제한된 sample이나 API key를 fixture로 커밋하면 안 됩니다.
`adapter_id`가 달라도 provider ID, 정규화한 공식 URL, snapshot 이름·날짜와 fixture·구현
경로·SHA가 모두 같으면 같은 승인 증거를 복제한 것으로 거부합니다. 의미 중복이 한 건이라도
있으면 해당 ledger 전체의 `accepted_count`는 0입니다.

## 분석 후보 record

8월 gate는 9월에 분석할 실제 데이터셋 후보마다 적법한 로컬 접근 경로와, 승인이 늦어질 때 쓸 공개
대체 후보를 요구합니다. 이 선언은 위 네 파일과 별도인 선택 ledger
`evidence/program/analysis-candidates.jsonl`에 기록하고 다음 명령으로 검증합니다.

```bash
uv run kodfc schema show analysis-candidate-record
uv run kodfc evidence candidates --repository-root .
```

파일이 없으면 오류가 아니라 후보 0건입니다. 한 record는 다음을 모두 만족해야 인정됩니다.

- `dataset_id`와 `fallback_dataset_id`가 현재 카탈로그에 있고 서로 다릅니다.
- 두 review의 `access_type`이 현재 카탈로그의 `access.type`과 같습니다. validator는 접근 조건을
  추론하지 않고 카탈로그에 기록된 값과의 일치만 확인합니다.
- 대체 후보의 `access_type`은 승인 절차 없이 확보할 수 있는 `open` 또는
  `registration_required`입니다.
- `conditions_url`은 인증정보가 없는 공개 HTTP(S) URL입니다.
- `catalog_commit_sha`가 로컬 Git에 실재하는 commit입니다.
- reviewer와 owner가 자동화 식별자가 아니고, 검토 근거가 PR 또는 MR URL이며, `reviewed_at`이
  두 `checked_on` 날짜보다 빠르지 않습니다.
- 같은 `dataset_id`와 `target_gate` 조합은 한 번만 셉니다.

출력의 `is_ready`는 서로 다른 분석 후보가 2건 이상일 때 참입니다. 종료 코드는 ledger의 유효성만
반영하며 월별 readiness의 누적 수량에는 들어가지 않습니다. `local_access`가 `confirmed`가 아닌
후보도 기록할 수 있지만, 승인 전의 제한 데이터를 우회해 확보하면 안 됩니다.

## 외부 사용자 validation session

`schemas/external-user-session.schema.json`은 다음 정보를 요구합니다.

- session ID·날짜와 40자리 소문자 commit SHA
- maintainer reviewer·owner와 다른 participant의 identity·역할
- `external_to_maintainers` 관계와 `clean_room` scenario, 한 개 이상의 task
- OS·architecture·Python·설치 방법과 clean checkout 환경
- 고정 튜토리얼·합성 input의 저장소 경로와 SHA-256
- catalog·profile report·Fitness Card 출력의 안전한 상대경로와 SHA-256
- `catalog_collect` → `catalog_validate` → `profile` → `catalog_link_card` →
  `card_init` → `card_validate` → `repository_status` 순서의 실제 command, 결과,
  exit code와 요약
- 각 finding의 disposition과 설명; finding이 없었다면 빈 배열
- 사람 reviewer·owner, 검토 시각과 공개 evidence URL

session 수량으로 인정할 workflow의 일곱 command는 모두 exit code 0이어야 합니다.
validator는 operation별 전체 허용 문법을 파싱하고 collect→validate→link 입력·출력,
profile 입력·allowed root·출력, card 경로·reviewer·날짜, 마지막 repository root를
workflow와 대조합니다. `--help`, 알 수 없는·중복·누락 옵션, 절대·상위 경로,
shell 연산자, 명령 치환과 `uv run` 기록은 거부합니다. 고정 문서·input과 세 출력은
현재 저장소에서 no-follow/nonblocking 방식의 일반 단일-link 파일로 다시 읽고 SHA-256을
대조합니다. 출력 catalog/profile/card의 스키마와 dataset/card/profile 연결도 확인합니다.
실제 절차와 종료 코드 표는
[clean-room 튜토리얼](end-to-end-tutorial.md)에 있습니다.

participant,
reviewer와 owner에 bot·automation·Codex·Claude·Copilot 같은 자동화 식별자를 사용할 수 없습니다.
판정 규칙은 acceptance record와 같은 `kodfc.identities`를 씁니다. 스키마의
`relationship` 선언만으로 독립성을 인증하지 않으므로 evidence URL과 실제 session 기록을 PR에서
확인해야 합니다.
`session_id`만 바꾸거나 participant identity의 대소문자만 바꾼 복제를 세지 않습니다. session
날짜, 정규화한 participant identity, commit SHA와 정규화한 review evidence URL이 모두 같으면
의미 중복으로 거부하며 ledger 전체의 `accepted_count`를 0으로 둡니다.

## 월별 gate manifest

`schemas/monthly-gate-manifest.schema.json`은 `YYYY-MM` 월마다 다음을 기록합니다.

- 40자리 clean commit SHA와 `repository_state: clean`
- `catalog`, `fitness_cards`, `local_profiles`, `pytorch`, `mcp`, `provider_adapters`,
  `external_validation`, `release`의 정확한 8개 사람 owner 역할
- 실행 command별 고정 `check_id`, canonical command, `passed`, `failed`, `not_run`, exit code,
  요약과 선택적 CI run URL
- CI·release·review URL; 아직 없는 URL은 `null`로 두고 omission과 follow-up에 이유를 기록
- catalog, card, local profile, PyTorch example, 공식 adapter, 외부 session과 선택적 대용량
  profile의 누적 인정 수량
- readiness용 선택 필드인 대응 인정 ID와 canonical repository audit SHA-256
- omissions와 owner 역할·기한이 있는 follow-ups

manifest 행 순서와 관계없이 월을 정렬한 뒤 이전 월과 비교합니다. 기록된 누적 수량 중 하나라도
감소하면 파일 전체가 무효입니다. 최신 manifest가 주장한 공식 adapter 또는 외부 session 수량이
현재 고정 승인 파일의 유효 수량보다 크면 교차 검증도 실패합니다. catalog·card·profile·PyTorch
`evidence status`는 catalog·card·profile·PyTorch 수량을 다시 추론하지 않습니다. 자동 gate
판정에는 선택 ID snapshot과 audit 지문을 기록한 뒤 `kodfc evidence readiness`를 사용합니다.
이 명령이 현재 repository audit와 실행 교집합을 다시 계산해 수량·ID·지문을 정확히 대조합니다.
manifest 중 한 행이라도 스키마·의미·누적 검사를 통과하지 못하면 부분적으로 유효한 행에서
최신 상태를 추정하지 않습니다. 이 경우 `latest_gate_month`와
`latest_gate_accepted_counts`는 모두 `null`이고, 그 행들을 adapter·session 교차 수량 검사의
입력으로도 사용하지 않습니다.

`check_id`는 임의 명령을 필수 gate로 바꾸어 부를 수 없게 합니다. 같은 ID는 한 행에서 한 번만
기록하며 `src/kodfc/program/program_evidence.py`의 `CANONICAL_GATE_COMMANDS`와 command가 정확히
같아야 합니다. readiness는 해당 월의 필수 ID가 전부 `passed`/exit code 0이고, 추가로 기록한
command도 모두 통과했을 때만 gate를 엽니다.

로드맵 각 월에 표시한 owner는 그 달의 주요 책임 역할입니다. manifest는 지원기간 전체의
책임 공백도 함께 보이기 위해 첫 달부터 여덟 역할을 모두 요구하며, 한 사람이 여러 역할을
맡을 수 있습니다.

| 월 | 추가로 요구하는 check 그룹 |
|---|---|
| 7월 | lock/sync, Ruff, mypy, coverage, repository·program·remote 검증, build·checksum·wheel/sdist, 추출 sdist 재검증, fresh wheel 설치·무-PyTorch·CLI·프로파일러·stdio MCP |
| 8월 | 공식 adapter, acceptance audit, card workflow, 실제 catalog MCP, 분석 후보 계약 |
| 9월 | profile 재현성, CPython 3.12 CPU PyTorch 계약 |
| 10월 | 대용량 profile 제한, clean-room workflow |
| 11월 | 7월 품질·패키징 전부 재실행, release, 최종 readiness, 공개 API surface |

CI와 review URL은 null이 아닌 식별 가능한 run과 pull/merge request여야 하며, readiness에서
검증된 remote matrix의 repository와 다시 대조합니다. 11월 release URL도 같은 repository의
tag release여야 합니다. 누락·실패를 omission/follow-up으로 설명할 수는 있지만, 설명 자체가
성공한 gate로 승격시키지는 않습니다.

월별 gate만 자동화 종료 코드로 확인할 때는 다음처럼 `--month`를 지정합니다. 옵션을 생략하면
기존과 같이 11월 최종 공개 readiness를 판정합니다.

```bash
uv run kodfc evidence readiness --repository-root . --month 2026-07
```

CI checkout은 source commit과 증거 commit의 ancestry를 확인할 수 있도록 전체 Git history를
가져옵니다. `monthly-gates.jsonl`이 추가된 뒤에는 일반 CI도 위 7월 판정을 실행하며, 실제
원격 matrix·owner·PR 검토가 부족하면 의도대로 실패합니다.

## 게시 릴리스 record

`schemas/release-publication-record.schema.json`은 tag·commit·HTTPS repository/tag/release URL,
remote CI matrix 지문, wheel·sdist·`SHA256SUMS`의 filename·SHA-256·크기, 게시 및 재다운로드
시각·재검증 값, release owner와 독립 reviewer 승인을 한 행으로 묶습니다. 선언한 record만으로
수량을 인정하지 않습니다. 일반 검사는 schema와 공용 remote matrix validator의 결과를
교차 검증하고, 게시 전용 strict 검사는 동일한 로컬 Git tag·remote와 재다운로드한 `dist/`
archive의 hash·구조·package metadata까지 확인합니다. 자세한 형식과 운영 절차는
[게시 릴리스 증거](release-evidence.md)를 참고하세요.

## 안전 경계

- CLI는 `--repository-root`만 받고 ledger나 artifact의 임의 경로를 받지 않습니다.
- 고정 JSONL, remote matrix와 로컬 artifact는 descriptor 기반 no-follow 방식으로 읽습니다.
- symlink, FIFO와 다른 비일반 파일, hardlink, 각 validator의 크기 한도를 넘는 파일을
  거부합니다.
- 파일과 상위 디렉터리를 다시 열어 inode·크기·수정 시각을 대조하므로 읽는 중 rename 교체를
  인정하지 않습니다.
- JSON 중복 키와 32단계를 넘는 중첩, 중복 ID·month·release commit, ID만 바꾼 의미 증거
  복제를 거부합니다. 릴리스 증거는 대소문자 키·filename 충돌과 hardlink도 거부합니다.
- 외부 URL은 fetch하지 않으며 userinfo와 token·key·signature 등 인증정보성 query key를
  거부합니다.
- 출력에는 저장소 절대경로, URL query 값이나 파일 내용이 포함되지 않습니다.

이 validator는 GitHub 신원, PR 승인, CI run 또는 release 존재를 네트워크로 인증하지 않습니다.
그 사실은 실제 reviewer가 URL을 열어 검토하는 책임 범위입니다.

정확한 4-cell 원격 CI와 월별 선행 gate 판정은 [로드맵 gate readiness](roadmap-readiness.md)를
참고하세요.
