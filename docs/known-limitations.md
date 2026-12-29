# 알려진 제한 사항

이 문서는 `v0.1` 개발 snapshot의 경계를 설명합니다. 최신 acceptance 수량은
[로드맵 구현 상태](roadmap-status.md)를 우선합니다.

- 게시된 `v0.1.0` 릴리스, 검증된 tag, 공식 패키지·릴리스 URL이 아직 없습니다.
- release, maintenance, security/contact owner와 비공개 보안 연락 채널이 미지정입니다.
- CI workflow는 Linux·macOS와 CPython 3.12·3.13을 정의하지만, 특정 commit의 원격 실행
  결과를 별도로 확인하기 전에는 로컬 통과를 원격 지원 증거로 간주하지 않습니다.
- `reports/`는 sdist 저장소 구조를 위한 placeholder입니다. 실제 데이터 profile이나
  acceptance를 자동으로 의미하지 않습니다.
- 기본 wheel은 실행 코드와 schema를 포함하지만 전체 catalog, cards, examples와 보고서
  구조는 저장소 snapshot인 sdist에 포함됩니다.
- `SHA256SUMS`는 동일한 아티팩트 바이트에 대해 결정적인 순서와 형식을 제공하지만,
  빌드 자체의 byte-for-byte 재현성이나 배포자 신원을 증명하지 않습니다. 서명과
  provenance 정책은 아직 지정되지 않았습니다.
- MCP 서버는 로컬 stdio로만 동작합니다. 카탈로그 조회 도구 6개는 읽기 전용입니다. 워크벤치
  도구는 서버 시작 인자로 켠 권한 안에서만 제공처를 호출하고 사용자 작업공간에 씁니다
  ([재설계안](redesign-2026-11.md)). 원격 transport, 데이터셋 자동 추천·순위, 임의 경로 접근,
  서버 안의 LLM 호출과 GPU 작업은 제공하지 않습니다.
- 워크벤치 커넥터는 공개 문서와 키 없는 실제 호출(2026-11-25)로 응답 형식을 확인했고,
  인증키를 쓴 호출과 Hugging Face 실제 업로드는 아직 확인하지 못했습니다
  ([검증 상태](providers.md#2-검증-상태-2026-11-25)).
- 수집기는 사용자가 확보한 로컬 metadata snapshot만 읽습니다. 외부 사이트 로그인,
  승인 신청, 다운로드나 이용 조건 판단을 자동화하지 않습니다. 워크벤치도 승인 신청을
  대신하지 않으며, 사용자가 이미 승인받은 자료만 받습니다.
- profile 범위는 JSONL·CSV·TSV·TXT이며 인코딩은 UTF-8·CP949·UTF-16(BOM 포함)입니다. 일본어
  Shift-JIS나 중국어 GBK 파일은 CP949로 잘못 읽힐 수 있습니다. 제한 데이터는 사용자가 승인한 로컬 환경과
  명시적 `allowed_root` 안에서만 처리해야 합니다.
- 합성 PyTorch fixture 통과는 승인된 실제 데이터 실행과 다릅니다. 실제 실행을 주장하려면
  별도 실행 환경·명령·결과와 사람 검토 근거가 필요합니다.
- 카탈로그나 Fitness Card의 구조 검증은 데이터 정확성, 법률 해석, 품질 보증이나 단일
  종합 평가가 아닙니다. 근거가 부족한 항목은 `unknown` 또는 `not_assessed`로 유지합니다.

보안 및 운영 역할이 지정되기 전의 연락 제한은
[유지보수·보안 정책](maintenance-security-policy.md)에 기록합니다.
