# 지원 프로그램 실행 증거

이 디렉터리는 로드맵 수량을 사람이 확인할 수 있게 만드는 **승인 결과**만 보관합니다.
현재 저장소에는 실제 adapter 승인, 외부 사용자 검증 session, 월별 gate manifest와 게시
릴리스, 원격 CI matrix가 없으므로 evidence 파일을 만들지 않았고 인정 수량은 모두 0입니다.
계획, 합성 테스트 결과나 자동 생성
식별자를 실제 승인으로 기록하지 않습니다.

고정 파일명은 다음과 같습니다.

| 경로 | 한 행의 스키마 | 의미 |
|---|---|---|
| `adapter-approvals.jsonl` | `adapter-approval-record` | 공식 snapshot과 구현 지문을 사람이 승인한 adapter |
| `external-user-sessions.jsonl` | `external-user-session` | maintainer와 구별되는 사용자의 clean-room 검증 |
| `monthly-gates.jsonl` | `monthly-gate-manifest` | 월별 owner·명령 결과·누적 인정 수량 |
| `release-publications.jsonl` | `release-publication-record` | tag 대상 commit·matrix·배포 파일·독립 승인 |
| `remote-ci-matrix.json` | `remote-ci-matrix-record` | 동일 commit의 정확한 4-cell 원격 CI와 사람 승인 |
| `analysis-candidates.jsonl` | `analysis-candidate-record` | 실제 분석 후보와 공개 대체 후보의 접근·이용 조건 확인 |

실제 근거가 생긴 뒤 JSONL은 한 줄에 JSON 객체 하나를, 원격 matrix는 단일 JSON 객체를
기록합니다. 파일 경로나
대체 ledger를 CLI 인자로 지정할 수 없습니다. 작성 후 다음 명령으로 JSONL과 원격 matrix를
각각 검사하고 전체 readiness를 교차 검증합니다.

```bash
uv run kodfc evidence status --repository-root .
uv run kodfc evidence remote-ci --repository-root .
uv run kodfc evidence release --repository-root .
uv run kodfc evidence readiness --repository-root .
```

검증기는 외부 URL을 요청하지 않습니다. URL은 공개 HTTP(S) 형식과 인증정보성 query key만
검사하며, PR·CI·release가 실제 근거와 일치하는지 확인할 최종 책임은 reviewer에게 있습니다.
adapter fixture는 `tests/fixtures/` 아래에서 파일명에 `.synthetic.`을 포함해야 하고 구현은
`src/kodfc/collectors/` 아래 Python 파일이어야 합니다. 두 파일의 현재 SHA-256이 승인 레코드와
정확히 일치해야 합니다.
ID만 바꾼 같은 승인이나 session은 별도 수량이 아닙니다. adapter의 제공처·공식 URL·snapshot·
artifact 지문과 session의 날짜·정규화 participant·commit·review URL을 의미 중복 키로
검사합니다. monthly gate 파일에 무효 행이 하나라도 있으면 최신 gate 월·수량은 `null`로
보고하며 부분적으로 유효한 행을 교차 수량 근거로 사용하지 않습니다.
외부 session은 단일 임의 command로 인정하지 않으며, 고정된
[clean-room 튜토리얼](../../docs/end-to-end-tutorial.md)과 합성 input SHA,
collect·validate·profile·catalog link·card init·card validate 명령 전체와 출력
artifact SHA를 모두 요구합니다.

릴리스 record는 실제 `v0.1.0` 같은 로컬 tag와 대상 commit, 일치하는 HTTPS Git remote,
`remote-ci-matrix.json` 지문, 재다운로드한 `dist/`의 wheel·sdist·`SHA256SUMS`, release owner와
별도 사람 reviewer가 모두 준비된 뒤에만 작성합니다. URL 또는 파일 metadata 선언만으로는
게시 릴리스 수량에 포함되지 않습니다. 자세한 규칙은
[게시 릴리스 증거 문서](../../docs/release-evidence.md)를 참고하세요.

`monthly-gates.jsonl`의 수량만으로 gate를 수락하지 않습니다. readiness에는 대응 인정 ID,
현재 repository audit 지문, 같은 commit의 유효한 원격 matrix가 필요하며 11월에는 release
publication record도 필요합니다. 각 행은 MCP를 포함한 8개 사람 owner와 월별 고정 check ID의
canonical command 결과를 기록합니다. 실패·미실행을 설명해도 gate 성공으로 계산하지 않습니다.
대상 source commit 뒤에는 이 디렉터리의 고정 attestation만 둔 깨끗한 증거 commit을 사용합니다.
자세한 규칙은
[로드맵 gate readiness 문서](../../docs/roadmap-readiness.md)를 참고하세요.

release ledger는 sdist hash를 기록하므로 tag/sdist에 넣지 않고, tag에서 직접 분기한 게시 후
증거 commit에 remote matrix·monthly gate와 함께 추가합니다. 이 commit에는 세 고정 evidence
경로 외의 변경이 없어야 합니다. 일반 source와 추출 sdist에서는 release ledger 구조를 검사하되 `dist/`·tag 부재를
`not_verifiable`로 보고하고 게시 수량을 0으로 유지합니다. 실제 게시 후 재다운로드한 파일과 tag를
확인하는 전용 명령은 `kodfc evidence release --repository-root . --strict-publication`입니다.

자세한 필드, 사람 검토 조건, 월별 누적 수량 규칙과 안전 경계는
[지원 프로그램 증거 문서](../../docs/program-evidence.md)를 참고하세요.
