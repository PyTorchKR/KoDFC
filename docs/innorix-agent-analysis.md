# INNORIX-EX-Agent.pkg 정적 분석

분석일: 2026-09-26. 사용자가 지정한 Downloads 폴더의 설치 파일을 대상으로 했습니다.
패키지를 임시 디렉터리에 풀고 설치 스크립트, plist, Mach-O 헤더·심볼·문자열, 인증서,
서명을 읽었습니다. **설치·앱 실행·로컬 서버 요청·실제 전송·인증서 등록은 하지 않았습니다.**
소스 전체 복원이나 동적 보안 검증을 수행한 보고서는 아닙니다.

## 1. 결론

이 패키지는 브라우저와 연동하는 파일 전송 에이전트입니다. 다운로드뿐 아니라 업로드,
분할·병렬 전송, 이어받기·재시도, 파일 무결성 관련 코드가 들어 있습니다. 데이터의 의미,
학습 적합성, PyTorch 입력을 분석하는 기능으로 볼 근거는 찾지 못했습니다.

KODFC에서는 공식 경로로 데이터를 취득하는 외부 도구 중 하나로 다루는 것이 적절합니다.
에이전트의 설치가 제공기관의 데이터 승인·이용권을 대신하지 않으며, 내부 HTTP 경로의 존재가
공개·지원되는 SDK나 재배포 허락을 뜻하지도 않습니다.

현재 파일에 대해서는 **패키지 및 추출한 주요 앱의 서명 검증이 실패했습니다.** 또한 설치
스크립트에는 INNORIX CA를 시스템 키체인에 신뢰 루트로 등록하는 명령이 있습니다.
실제 설치를 검토한다면 먼저 공식 배포 파일과의 동일성·서명 상태를 확인해야 합니다.
검증 실패만으로 악성코드나 변조 원인을 단정할 수는 없습니다.

## 2. 분석 대상 식별

| 항목 | 확인 결과 |
|---|---|
| 입력 | `~/Downloads/INNORIX-EX-Agent.pkg` |
| 크기 | 58,212,699 bytes |
| SHA-256 | `c7945deb35551e0cb44d6ea7d109009b3398e98cd1f2adbc384b7618f8ba7ac7` |
| 포맷 | xar 기반 flat installer, component package 9개 |
| 주요 앱 | `innorixes.app`, `innorixet.app` — `2.3.4.544` |
| 보조 앱 | `register.app`, `unregister.app`, `update.app` — `2.3.4.538`; `uninstall.app` — `1.0` |
| 아키텍처 | 주요 앱·등록·업데이트 helper는 arm64. 제거 앱은 x86_64·arm64 |
| OS 표기 | 주요 앱 Info.plist는 10.9, 주요 실행 파일 `LC_BUILD_VERSION`은 minos 11.0 |
| 백그라운드 앱 | `innorixes.app`의 `LSUIElement=true` |

