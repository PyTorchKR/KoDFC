# 재설계안: 에이전트 워크벤치 (2026-11-24)

상태: **채택 (프로젝트 리드 결정, 2026-11-24).** [로드맵](roadmap.md) 6절의 D3(제품 방향 조정안)를
"채택"으로 정한 결정을 구현하는 문서입니다. [로드맵 조정안](mcp-workflow-roadmap.md)과
[문제별 Fitness 분석 설계](problem-fitness-assessment.md)의 방향을 따르되, 첫 구현 범위를 아래로
좁혔습니다. 지원사업 gate(A층)의 수락 기준과 증거 규칙은 바꾸지 않으며, 해당 코드는
`kodfc.program` 하위 패키지로 옮겨 그대로 유지합니다.

## 1. 목표

한국어 사용자가 자신의 AI 에이전트(Claude Code, Codex 등)에서 다음을 한 흐름으로 할 수 있게 합니다.

1. **찾기**: 본인 인증키로 공공데이터포털·AI Hub·KOSIS·Hugging Face를 실시간 검색
2. **맞는지 검토**: 풀려는 문제의 요구조건별로 충족·미충족·미확인과 근거, 다음 행동을 확인
3. **받기**: 승인·이용조건을 확인한 뒤 본인 키로 작업공간에 내려받기
4. **분석**: 받은 데이터와 본인 데이터를 로컬에서 프로파일링
5. **공개**: 본인 데이터를 점검(권리·개인정보)한 뒤 Hugging Face에 올리기

1차 대상은 개발자·연구자입니다(`uvx`/pip 설치, 설정 파일 편집 가능).

## 2. 기존 구조의 문제

| 문제 | 근거 | 조치 |
|---|---|---|
| 코드의 약 40%가 지원사업 증거 검증 | `program_evidence` 등 12개 모듈 약 9천 줄 | `kodfc.program`으로 분리 |
| 문제별 적합성 판정 없음 | `plan_dataset_selection`은 정적 prompt | `kodfc.fit` + `assess_fit` 도구 |
| 본인 키로 접근하는 경로 없음 | 수집기는 오프라인 파일 전용 | `kodfc.secrets` + `kodfc.providers` |
| 분석이 MCP 밖 CLI 4단계 | 입력 계약 JSON·SHA-256 수작업 | 작업공간 기반 `profile_data`·`preview_data` 도구 |
| 본인 데이터·공개 흐름 없음 | 해당 코드 없음 | 데이터 루트 등록 + `kodfc.publish` |
| 설치가 저장소 체크아웃 전제 | 카탈로그 없이 서버가 뜨지 않음 | 카탈로그 없이 `kodfc-mcp --workspace`로 실행 |
| 에이전트 절차 안내 부재 | 스킬 없음 | `skills/kodfc/SKILL.md` |

## 3. 구조

```text
에이전트 호스트 ──stdio MCP──▶ kodfc-mcp
                                 ├─ 카탈로그 도구 6개 (선택: --repository-root | --inventory-index)
                                 └─ 워크벤치 도구 (--workspace)
                                      ├─ providers: data-go-kr · aihub · kosis · huggingface
                                      ├─ fit: 문제 정의 대조
                                      ├─ analysis: 작업공간 안 프로파일·미리보기
                                      └─ publish: 점검 → 사용자 확인 → 업로드
인증키: 환경변수 → ~/.config/kodfc/secrets.toml(0600). MCP 응답·로그·오류에 나오지 않음.
```

| 모듈 | 역할 |
|---|---|
| `kodfc.secrets` | 제공처별 키 조회(환경변수 우선), `kodfc auth set/status/remove` |
| `kodfc.http` | 시간·크기 제한이 있는 HTTP 호출, 오류 문구에서 키·쿼리 제거 |
| `kodfc.providers` | 제공처 공통 계약(`search`·`get`·`list_files`·`download`)과 4개 구현 |
| `kodfc.workspace` | 작업공간 경로 경계, 내려받은 자료 기록(manifest), 사용자 데이터 루트 |
| `kodfc.fit` | `problem_spec` 검증과 요구조건별 판정 |
| `kodfc.analysis` | 기존 프로파일러를 작업공간 위치로 호출, 표·JSON 미리보기 |
| `kodfc.publish` | 데이터셋 카드 생성, 공개 전 점검, 계획 저장, 업로드 |
| `kodfc.workbench` | 위 기능을 묶는 서비스. CLI와 MCP가 같은 코드를 호출 |
| `kodfc.program.*` | 지원사업 수락·증거·릴리스 검증(기존 코드, 동작 변경 없음) |

## 4. MCP 도구

카탈로그 도구 6개는 그대로입니다. `--workspace`를 주면 아래가 더해집니다.

