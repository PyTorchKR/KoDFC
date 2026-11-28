# 유지보수·보안·연락 정책 골격

이 문서는 역할과 운영 채널을 지정할 때 채워야 할 최소 정책입니다. 현재 값은 실제 담당자나
서비스 수준을 암시하지 않습니다.

## 역할 상태

| 역할 | 책임 | 현재 상태 |
| --- | --- | --- |
| maintenance owner | 병합, 호환성, 지원 버전과 유지보수 우선순위 결정 | 미지정 |
| release owner | 후보 commit, CI, checksum, tag와 게시 승인 | 미지정 |
| security owner | 비공개 신고 접수, 영향 판단, 수정·공개 조율 | 미지정 |
| catalog review owner | 공식 출처와 acceptance record 승인 | 미지정 |
| Fitness Card review owner | 사람 검토 범위와 근거 승인 | 미지정 |

자동화 계정이나 생성형 도구 이름은 사람 owner를 대신할 수 없습니다. 담당자를 지정할 때는
식별 가능한 이름, 대체 담당자, 권한 범위와 지정 승인 근거를 함께 기록해야 합니다.

## 연락 채널 상태

- 저장소·이슈·Pull Request: `https://github.com/PyTorchKR/KoDFC` (2026-11-28 기준 비공개.
  공개 전환과 branch protection은 미정)
- 일반 유지보수 연락 채널: 미지정
- 비공개 security 연락 주소 또는 advisory 채널: 미지정
- 응답 시간과 수정 기한 SLA: 미정, 현재 약속하지 않음

민감한 취약점 세부 정보, secret, 개인정보나 제한 데이터는 공개 이슈에 게시하지 않습니다.
비공개 채널이 지정되기 전에는 해당 정보를 프로젝트에 전송하지 않아야 하며, 비공개 채널이
없는 상태는 릴리스 차단 조건입니다.

## 보안 신고 채널 지정 시 필요한 내용

security owner가 승인한 변경으로 다음을 채운 뒤 `SECURITY.md`와 동시에 갱신합니다.

1. 공식 비공개 연락 방법과 신원 확인 방법
2. 접수 확인 목표 시간, triage와 수정 목표 시간
3. 지원 버전과 지원 종료 기준
4. 암호화 필요 여부와 공개키 관리 주체
5. embargo, CVE, advisory와 coordinated disclosure 절차
6. 원본 데이터·개인정보가 없는 최소 재현 자료 지침
7. owner 부재 시 escalation과 대체 담당자

## 유지보수 원칙

- 릴리스와 acceptance 상태는 검증 가능한 PR·CI·audit 근거가 있을 때만 변경합니다.
- schema 변경은 fixture, 테스트, 문서와 호환성 기록을 함께 갱신합니다.
- 보안 수정은 재현 테스트를 추가하되 secret, 제한 데이터와 공격 대상 식별정보를 커밋하지
  않습니다.
- 지원 범위 밖 기능은 로드맵과 known limitations에 명시하고 암묵적 지원을 주장하지
  않습니다.
- 담당자, URL, SLA가 비어 있으면 추정값을 채우지 않고 `미지정`으로 유지합니다.

릴리스 전 운영 역할과 연락 채널 지정 여부는
[릴리스 체크리스트](release-checklist.md)에서 다시 확인합니다.
