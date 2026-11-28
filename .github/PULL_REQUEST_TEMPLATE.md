<!-- PR 제목은 커밋과 같은 접두어로 시작합니다: feat, fix, docs, refactor, test, chore (CI는 ci, 성능은 perf)
     예) feat(providers): add Seoul open data connector
     처음이라면 CONTRIBUTING.md의 "첫 기여 순서"를 먼저 봐 주세요. -->

## 변경 내용

<!-- 무엇을 왜 변경했는지 설명해 주세요. 관련 이슈가 있으면 링크해 주세요. -->

## 변경 유형

- [ ] 카탈로그 항목
- [ ] Fitness Card
- [ ] 스키마 또는 공개 API
- [ ] Python 코드 또는 CLI
- [ ] 제공처 커넥터 또는 워크벤치(MCP 도구·스킬)
- [ ] 수집 mapping 또는 프로파일링 결과
- [ ] 테스트
- [ ] 문서 또는 커뮤니티 운영 자료

## 근거와 검토 범위

<!-- 데이터셋 관련 변경이면 공식 출처와 실제 검토 범위를 적어 주세요. -->

<!-- draft를 indexed/reviewed 또는 카드를 in_review/published로 승격하면 사람 reviewer와 승인 근거를 적어 주세요. -->

<!-- 승격 대상이면 acceptance/records.jsonl의 scope별 record와 이 PR URL을 함께 갱신해 주세요. -->

<!-- 프로파일링 결과가 있으면 report 상대경로, 입력 범위(원본 제외), fingerprint, 환경, sampling/limits와 재현 명령을 적어 주세요. -->

## 확인 사항

### 모든 PR

- [ ] 인증키·원문 데이터·개인정보·제한 파생물·실제 응답 녹화 파일이 들어 있지 않습니다.
- [ ] `uv run ruff check .`를 통과했습니다.
- [ ] `uv run ruff format --check .`를 통과했습니다.
- [ ] `uv run mypy`를 통과했습니다.
- [ ] `uv run pytest`를 통과했습니다.
- [ ] 사용자에게 보이는 변경이면 `CHANGELOG.md`에 적었습니다.

### 해당할 때

- [ ] 데이터 파일을 바꿨다면 `uv run kodfc repository status --repository-root .`를 통과했습니다.
- [ ] 의존성을 바꿨다면 `uv.lock`을 갱신하고 `uv lock --check`를 통과했습니다.
- [ ] MCP 도구의 인자·결과·오류 코드를 바꿨다면 `skills/kodfc/`를 함께 고쳤습니다.
- [ ] 스키마를 바꿨다면 fixture·테스트·문서·호환성 기록을 함께 고쳤습니다.
- [ ] 데이터셋 관련 주장은 출처 또는 재현 가능한 분석 근거를 포함합니다.
- [ ] 확인하지 않은 이용 조건이나 품질을 추정하지 않았습니다.
- [ ] 자동 수집·작성 초안을 사람 검토 결과처럼 표시하거나 수량에 포함하지 않았습니다.
- [ ] 상태를 승격했다면 사람 reviewer, 확인 날짜와 PR 승인 근거를 기록했습니다.
- [ ] 목표 수량 승격이면 acceptance record가 현재 카탈로그·카드 값과 일치하며 자동화 reviewer·owner를 사용하지 않았습니다.
- [ ] profile·PyTorch artifact가 있다면 저장소 안의 안전한 상대경로와 실행 환경을 기록했습니다.