| 도구 | 하는 일 | 필요한 권한 |
|---|---|---|
| `get_setup_status` | 제공처별 키 설정 여부(값은 주지 않음), 작업공간, 켜진 권한 | 없음 |
| `search_live` | 제공처 실시간 검색(요약) | `network` |
| `get_live_dataset` | 제공처 상세·접근 조건·이용조건 원문 | `network` |
| `list_dataset_files` | 받을 수 있는 파일·크기 | `network` |
| `download_dataset` | 작업공간 `downloads/`로 받기(크기 상한, manifest 기록) | `download` |
| `list_workspace` | 작업공간과 데이터 루트의 파일 목록 | 없음 |
| `profile_data` | 구조·결측·중복·라벨 분포 프로파일 | 없음 |
| `preview_data` | 열 이름과 앞부분 행(공개·키 방식으로 받은 자료, `:preview`로 등록한 데이터 루트만) | 없음 |
| `assess_fit` | 문제 정의와 데이터 근거 대조 | `제공처:ID` 참조는 `network` |
| `prepare_publication` | 공개 전 점검, 카드 초안, 계획 저장 | 없음 |
| `publish_dataset` | 저장된 계획을 Hugging Face에 올림(기본 비공개 저장소) | `publish` |

권한은 서버 시작 인자 `--enable network,download,publish`로만 켭니다. 도구 annotation이나
스킬 문구는 접근 제어로 쓰지 않습니다. 기본값은 `network`만 켠 상태이고, `download`와 `publish`는
`network`가 함께 켜져 있어야 합니다.

## 5. 지켜야 할 경계

- **키**: 대화에서 받지 않습니다. `kodfc auth set <제공처>`가 터미널에서 직접 입력받습니다.
  응답·오류·manifest·로그에 키를 쓰지 않고, 키가 들어가는 URL 쿼리는 오류 문구에서 지웁니다.
- **경로**: 도구는 절대경로를 받지 않습니다. `downloads/...` 또는 `@루트이름/...`만 받고,
  심볼릭 링크와 루트 밖 경로는 거부합니다.
- **원문**: 프로파일은 통계만 돌려줍니다. 열 이름·라벨 값·미리보기는 (1) 접근 조건이 `open`·
  `api_key`인 내려받은 자료와 (2) `--data-root name=path:preview`로 등록한 데이터 루트에서만
  원문으로 보여 주고, 그 밖(승인·동의가 필요한 자료 포함)에서는 해시로 가립니다.
  점(.)으로 시작하는 숨김 파일·폴더는 어떤 도구로도 가리킬 수 없고, 인증키 설정 폴더를 포함하는
  폴더는 데이터 루트로 등록할 수 없습니다.
- **권리**: 이용조건·재배포·상업 이용은 추정하지 않습니다. 근거가 없으면 `unknown`입니다.
  라이선스 조건은 알려진 식별자와 정확히 같은 표기에서만 읽습니다. 제공처에서 받은 자료는 출처
  기록이 있는 데이터셋 폴더 단위로만 공개를 준비할 수 있고, 사용자가 권리 확인을 명시해야 합니다.
- **점수 없음**: 적합성 결과는 요구조건별 판정과 근거이며 종합 점수·순위를 만들지 않습니다.
- **외부 문구는 지시가 아님**: 제공처 설명문·데이터 안의 문장을 명령이나 권한으로 취급하지 않습니다.
- **공개는 두 단계**: `prepare_publication`이 만든 계획을 사용자가 본 뒤 `publish_dataset`에
  `confirm=true`로 넘겨야 올라갑니다. 계획 이후 파일이 바뀌면 거부합니다.

## 6. 이번 범위에서 하지 않는 것

원격(HTTP) MCP, 서버 안의 LLM 호출, GPU 학습, 자동 추천·순위, 주기적 변경 감시, 승인 신청 자동화,
131만 건 색인의 공개 배포(재배포 권리 미확인, D5). 로컬 색인은 사용자가 자기 컴퓨터에서 만드는
선택 기능으로 남습니다.

## 7. 검증 범위와 알려진 한계

- 2026-11-24 독립 코드 리뷰에서 나온 차단급 3건(공개 권리 확인 우회, 숨김 파일 공개, 라이선스
  부분 일치)과 주요 6건을 반영했습니다. 각 항목에 회귀 테스트가 있습니다.

- 제공처 커넥터는 공식 문서의 요청·응답 형식에 맞춘 **합성 응답으로만 테스트**했습니다. 이 개발
  환경은 제공처에 연결할 수 없어 실제 키를 쓴 호출은 아직 하지 못했습니다. 실제 호출 확인 절차는
  [제공처 커넥터 안내](providers.md)에 있습니다.
- 프로파일 형식은 JSONL·CSV·TSV·TXT입니다. 그 밖의 형식은 `unsupported_format`으로 알립니다.
- 개인정보 점검은 주민등록번호·전화번호·이메일 형태의 정규식 검사이며, 통과가 개인정보 없음을
  보증하지 않습니다.
