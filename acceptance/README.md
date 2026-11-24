# Acceptance records

`records.jsonl`은 `kodfc repository audit`가 읽는 유일한 acceptance record 경로입니다.
형식과 검토 절차는 [acceptance audit 문서](../docs/acceptance-audit.md)를 따릅니다.

실제 사람 검토와 owner 승인이 끝나지 않은 레코드는 추가하지 않습니다. 이 디렉터리나
`records.jsonl`이 없거나 파일이 비어 있으면 audit는 기존처럼 해당 조건을
`not_verifiable`로 처리합니다.

지원 scope는 `catalog`, `fitness_card`, `profile_execution`, `large_profile_execution`,
`pytorch_execution`입니다. 실행 scope는 원본 데이터나 stdout을 ledger에 넣지 않고 고정
상대경로의 공개 집계 보고서와 그 SHA-256만 참조합니다. profile 실행 assertions에는 보고서 두
건과 현재 Fitness Card를 포함한 실제 source commit 및 승인 PR과 같은 repository URL도
기록합니다. 실제 승인 없이 예시 레코드를 이 파일에 복사하지 않습니다.