이 파일은 Intel 공용 패키지로 볼 수 없습니다. AI Hub는 Mac과 Intel Mac 링크를 별도로
제공하고, Windows·Ubuntu용 링크도 안내합니다. 다른 패키지의 내용·호환성까지 분석한 것은
아닙니다. [공식 다운로드 프로그램 안내](https://aihub.or.kr/dwldPrgmInstall.do?currMenu=229&topMenu=229).
로컬 파일이 현재 공식 서버의 파일과 동일한지는 비교하지 않았습니다.

## 3. 설치 시 수행하도록 작성된 작업

근거는 `innorixes-1.pkg/Scripts/preinstall`, `postinstall`과 포함된 LaunchAgent plist입니다.
아래는 코드의 동작을 읽은 결과이며 실제 시스템 변경이 일어났다는 기록이 아닙니다.

1. 기존 unregister 앱을 열고 `innorixes`·`innorixet` 프로세스 종료를 시도합니다.
2. `/tmp/INNORIX-EX`의 설정에 HOME 기반 경로를 치환하고 기존 설치 앱·등록 디렉터리를
   교체하도록 작성되어 있습니다.
3. `~/Applications/INNORIX-EX`로 파일을 복사하고
   `~/Library/LaunchAgents/com.innorix.innorixes.plist`를 배치합니다.
   LaunchAgent는 `open -a …/innorixes.app`, `KeepAlive=true`를 사용합니다.
4. 다음 명령 형태로 시스템 신뢰 설정을 변경합니다.

   ```text
   security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain …/register/ca.crt
   ```

5. 기본 이름이 아닌 설치 패키지 이름에서 사이트·SSL 정보를 구성해 `host.conf`를 쓰는
   분기가 있으며 마지막에 `register.app`을 엽니다. helper에는 `launchctl load -w`가 있습니다.

실제 HOME·USER 값과 권한은 installer 실행 문맥에 따라 확인이 필요합니다.
일반 Python 패키지처럼 라이브러리 파일만 추가하는 설치 방식은 아닙니다.

포함된 CA의 subject와 issuer는 모두 `C=KR, O=INNORIX, CN=INNORIX.CA`입니다.
유효기간은 2018-07-10부터 2028-07-07까지이며 인증서 SHA-256은
`4E:64:83:46:92:DD:D6:92:C4:01:C5:A5:59:E6:3D:D2:71:41:FA:B2:80:77:B0:A8:70:30:69:07:B9:CF:EA:C0`입니다.
인증서 파일 존재·신뢰 등록 명령과 실제 TLS 세션의 사용 방식은 구분해야 합니다.

제거 앱의 문자열에는 LaunchAgent unload, 프로세스 종료, 앱·plist 삭제가 있습니다.
검토한 문자열에서는 해당 CA를 키체인에서 삭제하는 명령을 확인하지 못했습니다.
이는 완전한 제어 흐름 분석이 아니므로 ‘삭제하지 않는다’고 확정하지 않고,
제거 후 인증서 잔존 여부를 동적 확인 항목으로 남깁니다.

## 4. 기능과 코드 근거

‘확인’은 해당 스크립트·필드·심볼이 있다는 뜻입니다. 모든 기능이 AI Hub에서 활성화되어
있다거나, 표기된 옵션을 사용자가 임의로 바꿀 수 있다는 뜻은 아닙니다.

| 기능 | 확인한 근거 | 해석과 한계 |
|---|---|---|
| 브라우저↔로컬 앱 연동 | `127.0.0.1`, `localhost`, `listening_ports`, `ssl_port`, `websocket_server_port`, `CWebsocketSession`, `CWebsocketSslSession` | HTTP·TLS·WebSocket 로컬 연동 코드가 있음. 실제 bind 주소·활성 포트·Origin 검증은 미검증 |
| 다운로드 제어 | `startDownload`, `addDownloadFiles`, `downloadPathDialog`, `CDownloadManagerThread` | 브라우저가 전송 항목을 넘기고 앱이 경로·진행을 관리하는 구조로 해석 가능 |
| 업로드 | `CWebpageUploadTransferThread`, `uploadId`, `transferUploadFileInfo`, `/upload` | 다운로드 전용 바이너리가 아님. AI Hub의 사용자 업로드 서비스 존재를 뜻하지 않음 |
| 파일 분할·동시 전송 | `CDownloadSliceScheduleThread`, `fileSliceId`, `startOffset`, `endOffset`, `sessionCount` | 범위·조각을 관리하는 전송 코드. 조각 크기·최대 동시 수·실제 성능 수치는 미확인 |
| 이어받기·상태 저장 | `openAskResumeDialog`, `resumeId`, `downloadResumeFileInfo_table`, SQLite 문장·WAL 설정 | 전송 상태·조각을 저장하고 재개하는 구조. 강제 종료·파일 변경 시 복구 보장은 미검증 |
| 일시정지·취소·재시도 | pause/complete/cancel/error 이벤트, `retryCount`, `retryDelay`, `maxRetryTransferCount` | 전송 상태 처리와 재시도 설정이 존재 |
| 사용 한도 | `maxFileCount`, `maxTotalFileSize`, `limitRate`, timeout 설정 | 수량·용량·속도·시간 제한을 표현할 수 있음. 실제 허용값은 사이트·설정·계약에 따라 확인 필요 |
| 무결성·암호화·압축 | `integritySlice`, `integrityFile`, `integrityType`, `crc32`, `encryptFile`, `decryptWriteSize`, `compressFileSize` | 관련 코드와 옵션 존재. 모든 전송의 암호화·검증이 기본 활성화됐다고 단정할 수 없음 |
| 인증·사이트 맥락 전달 | `cookie`, `customHeader`, `origin`, `referer`, `domain`, `isPresignedUrl` | 제공처 세션·서명 URL과 연결할 수 있는 구조. 에이전트가 데이터 승인 권한을 발급하는 것은 아님 |
| 라이선스 분기 | `CLicense_Util::CheckLicense` 심볼, `Term`, `Domain`, `Include WWW`, `Full Sub`, `Multi Platform`, `INNORIX-FREE-VERSION` | 기간·도메인·제품별 검사 가능성을 시사. 조건식 전체·현재 계약·무료판 한도는 미확인 |
| 등록·확장 전송 | `/register`, `/verifyKey`, `/checkDevice`, `/getObjectStorage`, exacoola 관련 문자열 | 일반 제품 계열의 다른 기능이 함께 포함된 것으로 보임. AI Hub에서의 사용·외부 통신을 관측한 것은 아님 |

주요 앱에는 `/command`, `/info`, `/response`, `/preview` 등의 경로와 복수의 포트 후보 문자열이
있습니다. 이 보고서는 내부 인터페이스를 공개 API로 규정하지 않습니다. 문자열만으로는
실제 요청 형식, 세션 조건, 실행 가능한 명령, 권한 경계를 확정할 수 없습니다.
일부 응답 템플릿의 CORS 헤더도 관찰했지만 취약성이나 임의 사이트 접근 가능성의 증거로
단정하지 않았습니다.

관찰에서 추론한 전체 흐름은 다음과 같습니다.

```mermaid
flowchart LR
    A[제공처 웹페이지] -->|로컬 HTTP·WebSocket 계열| B[innorixes 백그라운드 앱]
    B <--> C[innorixet UI·전송 관련 앱]
    B --> D[제공처 전송 서버·서명 URL]
    B --> E[로컬 파일·조각·이어받기 상태]
    C --> E
```

앱 간 책임의 정확한 분배와 연결선의 실제 프로토콜은 동적 추적이 필요합니다.
공통 전송 코드가 두 앱에 들어 있어 모든 전송이 한 프로세스만 거친다고 단정하지 않습니다.

## 5. 서명 검증 결과

로컬 분석에서 다음 두 명령이 각각 exit code 1로 종료됐습니다.

```text
pkgutil --check-signature INNORIX-EX-Agent.pkg
Status: invalid signature

codesign --verify --deep --strict --verbose=2 innorixes.app
invalid signature (code or signature have been modified)
In architecture: arm64
```

앱의 서명 메타데이터에는 TeamIdentifier `LL3FRRC8BQ`가 있었지만,
식별자 존재는 서명 검증 성공을 대신하지 않습니다. 패키지 손상, 배포 과정 문제 등 원인은
이번 분석만으로 판별하지 못했습니다. 현재 공식 배포본과 해시·서명을 비교하고, 필요하면
배포기관에 이 해시와 검증 출력을 전달해 확인할 사항입니다. 실제 문의는 발송하지 않았습니다.

## 6. KODFC 연동에 대한 판단

- **수집 계층:** 문서화된 API나 공식 CLI가 있으면 우선 사용합니다. 브라우저 다운로드만
  제공되는 경우에는 사용자가 받은 파일을 `allowed_root` 안에서 연결하는 것부터 시작합니다.
- **INNORIX 내부 API:** 이번 분석은 함수·경로가 존재한다는 근거입니다. 안정적인 SDK 계약,
  headless 실행, Linux 서버·CI 호환성, 자동 업데이트 정책은 확인되지 않았습니다.
  현재 Mac 패키지에 의존해 범용 수집기를 설계하기 어렵습니다.
- **전송 후 분석:** 다운로드 성공 이후 스키마·입력 지문·결측·라벨·split·PyTorch 배치를
  검증하는 부분이 KODFC의 역할입니다. 에이전트의 전송 무결성과 ML 적합성은 별개입니다.
- **배포 권리:** 펼친 패키지의 Distribution·Resources·이름으로 식별 가능한 안내 파일에서
  INNORIX 자체의 명시적 재배포 라이선스/EULA를 찾지 못했습니다. 설치 안내를 복제·수정·
  동봉 허락으로 해석하지 않습니다. 사용 금지로 단정하는 것도 아닙니다.
- **구현 우선순위:** 이어받기 엔진이나 독점 프로토콜을 다시 만드는 작업보다,
  여러 공식 취득 경로의 결과를 공통 근거·로컬 분석에 연결하는 작업이 먼저입니다.

## 7. 재현 방법과 분석 한계

macOS 기본 분석 도구로 아래처럼 파일을 읽을 수 있습니다. `pkgutil --expand-full`은
아카이브를 풀며 설치 스크립트를 실행하지 않습니다. 목적 디렉터리는 새 임시 경로여야 합니다.

```sh
shasum -a 256 "$HOME/Downloads/INNORIX-EX-Agent.pkg"
pkgutil --check-signature "$HOME/Downloads/INNORIX-EX-Agent.pkg"
analysis_dir=$(mktemp -d /private/tmp/kodfc-innorix-static.XXXXXX)
pkgutil --expand-full "$HOME/Downloads/INNORIX-EX-Agent.pkg" "$analysis_dir/expanded"
main_app="$analysis_dir/expanded/innorixes-1.pkg/Payload/innorixes.app"
plutil -p "$main_app/Contents/Info.plist"
file "$main_app/Contents/MacOS/innorixes"
otool -l "$main_app/Contents/MacOS/innorixes"
nm -nm "$main_app/Contents/MacOS/innorixes"
codesign --verify --deep --strict --verbose=2 "$main_app"
```

문자열·심볼은 정적으로 링크된 라이브러리와 비활성 기능도 포함합니다. 이번 분석으로
실전 다운로드 성공률·속도·최대 크기, 로그인·승인 우회 여부, 서버 호환성, 완전한 제거,
취약성 유무를 입증하지 않았습니다. 패키지·추출 바이너리·원시 문자열 덤프는 저장소에
포함하지 않았습니다. 공개 문서의 설치 안내와 이 로컬 파일의 관찰 결과도 구분했습니다.
