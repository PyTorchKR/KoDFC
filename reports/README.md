# 공개 분석 보고서 디렉터리

이 디렉터리는 승인된 로컬 환경에서 생성하고 공개 검토를 통과한 **집계 보고서**만
보관하기 위한 구조입니다. 현재 저장소에는 로드맵 수량으로 인정된 실제 데이터 보고서가
없습니다. 디렉터리 존재나 배포 파일 포함 여부는 프로파일링 완료 또는 acceptance를
뜻하지 않습니다.

- `profiles/<dataset-id>/`: 원문과 라벨 값을 포함하지 않는 profile report 예정 위치
- 실제 보고서는 카드의 evidence, 입력 fingerprint, limits, 결정적 sampling 설정,
  실행 환경과 재현 명령을 함께 검토한 뒤 별도 변경으로 추가합니다.
- 원본 데이터, 승인된 샘플, 개인정보, API 키와 제한된 파생 데이터는 추가하지 않습니다.

빈 `profiles/` 구조는 배포 아티팩트의 저장소 레이아웃을 안정적으로 유지하기 위한
placeholder입니다. 루트 `evidence/` 경로는 sdist include 목록에 포함되어 있으며,
`evidence/program/` 아래의 고정 ledger 경로와 이를 읽는 `kodfc evidence` validator가 이미
있습니다. 다만 현재 실제 승인 record는 없고, 존재하지 않는 증거를 생성하거나 인정하지
않습니다. 자세한 형식은 [program evidence 문서](../docs/program-evidence.md)를 참고하세요.
