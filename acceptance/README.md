# Acceptance records

`records.jsonl`은 `kodfc repository audit`가 읽는 유일한 acceptance record 경로입니다.
형식과 검토 절차는 [acceptance audit 문서](../docs/acceptance-audit.md)를 따릅니다.

실제 사람 검토와 owner 승인이 끝나지 않은 레코드는 추가하지 않습니다. 이 디렉터리나
`records.jsonl`이 없거나 파일이 비어 있으면 audit는 기존처럼 해당 조건을
`not_verifiable`로 처리합니다.
