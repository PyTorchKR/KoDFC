# KODFC

> **2026-10-15: 최종 분석 보고서로 이번 작업을 정리했습니다.**
> F02 대조·통합과 로컬 MCP PoC 검증을 마쳤으며, 최종 목록은 **1,311,959개·516 snapshot**입니다.
> F09의 KOSIS 외 실제 태스크 검증은 사용자 결정으로 추후 과제에 남겼습니다.
> 완료 범위와 남은 조건은 [최종 분석 보고서](docs/final-analysis-report.md)를 봅니다.
> 아래의 과거 기록과 수치는 각 작업 당시의 상태이며, 추가 수집·자동 실행을 지시하지 않습니다.

조회에서 로컬 프로파일·CPU 실행으로 이어지는 명령과 권한 경계는
[로컬 작업 흐름](docs/local-workflow.md)에 정리했습니다.

**KODFC(Korean Public AI Dataset Fitness Cards)**는 한국의 공개·공공 AI 데이터셋을 실제
프로젝트에 쓰기 전에 **"써도 되는가, 무엇을 근거로 그렇게 말할 수 있는가, 아직 무엇을 모르는가"**를
기록하고 검증하는 PyTorchKR 오픈소스 프로젝트입니다.

KODFC는 데이터셋에 점수나 순위를 매기지 않습니다. 대신 접근·이용 조건, 문서화 수준, 데이터
구조, 확인된 품질 신호, PyTorch 활용 가능성, 권장 활용처와 한계를 **근거와 검토 범위와 함께**
기록합니다.

> **현재 상태 (2026-09-26): `v0.1` 개발 snapshot.** 검증·조회 도구는 로컬 검증을 통과했지만,
> 카탈로그 3건과 카드 2건이 모두 자동화 보조 초안이고 사람 검토를 거쳐 목표로 인정된 콘텐츠는
> 아직 없습니다. 게시된 릴리스, 공식 remote, 담당 owner도 없습니다.
> 자세한 내용은 [로드맵 구현 상태](docs/roadmap-status.md)와 [현재 작업](docs/current-work.md)을 봅니다.

2026-10-13 검증 기준, 관측한 공식 공개 목록을 정규화한 1,311,579개 항목을 514개 로컬 snapshot으로
기존 MCP에 연결하는 [목록 수집·에이전트 PoC](docs/public-inventory-poc.md)를 추가했습니다.
KOSIS 통계표 290,489개와 국가포털 연계 목록 일부 263,853개를 포함합니다.

[공공데이터포털 9월 전체 배포 목록](reports/inventory/2026-10-13-national-monthly-export-20260930.json) 98,738개를 별도 조회본으로 검증하고 신규3개를 추가했습니다. [통합 보고서261](reports/inventory/2026-10-13-44.json)는 **1,311,579개 항목·514개 snapshot·182개 활성 출처**입니다. 광주 공식 ID 관계 누적55,000건을 확인했으며, 남은102,574건과 전국 현재 전수성은 미완료입니다.

이전 [충남 올담 공개 목록](reports/inventory/2026-10-11-chungnam-public-catalog.json) **4,167개**를 새 출처로 추가했습니다. 공공 4,125개·민간 공개 메타데이터 42개이며 홈 표시 건수와 일치합니다. [통합 보고서185](reports/inventory/2026-10-11-15.json)는 **1,295,369개 항목·450개 snapshot·140개 활성 출처**입니다. 새 전체 MCP 객체와 명시 이용 제한을 대조했고 [44개 서버 설정](data/preview/2026-10-11/chungnam-public-catalog/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 당시 남았던 별도 API 목록 대조는 위 후속 검증으로 보완했습니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [세종 세담터 공개 목록](reports/inventory/2026-10-11-sejong-public-catalog.json) **487개**를 새 출처로 추가했습니다. 전체·파일 탭의 각 487개가 같고 Open API 18개는 그 부분집합입니다. [통합 보고서184](reports/inventory/2026-10-11-14.json)는 **1,291,202개 항목·449개 snapshot·139개 활성 출처**입니다. 신규 전체 MCP 객체와 API 18개의 요청변수 18개·응답 필드 306개 명세를 대조했고 [43개 서버 설정](data/preview/2026-10-11/sejong-public-catalog/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [광주 목록 밖 공개 API 명세](reports/inventory/2026-10-11-gwangju-public-api-gap.json) **1개**를 추가했습니다. [통합 보고서183](reports/inventory/2026-10-11-13.json)는 **1,290,715개 항목·448개 snapshot·138개 활성 출처**입니다. `getStcompany`의 요청변수 3개·응답 필드 9개를 MCP 반환에서 파싱해 원문과 대조했고, [42개 서버 설정](data/preview/2026-10-11/gwangju-public-api-gap/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 광주 합집합은 158,105개이며 직전 홈페이지 표시와의 산술 차이 18개는 원인 미확인입니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [광주 공개 목록 순회 종료와 선두 보완](reports/inventory/2026-10-11-gwangju-public-from1362.json)으로 **22,009개**를 추가했습니다. [통합 보고서182](reports/inventory/2026-10-11-12.json)는 **1,290,714개 항목·447개 snapshot·138개 활성 출처**입니다. 신규 전체 MCP 반환과 [41개 서버 설정](data/preview/2026-10-11/gwangju-public-from1362/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 광주는 1,582페이지의 마지막 4행까지 순회했고 첫 페이지 신규 7개를 보완해 관측 합집합 158,104개를 확보했습니다. 홈페이지 표시 158,123개와의 19개 차이는 원인 미확인입니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [광주 공개 목록 1,202~1,361페이지](reports/inventory/2026-10-11-gwangju-public-from1202.json)에서 **16,000개**를 추가했습니다. [통합 보고서181](reports/inventory/2026-10-11-11.json)는 **1,268,705개 항목·442개 snapshot·138개 활성 출처**입니다. 신규 전체 MCP 반환과 [36개 서버 설정](data/preview/2026-10-11/gwangju-public-from1202/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 이번 구간에는 중복 ID가 없으며 광주 누적은 136,100관측 행·136,095고유 ID입니다. 다음 미수집 구간은 1,362페이지입니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [광주 공개 목록 1,001~1,201페이지](reports/inventory/2026-10-11-gwangju-public-from1001.json)에서 중복 3행을 제외한 **20,097개**를 추가했습니다. [통합 보고서180](reports/inventory/2026-10-11-10.json)는 **1,252,705개 항목·438개 snapshot·138개 활성 출처**입니다. 신규 전체 MCP 반환과 [32개 서버 설정](data/preview/2026-10-11/gwangju-public-from1001/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 광주는 누적 120,100관측 행·120,095고유 ID이며 다음 미수집 구간은 1,202페이지입니다. 직접 조회 화면의 제목 잘림을 기록했고, 100개 표시 UI 복구 후 1,201페이지 전체 메타데이터 일치를 확인했습니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [광주 공개 목록 501~1,000페이지](reports/inventory/2026-10-11-gwangju-public-pages501-1000.json)에서 **49,999개**를 추가했습니다. [통합 보고서179](reports/inventory/2026-10-11-9.json)는 **1,232,608개 항목·433개 snapshot·138개 활성 출처**입니다. 신규 전체 MCP 반환과 [27개 서버 설정](data/preview/2026-10-11/gwangju-public-pages501-1000/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 광주는 누적 100,000관측 행·99,998고유 ID이며 다음 수집은 1,001페이지입니다. 목록 분모·동일 시점 전수성은 미확인이고 전국 전수·원천 파일·범용 모델 연결도 미완료입니다.

이전 [광주 공개 목록 51~500페이지](reports/inventory/2026-10-11-gwangju-public-continuation.json)에서 **44,999개**를 추가했습니다. [통합 보고서178](reports/inventory/2026-10-11-8.json)는 **1,182,609개 항목·423개 snapshot·138개 활성 출처**입니다. 신규 전체 MCP 반환과 [17개 서버 설정](data/preview/2026-10-11/gwangju-public-continuation/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 광주는 누적 50,000관측 행·49,999고유 ID이며 다음 수집은 501페이지입니다. 목록 분모·동일 시점 전수성은 미확인이고 전국 전수·원천 파일·범용 모델 연결도 미완료입니다.

이전 [광주 공개 목록 첫 50페이지](reports/inventory/2026-10-11-gwangju-public-first50.json)의 **5,000개**를 추가했습니다. [통합 보고서177](reports/inventory/2026-10-11-7.json)는 **1,137,610개 항목·414개 snapshot·138개 활성 출처**입니다. 신규 전체 MCP 반환과 [8개 서버 설정](data/preview/2026-10-11/gwangju-public-first50/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 광주 포털의 다음 수집은 51페이지이며, 홈페이지 표시 158,116개가 목록 분모와 같은지는 미확인입니다. 전국 전수·원천 파일·범용 모델 연결은 미완료입니다.

이전 [경기데이터드림 공개 목록](reports/inventory/2026-10-11-gyeonggi-public-catalog.json) **2,268개**를 추가했습니다. 데이터명순114페이지의 표시 수·고유 ID가 일치했고, AI학습31개 전부를 포함한 상세33개를 확인했습니다. [통합 보고서176](reports/inventory/2026-10-11-6.json)는 **1,132,610개 항목·413개 snapshot·137개 활성 출처**입니다. 신규 전체 MCP 반환과 [7개 서버 설정](data/preview/2026-10-11/gyeonggi-public-catalog/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 공식 설명의 모델 입력 형식도 MCP로 조회하며, 실제 파일·모델 호환성과 전국 전수성은 미확인입니다.

이전 [KOSSDA 공개 목록](reports/inventory/2026-10-11-kossda-public-catalog.json)에서 **3,847개**를 추가했습니다. 양적/질적 DB의 전체 자료 보기39페이지에서 표시 수·고유 ID·유형별 건수가 일치했고, 첫·마지막 재조회와 상세6개를 대조했습니다. [통합 보고서175](reports/inventory/2026-10-11-5.json)는 **1,130,342개 항목·412개 snapshot·136개 활성 출처**입니다. 신규 전체 MCP 반환과 [6개 서버 설정](data/preview/2026-10-11/kossda-public-catalog/mcp-host.with-inventory-index.example.json)의 동시 조회를 검증했습니다. 자료의 공개유형은 이용허락과 구분하며, 전국 전수·원천 파일·범용 모델 적합성은 미완료입니다.

이전 [SME 기존 참조12개 점검](reports/inventory/2026-10-11-sme-legacy-link-review.json)에서는 기존 제목 검색이 모두0건이었고, 상세 페이지는 빈 제목과 로딩 안내를 보였습니다. 정상 대조군2개는 상세가 열렸습니다. 삭제·권한·오류 원인은 미확인으로 두고, 관측 내용을 [별도 MCP 검토본](data/preview/2026-10-11/sme-legacy-link-review/mcp-host.example.json)에 연결했습니다. 기존 교통포털 ID12개와 중복되므로 주1,126,495개 합계에는 더하지 않습니다. 전체12개 반환 객체를 검증했습니다.

[SME 누락 상세 보완](reports/inventory/2026-10-11-sme-display-gap.json)에서 교통 포털이 연결한 **건축물대장 부속지번**의 공식 상세를 확보했습니다. SME의 주 메타데이터는 692개, 별도 모델 설명 2개를 합하면 694개로 표시 수와 일치합니다. 이전 전체 목록 693개에 없던 항목이며, 이번 빅밸류 목록의 225개/표시 226개와 정확한 제목 검색의 카드 0개/표시 1개 차이를 확인했습니다. 신규1개를 더한 [통합 보고서174](reports/inventory/2026-10-11-4.json)는 **1,126,495개 항목·411개 snapshot·135개 활성 출처**입니다. [5개 서버 설정](data/preview/2026-10-11/sme-display-gap/mcp-host.with-inventory-index.example.json)의 전체 건수와 제목 검색7개 객체를 검증했으며, 현재 전국 전수성·원천 수집·범용 모델 적합성은 미확인입니다.

이전 [DataON 현재 목록 순회 점검](reports/inventory/2026-10-11-dataon-current-census-probe.json)에서는 등록일·생성일 순으로 각각 첫 20페이지(1,000행)를 확인했습니다. 고유 ID는 각각 999개·945개로 두 정렬 모두 페이지 간 중복이 있었습니다. 중복 및 페이지 첫·끝 ID의 합집합 127개는 기존 목록과 MCP 반환 객체가 일치했습니다. DataON 과거 합집합 45,864개와 주 1,126,494개는 유지하며 현재 전수성은 미확인입니다.

[원윈도우 상세 차이 확인](reports/inventory/2026-10-11-onewindow-detail-gaps.json)에서는 기존 2,026개 ID를 조회해 공개 상세 2,026개를 [별도 MCP 조회본](data/preview/2026-10-11/onewindow-detail-gaps/mcp-host.example.json)으로 연결했습니다. 현재 검색에 없는 과거 ID 중 1,513개의 상세가 열렸고, 검색·상세 제목 차이는 2개였습니다. 이용조건 표시가 원문과 다른 3건도 기록했습니다. 전체 반환값을 검증했으며 주 합계 1,126,494개는 유지합니다.

[원윈도우 현재 검색 인덱스](reports/inventory/2026-10-11-onewindow-current-index.json)의 134,403개 목록을 끝까지 수집했습니다. 고유 ID·분모·정렬과 첫 페이지 재검사가 일치하며, 353개 신규 ID를 더한 [통합 보고서173](reports/inventory/2026-10-11-3.json)의 과거 합집합은 1,126,494개입니다. 현재 원윈도우 목록은 [별도 단일 MCP 서버](data/preview/2026-10-11/onewindow-current-sqlite/mcp-host.example.json)에서 조회합니다. 기존 제목과 문자열이 다른 158개(앞뒤 공백만 다른 131개·공백 제거 후에도 다른 27개), 이번 검색에 없는 과거 ID 1,513개를 구분했고, 검색 인덱스와 상세 화면의 불일치도 보존했습니다. 현재 조회본을 주 합계에 다시 더하지 않습니다.

이전 [원윈도우 후속 수집·원문 대조](reports/inventory/2026-10-11-onewindow-origin-relations.json)에서 신규 36개를 추가한 [통합 보고서172](reports/inventory/2026-10-11-2.json)를 만들었습니다. 원윈도우 누적은 135,563개입니다. 최신순 305개 ID와 전출입 검색 88행(고유 87개), 검색에는 없지만 상세가 열리는 울산 항목을 확인했습니다. 기존 항목 5개의 원문 연결 근거는 별도 조회본으로 보존합니다. [세 서버 연결 설정](data/preview/2026-10-11/onewindow-current-delta/mcp-host.with-inventory-index.example.json)에서 전체 1,126,141개 건수를 검증했습니다. 당시에는 10월 3일 등록 경계에 도달하지 못했으며, 위 현재 인덱스 전체 관측에서 경계를 확인했습니다.

이전 [KADX 인구 검색 후속 수집](reports/inventory/2026-10-11-kadx-population-search.json)으로 신규 메타데이터 365개를 추가했습니다. 99페이지의 1,484행에서 고유 ID 1,060개를 확인했고, 기존 695개는 표시값이 같아 제외했습니다. [통합 보고서171](reports/inventory/2026-10-11.json)은 135개 활성 출처를 포함합니다. 신규 365개 전체 MCP 반환과 기존 통합 색인·추가 서버의 인구 검색 1,337개를 대조했습니다. [두 서버 연결 설정](data/preview/2026-10-11/kadx-population-search/mcp-host.with-inventory-index.example.json)은 전체 1,126,105건에 접근하며, 이전 SQLite 색인은 1,125,740건의 고정본으로 보존합니다. 검색 결과·전국 전수성은 아직 미확인입니다.

[DataON 산림·생태원 후속 대조](reports/inventory/2026-10-10-dataon-forest-ecobank-gap.json)에서 남은 산림 7개·생태원 1개를 추가했습니다. DataON 누적 45,864개와 39개 제공처별 ID 합집합이 모두 화면 표시 건수와 일치합니다. [통합 보고서170](reports/inventory/2026-10-10-60.json)의 활성 출처는 135개이며, 신규 8개 전체 MCP 반환을 대조했습니다. 서로 다른 시점의 관측을 합한 결과이므로 현재 전수성과 원천 파일 수집 완료를 뜻하지 않습니다.

407개 snapshot의 1,125,740건을 **한 로컬 stdio MCP 서버**에서 조회하는 색인도 구현했습니다. [검증 보고서](reports/inventory/2026-10-10-inventory-index-poc.json)와 [생성·실행 방법](docs/mcp-preview.md#단일-서버에서-수집-목록-검색)을 참고하세요. 기존 여섯 도구와 조회 응답을 유지하며, 원천 데이터·모델 실행은 별도 범위입니다.

2026-10-09에는 [KOSIS 실제 통계·로컬 CPU PoC](examples/kosis-population/README.md)를 추가했습니다. 공식 CSV1개(36개월)를 확보해 MCP에서 출처를 조회하고, 전국 총인구24개월 학습·12개월 평가를 실행했습니다. [실행 근거](reports/inventory/2026-10-09-kosis-population-cpu-poc.json)에 입력 지문·화면 대조·결과를 기록했습니다. 이 실험은 전국 목록 전수 수집이나 다른 데이터의 모델 적합성을 뜻하지 않습니다.
[KAMP 공개 목록](reports/inventory/2026-10-09-kamp-public-catalog.json)은 무료50·실증100·지역135개, 총285개를 추가했습니다. 33페이지의 표시 건수·목록별 ID를 대조하고 전체285개 MCP 반환을 확인했습니다.
2026-10-10에는 [제조데이터 라이브러리](reports/inventory/2026-10-10-kamp-library.json)의 공개 상품189개를 더해 [통합 보고서111](reports/inventory/2026-10-10.json)을 만들었습니다. 활성 출처는127개입니다. 상품 목록에는 민간 유료 데이터·코드 상품이 포함되며 원천 파일 구매·다운로드와 이용허락은 미확인입니다. [AI스퀘어 서비스 설명4개](reports/inventory/2026-10-10-kamp-aisquare-services.json)는 별도 MCP 조회로 연결하고 주 합계에서 제외했습니다. CNC 개요의 프레스 설명 중복과 살균기 온도 표기의 불일치를 기록했습니다.
지오빅데이터는 먼저 논문·보고서 데이터40개·조사2개·탐사91개를 수집했고, [나머지 세 분류](reports/inventory/2026-10-10-kigam-remaining-catalog.json)의 시료1,754개·시료분석747개·지질자원주제도856개도 추가했습니다. 관측한 데이터 필터6개의 총3,490개를 확보해 [통합 보고서113](reports/inventory/2026-10-10-3.json)은 991,491개 항목·128개 활성 출처가 됐습니다. 신규3,357개 전체 MCP 반환이 저장 내용과 일치했습니다. 이 중134개는 기존 DataCite 항목과 같은 공식 URL을 참조하며, 자동 병합하지 않았습니다.
[ETRI DATA 목록69개](reports/inventory/2026-10-10-etri-public-catalog.json)와 상세 메타데이터를 더해 [통합 보고서114](reports/inventory/2026-10-10-4.json)는 129개 활성 출처가 됐습니다. [MODEL 메뉴의 설명4개](reports/inventory/2026-10-10-etri-model-descriptions.json)는 별도 MCP 목록으로 연결했습니다. 데이터69개·모델 설명4개 모두 전체 반환을 검증했으며, 실제 모델 파일·실행·데이터 호환성은 미확인입니다.
[KADX 세 메뉴의 공개 메타데이터2,124개](reports/inventory/2026-10-10-kadx-public-catalog.json)를 더한 [통합 보고서115](reports/inventory/2026-10-10-5.json)는 활성 출처132개입니다. 상품785·공공 연계1,329·패키지10개 전체 MCP 반환을 대조했습니다. 공공 링크1,328개는 기존 MAFRA와 같은 주소이며, 패키지의 공식 결합 대상23개는 별도 관계로 기록했습니다. 타분야 연계8,956페이지 중 처음·마지막만 관측해 전체 수집을 이어가야 합니다.
[KADX 타분야 목록의 부분 관측](reports/inventory/2026-10-10-kadx-other-first200.json)에서 고유 ID1,947개를 추가했습니다. [통합 보고서116](reports/inventory/2026-10-10-6.json)은 활성 출처133개입니다. 200페이지 상태의3,000행 중1,053개는 반복 관측이며 구간 전수성은 미확인입니다. 신규 전체 MCP 반환을 대조했고 원윈도우와 ID가 같은1,922개는 자동 병합 없이 연결 후보로 기록했습니다.
[KADX 후속201–400페이지 관측](reports/inventory/2026-10-10-kadx-other-next200.json)에서는 이전60개와 일치하는 항목을 제외한1,942개를 추가했습니다. [통합 보고서117](reports/inventory/2026-10-10-7.json)은997,573개 항목·356개 snapshot·133개 활성 출처입니다. KADX 타분야 누적 관측은6,000행·3,889고유 ID이며, 페이지 중복 때문에 구간 전수성은 미확인입니다.
[KADX 401–600페이지 관측](reports/inventory/2026-10-10-kadx-other-third200.json)에서 기존58개를 제외한1,870개를 추가했습니다. [통합 보고서118](reports/inventory/2026-10-10-8.json)은999,443개 항목·357개 snapshot·133개 활성 출처입니다. 타분야 누적9,000관측 행·5,759고유 ID이며 구간 전수성은 미확인입니다. 신규1,870개 전체 MCP 반환을 검증했고, 기존 원윈도우와 같은 ID·제목은 연결 후보로 보존했습니다.
[KADX 601–800페이지 관측](reports/inventory/2026-10-10-kadx-other-fourth200.json)에서 기존24개를 제외한1,844개를 추가했습니다. [통합 보고서119](reports/inventory/2026-10-10-9.json)는1,001,287개 항목·358개 snapshot·133개 활성 출처입니다. 타분야 누적12,000관측 행·7,603고유 ID이며, 691페이지의 직전 페이지 반복도 기록했습니다. 신규 전체 MCP 반환과 라이프로그 공동 검색526개를 검증했습니다. 전국 전수와 독립 원천 수는 미확인입니다.
[KADX 801–1000페이지 관측](reports/inventory/2026-10-10-kadx-other-fifth200.json)에서 기존79개를 제외한1,902개를 추가했습니다. [통합 보고서120](reports/inventory/2026-10-10-10.json)은1,003,189개 항목·359개 snapshot·133개 활성 출처입니다. 타분야 누적15,000관측 행·9,505고유 ID이며, 마지막 페이지 표시가8,956에서8,965로 바뀌었습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 1001–1200페이지 관측](reports/inventory/2026-10-10-kadx-other-sixth200.json)에서 기존43개를 제외한1,920개를 추가했습니다. [통합 보고서121](reports/inventory/2026-10-10-11.json)은1,005,109개 항목·360개 snapshot·133개 활성 출처입니다. 타분야 누적18,000관측 행·11,425고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 1201–1400페이지 관측](reports/inventory/2026-10-10-kadx-other-seventh200.json)에서 기존5개를 제외한2,126개를 추가했습니다. [통합 보고서122](reports/inventory/2026-10-10-12.json)은1,007,235개 항목·361개 snapshot·133개 활성 출처입니다. 타분야 누적21,000관측 행·13,551고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 1401–1600페이지 관측](reports/inventory/2026-10-10-kadx-other-eighth200.json)에서 기존24개를 제외한1,958개를 추가했습니다. [통합 보고서123](reports/inventory/2026-10-10-13.json)은1,009,193개 항목·362개 snapshot·133개 활성 출처입니다. 타분야 누적24,000관측 행·15,509고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 1601–1800페이지 관측](reports/inventory/2026-10-10-kadx-other-ninth200.json)에서 기존76개를 제외한2,105개를 추가했습니다. [통합 보고서124](reports/inventory/2026-10-10-14.json)은1,011,298개 항목·363개 snapshot·133개 활성 출처입니다. 타분야 누적27,000관측 행·17,614고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 1801–2000페이지 관측](reports/inventory/2026-10-10-kadx-other-tenth200.json)에서 기존377개를 제외한1,796개를 추가했습니다. [통합 보고서125](reports/inventory/2026-10-10-15.json)은1,013,094개 항목·364개 snapshot·133개 활성 출처입니다. 타분야 누적30,000관측 행·19,410고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 2001–2200페이지 관측](reports/inventory/2026-10-10-kadx-other-eleventh200.json)에서 기존206개를 제외한2,147개를 추가했습니다. [통합 보고서126](reports/inventory/2026-10-10-16.json)은1,015,241개 항목·365개 snapshot·133개 활성 출처입니다. 타분야 누적33,000관측 행·21,557고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 2201–2400페이지 관측](reports/inventory/2026-10-10-kadx-other-twelfth200.json)에서 기존428개를 제외한2,027개를 추가했습니다. [통합 보고서127](reports/inventory/2026-10-10-17.json)은1,017,268개 항목·366개 snapshot·133개 활성 출처입니다. 타분야 누적36,000관측 행·23,584고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 2401–2600페이지 관측](reports/inventory/2026-10-10-kadx-other-thirteenth200.json)에서 기존1001개를 제외한1,433개를 추가했습니다. [통합 보고서128](reports/inventory/2026-10-10-18.json)은1,018,701개 항목·367개 snapshot·133개 활성 출처입니다. 타분야 누적39,000관측 행·25,017고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 2601–2800페이지 관측](reports/inventory/2026-10-10-kadx-other-fourteenth200.json)에서 기존30개를 제외한2,664개를 추가했습니다. [통합 보고서129](reports/inventory/2026-10-10-19.json)은1,021,365개 항목·368개 snapshot·133개 활성 출처입니다. 타분야 누적42,000관측 행·27,681고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 2801–3000페이지 관측](reports/inventory/2026-10-10-kadx-other-fifteenth200.json)에서 기존428개를 제외한2,196개를 추가했습니다. [통합 보고서130](reports/inventory/2026-10-10-20.json)은1,023,561개 항목·369개 snapshot·133개 활성 출처입니다. 타분야 누적45,000관측 행·29,877고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 3001–3200페이지 관측](reports/inventory/2026-10-10-kadx-other-sixteenth200.json)에서 기존25개를 제외한2,563개를 추가했습니다. [통합 보고서131](reports/inventory/2026-10-10-21.json)은1,026,124개 항목·370개 snapshot·133개 활성 출처입니다. 타분야 누적48,000관측 행·32,440고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 3201–3400페이지 관측](reports/inventory/2026-10-10-kadx-other-seventeenth200.json)에서 기존95개를 제외한2,757개를 추가했습니다. [통합 보고서132](reports/inventory/2026-10-10-22.json)은1,028,881개 항목·371개 snapshot·133개 활성 출처입니다. 타분야 누적51,000관측 행·35,197고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 3401–3600페이지 관측](reports/inventory/2026-10-10-kadx-other-eighteenth200.json)에서 기존192개를 제외한2,535개를 추가했습니다. [통합 보고서133](reports/inventory/2026-10-10-23.json)은1,031,416개 항목·372개 snapshot·133개 활성 출처입니다. 타분야 누적54,000관측 행·37,732고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 3601–3800페이지 관측](reports/inventory/2026-10-10-kadx-other-nineteenth200.json)에서 기존294개를 제외한2,546개를 추가했습니다. [통합 보고서134](reports/inventory/2026-10-10-24.json)은1,033,962개 항목·373개 snapshot·133개 활성 출처입니다. 타분야 누적57,000관측 행·40,278고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 3801–4000페이지 관측](reports/inventory/2026-10-10-kadx-other-twentieth200.json)에서 기존580개를 제외한2,223개를 추가했습니다. [통합 보고서135](reports/inventory/2026-10-10-25.json)은1,036,185개 항목·374개 snapshot·133개 활성 출처입니다. 타분야 누적60,000관측 행·42,501고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 4001–4200페이지 관측](reports/inventory/2026-10-10-kadx-other-twentyfirst200.json)에서 기존471개를 제외한2,309개를 추가했습니다. [통합 보고서136](reports/inventory/2026-10-10-26.json)은1,038,494개 항목·375개 snapshot·133개 활성 출처입니다. 타분야 누적63,000관측 행·44,810고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 4201–4400페이지 관측](reports/inventory/2026-10-10-kadx-other-twentysecond200.json)에서 기존535개를 제외한2,296개를 추가했습니다. [통합 보고서137](reports/inventory/2026-10-10-27.json)은1,040,790개 항목·376개 snapshot·133개 활성 출처입니다. 타분야 누적66,000관측 행·47,106고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 4401–4600페이지 관측](reports/inventory/2026-10-10-kadx-other-twentythird200.json)에서 기존836개를 제외한2,048개를 추가했습니다. [통합 보고서138](reports/inventory/2026-10-10-28.json)은1,042,838개 항목·377개 snapshot·133개 활성 출처입니다. 타분야 누적69,000관측 행·49,154고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 4601–4800페이지 관측](reports/inventory/2026-10-10-kadx-other-twentyfourth200.json)에서 기존874개를 제외한2,025개를 추가했습니다. [통합 보고서139](reports/inventory/2026-10-10-29.json)은1,044,863개 항목·378개 snapshot·133개 활성 출처입니다. 타분야 누적72,000관측 행·51,179고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 4801–5000페이지 관측](reports/inventory/2026-10-10-kadx-other-twentyfifth200.json)에서 기존972개를 제외한1,871개를 추가했습니다. [통합 보고서140](reports/inventory/2026-10-10-30.json)은1,046,734개 항목·379개 snapshot·133개 활성 출처입니다. 타분야 누적75,000관측 행·53,050고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 5001–5200페이지 관측](reports/inventory/2026-10-10-kadx-other-twentysixth200.json)에서 기존602개를 제외한2,194개를 추가했습니다. [통합 보고서141](reports/inventory/2026-10-10-31.json)은1,048,928개 항목·380개 snapshot·133개 활성 출처입니다. 타분야 누적78,000관측 행·55,244고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 5201–5400페이지 관측](reports/inventory/2026-10-10-kadx-other-twentyseventh200.json)에서 기존693개를 제외한2,233개를 추가했습니다. [통합 보고서142](reports/inventory/2026-10-10-32.json)은1,051,161개 항목·381개 snapshot·133개 활성 출처입니다. 타분야 누적81,000관측 행·57,477고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 5401–5600페이지 관측](reports/inventory/2026-10-10-kadx-other-twentyeighth200.json)에서 기존1008개를 제외한1,867개를 추가했습니다. [통합 보고서143](reports/inventory/2026-10-10-33.json)은1,053,028개 항목·382개 snapshot·133개 활성 출처입니다. 타분야 누적84,000관측 행·59,344고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 5601–5800페이지 관측](reports/inventory/2026-10-10-kadx-other-twentyninth200.json)에서 기존1185개를 제외한1,651개를 추가했습니다. [통합 보고서144](reports/inventory/2026-10-10-34.json)은1,054,679개 항목·383개 snapshot·133개 활성 출처입니다. 타분야 누적87,000관측 행·60,995고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 5801–6000페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtieth200.json)에서 기존1180개를 제외한1,617개를 추가했습니다. [통합 보고서145](reports/inventory/2026-10-10-35.json)은1,056,296개 항목·384개 snapshot·133개 활성 출처입니다. 타분야 누적90,000관측 행·62,612고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 6001–6200페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtyfirst200.json)에서 기존1283개를 제외한1,551개를 추가했습니다. [통합 보고서146](reports/inventory/2026-10-10-36.json)은1,057,847개 항목·385개 snapshot·133개 활성 출처입니다. 타분야 누적93,000관측 행·64,163고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 6201–6400페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtysecond200.json)에서 기존1191개를 제외한1,612개를 추가했습니다. [통합 보고서147](reports/inventory/2026-10-10-37.json)은1,059,459개 항목·386개 snapshot·133개 활성 출처입니다. 타분야 누적96,000관측 행·65,775고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 6401–6600페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtythird200.json)에서 기존1482개를 제외한1,271개를 추가했습니다. [통합 보고서148](reports/inventory/2026-10-10-38.json)은1,060,730개 항목·387개 snapshot·133개 활성 출처입니다. 타분야 누적99,000관측 행·67,046고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 6601–6800페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtyfourth200.json)에서 기존1353개를 제외한1,413개를 추가했습니다. [통합 보고서149](reports/inventory/2026-10-10-39.json)은1,062,143개 항목·388개 snapshot·133개 활성 출처입니다. 타분야 누적102,000관측 행·68,459고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 6801–7000페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtyfifth200.json)에서 기존1110개를 제외한1,675개를 추가했습니다. [통합 보고서150](reports/inventory/2026-10-10-40.json)은1,063,818개 항목·389개 snapshot·133개 활성 출처입니다. 타분야 누적105,000관측 행·70,134고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 7001–7200페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtysixth200.json)에서 기존1192개를 제외한1,569개를 추가했습니다. [통합 보고서151](reports/inventory/2026-10-10-41.json)은1,065,387개 항목·390개 snapshot·133개 활성 출처입니다. 타분야 누적108,000관측 행·71,703고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 7201–7400페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtyseventh200.json)에서 기존1300개를 제외한1,399개를 추가했습니다. [통합 보고서152](reports/inventory/2026-10-10-42.json)은1,066,786개 항목·391개 snapshot·133개 활성 출처입니다. 타분야 누적111,000관측 행·73,102고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 7401–7600페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtyeighth200.json)에서 기존1622개를 제외한990개를 추가했습니다. [통합 보고서153](reports/inventory/2026-10-10-43.json)은1,067,776개 항목·392개 snapshot·133개 활성 출처입니다. 타분야 누적114,000관측 행·74,092고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 7601–7800페이지 관측](reports/inventory/2026-10-10-kadx-other-thirtyninth200.json)에서 기존1684개를 제외한1025개를 추가했습니다. [통합 보고서154](reports/inventory/2026-10-10-44.json)은1,068,801개 항목·393개 snapshot·133개 활성 출처입니다. 타분야 누적117,000관측 행·75,117고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 7801–8000페이지 관측](reports/inventory/2026-10-10-kadx-other-fortieth200.json)에서 기존1476개를 제외한1212개를 추가했습니다. [통합 보고서155](reports/inventory/2026-10-10-45.json)은1,070,013개 항목·394개 snapshot·133개 활성 출처입니다. 타분야 누적120,000관측 행·76,329고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 8001–8200페이지 관측](reports/inventory/2026-10-10-kadx-other-fortyfirst200.json)에서 기존142개를 제외한2392개를 추가했습니다. [통합 보고서156](reports/inventory/2026-10-10-46.json)은1,072,405개 항목·395개 snapshot·133개 활성 출처입니다. 타분야 누적123,000관측 행·78,721고유 ID이며 마지막 페이지 표시는8,965로 유지됐습니다. 신규 전체 MCP 반환을 검증했고 현재 전국·구간 전수성은 미확인입니다.
[KADX 8201–8965페이지 관측](reports/inventory/2026-10-10-kadx-other-final765.json)에서 기존926개를 제외한6780개를 추가했습니다. [통합 보고서157](reports/inventory/2026-10-10-47.json)은1,079,185개 항목·396개 snapshot·133개 활성 출처입니다. 타분야 누적134,472관측 행·85,501고유 ID이며 1~8,965번 페이지를 모두 관측했습니다. 신규 전체 MCP 반환을 검증했습니다. 페이지 내용 변동으로 전국·구간 전수성은 미확인입니다.
[ETRI API·VDI 공개 설명](reports/inventory/2026-10-10-etri-api-vdi-descriptions.json)26개를 별도 MCP snapshot으로 연결했습니다. API20개의 문서 입력·출력 계약 조회 PoC를 검증했습니다. [통합 보고서158](reports/inventory/2026-10-10-48.json)의 주 합계는1,079,185개·396개 snapshot으로 유지하며, 서비스 설명26개는 별도입니다. 실제 API·모델 실행과 데이터 적합성은 미검증입니다.
[SME 후속 수집](reports/inventory/2026-10-10-sme-remaining-details.json)으로 남은 상세464개를 확보했습니다. 실제 목록693개는 주 상세691개와 별도 모델 설명2개로 모두 근거가 연결됐습니다. [통합 보고서161](reports/inventory/2026-10-10-51.json)은 주1,079,876개 항목·398개 snapshot·134개 활성 출처를 유지합니다. [AI스퀘어 솔루션 설명54개](reports/inventory/2026-10-10-aisquare-solution-descriptions.json)는 별도 MCP 목록으로 추가했고, 제조 데이터와 ‘사출’ 검색24건·4건을 검증했습니다. 표시694와1개 차이가 남아 있으며 전국 전수 수집은 미완료입니다.
EcoBank DOI 공개 목록1,055개를 추가하고, 전체 MCP 반환 객체를 검증했습니다. 연구자료917개·학술지 메뉴138개입니다.
K-GeoP의 공개 목록177행을 176개 고유 ID로 연결했습니다. 같은 ID의 시스템별2행은 별도 관계로 보존했습니다.
K-GeoP 레이어2,857개도 공식 엑셀과 대조해 추가했습니다.
확보된 부모176개의 [부모-레이어 관계](reports/inventory/2026-10-05-kgeop-parent-layer-relations.json)1,270건을 대조하고 양방향 MCP 조회 PoC를 검증했습니다.
민간개방목록658개는 기존 브이월드 ID와 대응하며, [후속 메타데이터 MCP 미리보기](reports/inventory/2026-10-05-kgeop-open-metadata.json)로 연결했습니다. 주 집계에는 다시 더하지 않습니다.
한국극지데이터센터의 연구 데이터 목록32페이지·3,116개 고유 ID를 추가하고 전체 MCP 반환값을 대조했습니다.
[KPDC 묶음 관계 PoC](reports/inventory/2026-10-05-kpdc-collections.json)는 묶음4개·구성원71개의 양방향 MCP 조회를 검증했습니다. 주 합계에는 다시 더하지 않습니다.
[KPDC 연결 과학자료 미리보기](reports/inventory/2026-10-05-kpdc-science-services.json)는 유전체 프로젝트7개·운석373개·암석 URL2,383개 참조를 별도로 연결합니다. 2,763개 전체 MCP 반환값을 대조했으며 주 합계에서 제외합니다.
[KVH 표본 목록 후속 수집](reports/inventory/2026-10-05-kpdc-kvh-catalog.json)도 표시3,774건·189쪽 전체를 대조하고 별도 MCP 참조로 검증했습니다. 주 목록 합계에는 더하지 않습니다.
[KPDC 통합 KVH 목록](reports/inventory/2026-10-05-kpdc-kvh-integrated.json)3,772개도 별도로 수집·검증했습니다. 직접 목록과의 건수 차이는 미해명이며, 공식 상세 링크로 확인한 대응3개를 보존했습니다.
[KAOS 관측자료 검색 참조](reports/inventory/2026-10-05-kpdc-kaos-catalog.json)는 공개16개 연도·19개 항차의 선택 조합408개를 별도 MCP로 검증했습니다. [PAMC 균주 목록](reports/inventory/2026-10-05-kpdc-pamc-catalog.json)1,101쪽·22,011참조도 수집하고 별도3개 snapshot의 전체 MCP 반환값을 대조했습니다. 주 합계에는 더하지 않습니다.
초기 통합의 [보고서98](reports/inventory/2026-10-06-21.json)는 국가포털 신규3개와 식의약3개·국가유산 에셋5개 보완을 반영해 전체335개 snapshot으로 연결합니다. 식의약 관측603개·국가유산 공개 HTML의 에셋2883개를 검색할 수 있습니다. 조사 화면의 인증 제한과 에셋5개의 UI 미연결 상태를 응답에 명시하고, 앞서 ID1048의 요청 변수3개·열6개 참조 카드도 유지합니다. 현재 포털 전수·원천 데이터·모델 실행은 미검증입니다.
[해양 통합 메타데이터 목록](reports/inventory/2026-10-07-vadahub-metadata-graph-v16.json)은 18,757개·17개 로컬 MCP snapshot입니다. [MEIS 조사 필터](reports/inventory/2026-10-07-meis-survey-filter-metadata-v2.json)는 4개 화면·15개 탭의 네 종류 필터 60개에서 선택지 189개를 수집했습니다. [서비스 16개](reports/inventory/2026-10-07-meis-service-references-v4.json) 전체 MCP 반환을 대조했고, 4개를 보강하며 12개는 유지했습니다. 빈 응답 21개는 미평가로 보존하며 선택지를 데이터셋 수에 더하지 않습니다.

[기능 문서 60건](reports/inventory/2026-10-07-ulsan-api-operation-documents.json)의 입력 182개·출력 898개 항목 정의를 수집했습니다. [기능 문서 조회 에이전트](docs/mcp-preview.md)는 데이터셋·기능 ID로 구조화된 JSON을 반환합니다. [60건 전체 검증](reports/inventory/2026-10-07-ulsan-api-agent-contracts.json)을 마쳤으며, 기존 카드 56개 중 17개를 보강했습니다. 실제 서비스·모델 실행과 모델 입력 매핑은 미평가입니다.

[표준 상세 38개](reports/inventory/2026-10-07-ulsan-standard-scope-metadata.json)의 제공범위·관련법령·소관기관 등 문서 필드 228개를 추가하고, 기존 필드 228개가 유지됨을 확인했습니다. [카드 56개](reports/inventory/2026-10-07-ulsan-standard-scope-cards.json)는 표준 38개를 보강하고 API 18개를 보존합니다. [주 목록 ID 전역 검사](reports/inventory/2026-10-09-primary-catalog-identity-audit.json)에서 987,527개 카탈로그 ID의 중복은 없었습니다. 서로 다른 ID의 원천 동일성은 미평가입니다.

[표준데이터 항목 정의 38개](reports/inventory/2026-10-09-standard-api-parameter-documents.json)의 입력 913개·출력 799개를 샘플 값 없이 보관했습니다. [읽기 전용 조회 PoC](docs/mcp-preview.md)는 기존 MCP 도구로 이 정의와 출처 근거를 반환합니다. [전체 투영 검증](reports/inventory/2026-10-09-standard-api-agent-contracts.json)을 마쳤으며 실제 API·모델 실행은 미평가입니다.

[미확보 포털 접근 재확인](reports/inventory/2026-10-09-unavailable-portal-access-review.json)은 진입점12곳 중 초기화면200 1곳·오류11곳을 기록했습니다. [AI Hub 공식 목록·파일 구조 경로](reports/inventory/2026-10-09-aihub-shell-metadata-access.json)도502로 메타데이터를 추가하지 못했습니다. 접근 실패를 빈 목록이나 서비스 전체 중단으로 해석하지 않습니다.

[국가 ID 후속 조사](reports/inventory/2026-10-09-national-held-7-resolution.json)는 이전 연결 오류7개를 모두404로 확인했습니다. 관측한 국가 연계 번호범위의 초기 후보13570개는 신규47개·404 13523개로 분류됐고 미요청·보류는0개입니다. 현재 전국 전수나 범위 밖 신규 항목 부재를 증명하지는 않습니다.
[수정일 관측 미리보기](reports/inventory/2026-10-06-national-klri-title-tenth64-updates.json)는 기존202개 ID의 이번 수정일 표시를 별도 MCP로 검증합니다. 주 합계에서 제외합니다.
[메타데이터 관측 미리보기](reports/inventory/2026-10-06-national-klri-title-eleventh64-updates.json)는 기존484개 ID의 이번 제목·수정일 표시를 별도 MCP로 검증합니다. 주 합계에서 제외합니다.
[법령 제목 관측 미리보기](reports/inventory/2026-10-06-national-klri-title-observations.json)는 기존30개 ID의 최신 제목 표시를 별도 MCP로 검증합니다. 주 합계에 중복 합산하지 않습니다.
[복수 제목 검색 검증](reports/inventory/2026-10-05-national-multi-title-probe.json)에서 세 조합의 ID 집합이 단일 조건의 교집합과 일치했습니다. 기존54개 MCP 반환도 대조했으며 목록 합계는 유지합니다.
[광주 제목 검증](reports/inventory/2026-10-05-national-gwangju-prefix.json)은 시간대 후보 검색을 포함해50회 조회·기존1,300개 MCP 반환을 대조했습니다. 신규 ID는 없었고 페이지 간 중복이 있어 현재 전수는 미확인입니다.
[기관 표기602개 검색 증거](reports/inventory/2026-10-06-national-provider-coverage-602.json)에 ‘펫온(문화)’를 추가했습니다. 세 정렬 모두 기존 ID94292와 일치했고 신규0개입니다. 전국·동일 시점 전수는 미확인입니다.
[기관 표기601개 검색 증거](reports/inventory/2026-10-06-national-provider-coverage-601.json)는 이전599개에 새 표기2개를 연결합니다. ‘경기도 과학기술과’·‘야담’은 날짜·조회·활용순 각각1건으로 기존 ID와 일치했습니다. 신규0개이며 목록987,484개·335개 snapshot을 유지합니다. 전국기관·현재 데이터 전수는 미확인입니다.
[상세·데이터명 검색 검증](reports/inventory/2026-10-05-national-detail-filter-probe.json)은 기존90개와 제공기관 미상1개의 MCP 반환을 대조했습니다. 신규 추가는 없으며, 단어가 포함된 제목이라도 검색 결과가 달라질 수 있음을 확인했습니다.
[100기관 검색](reports/inventory/2026-10-05-national-provider-100.json)은 240쪽의 7,939관측을 대조하고 신규332개 전체 MCP 반환을 확인했습니다. 현재 전수 여부는 미확인입니다.
[9기관 후속 검증](reports/inventory/2026-10-05-national-provider-nonpositive.json)은 142쪽의 5,478관측을 대조했습니다. 신규6개와 관측한 기존4,942개 전체의 MCP 반환을 확인했습니다.
[33기관 후속 수집](reports/inventory/2026-10-05-national-provider-rest.json)은 새237쪽과 재사용33쪽의 10,048관측을 대조하고 신규225개 전체 MCP 반환을 검증했습니다. 현재 전수 여부는 미확인입니다.
[6기관 후속 수집](reports/inventory/2026-10-05-national-provider-pages.json)은 새93쪽과 재사용6쪽의 3,851관측을 대조하고 신규177개 전체 MCP 반환을 검증했습니다. 중복 관측을 보존하며 전국 전수로 판정하지 않습니다.
[50개 기관 목록 대조](reports/inventory/2026-10-05-national-provider-audit.json)는 공식97쪽·3,835관측을 확인하고 신규153개 전체 MCP 반환을 검증했습니다. 국가공간정보센터25쪽·산림24쪽에도 중복이 있어 전수 판정은 유보합니다.
한국법제연구원 활용순1,601쪽을 대조해 신규107개를 추가하고 전체 MCP 반환값을 검증했습니다. 누적63,979개와 화면 표시64,014개의 차이는35개이며 현재 전수는 미확인입니다.
[현행 영문법령 목록](reports/inventory/2026-10-05-elaw-current-catalog.json)31쪽·3,063개 참조도 별도 MCP로 연결하고 전체 반환값을 대조했습니다. 법령 본문은 수집하지 않았으며 주 합계에서 제외합니다.
[연혁 영문법령 목록](reports/inventory/2026-10-05-elaw-history-catalog.json)도 209쪽의 고유 ID20,900개를 별도3개 snapshot으로 검증했습니다. 화면 표시20,840건과60건 차이가 나고210쪽은 첫 페이지를 반복해 전수 여부는 미확인입니다.
[환경 검색 보완](reports/inventory/2026-10-05-elaw-history-environment.json)에서 누락 ID304개를 찾아 전체 MCP 반환을 대조했습니다. 연혁 합집합은21,204개이며 기본20,900개가 전수가 아니었음을 확인했습니다. 확장된 목록의 전수 여부도 미확인입니다.
[공식 분야별 목록](reports/inventory/2026-10-05-elaw-classified-catalog.json)44개 분류의 23,403개 참조도 별도 MCP로 검증했습니다. 기존 목록에 없던 ID는 896개이며, 분류와 기존 MCP ID의 대응을 함께 제공합니다. 연혁 조건의 응답에 기존 현행 ID가 포함돼 실제 현행·연혁 상태는 미평가로 남겼습니다.
소방안전원 활용순94쪽을 대조해 신규 ID1개를 추가했습니다. 누적3,749개와 화면 표시 수는 같지만 현재 전수 여부는 미확인입니다.
최신순의 표시상 마지막 6,596쪽까지 확보했지만, 관측 고유 ID 207,330개는 표시 총건수와 다릅니다.
6,443쪽의 제공기관 공란은 저장 응답을 재처리해 null로 보존했습니다.
이전 단계별 MCP 실행 기록과 변경 관측은 수집 기록에 보존했습니다.
LOCALDATA 인허가정보390개와 생활편의정보28개 참조는 기존 목록과 대응하며, 현재 메타데이터와 MCP 상세도 확인했습니다.
HIRA 남은 3페이지를 300초 이상 간격으로 요청해 3페이지를 확보했습니다. 신규 9개와 기존 21개를 MCP로 대조했습니다.
AI Hub 패키지6개의 구성관계59개를 수집했고, 기존 데이터셋50개와의 대응 및 MCP 상세 조회를 검증했습니다.
[AI Hub 주 목록 상세 완주](reports/inventory/2026-10-05-aihub-main-details-full.json)는 남은772개를 수집해 기존205개와 합친977개 전체 MCP 반환을 검증했습니다. 추가 메뉴74개를 포함해 저장 목록1,051개 모두 공개 상세를 확보했습니다. 실제 데이터·모델 실행과 전국 전수는 미완료이며 기존 목록 수에 중복 합산하지 않습니다.
[AI Hub 목록 시점 대조](reports/inventory/2026-10-05-aihub-listing-refresh.json)는 공식18쪽을 새로 읽어 기존1,051개와 ID·제목이 모두 일치함을 확인했습니다. 전체 카탈로그1,051개와 추가 메뉴 카드74개의 MCP 반환도 대조했습니다.
공식 연간 메타정보 CSV 108,234행도 확보해 기존 ID 95,437개와 연결했습니다.
미일치 498개는 [별도 과거 목록 MCP preview](reports/inventory/2026-10-05-national-metadata-historical-preview.json)로 연결하고 전체 반환 객체를 대조했습니다.
현재 공개 여부·구성한 상세 주소는 미검증이며 위 1,079,185개 집계에는 포함하지 않습니다. ID 없는 50행은 별도로 기록했습니다.

이전 강원 통계 참조 1,223개와 한국행정연구원 조사자료 목록 294개는 유지합니다.
[한국행정연구원 목록 갱신 대조](reports/inventory/2026-10-07-kipa-listing-refresh-MCP.json)에서 현재5개 메뉴294개의 ID·제목 등7개 필드가 기존과 모두 일치했습니다. [울산 참조 카드56개](reports/inventory/2026-10-07-ulsan-national-reference-cards.json)는 서로 다른 표기231개를 기존 국가포털 ID·경로에 연결하며 주 합계에 더하지 않습니다.
[울산이 참조한 공식 상세 56개](reports/inventory/2026-10-07-ulsan-national-detail-metadata.json)의 허용 메타데이터를 수집하고 [보강한 카드 56개](reports/inventory/2026-10-07-ulsan-national-detail-cards.json)를 전체 MCP 반환과 대조했습니다. API 18개·표준 38개이며, 기존 표기 차이 231개는 보존합니다.
[한국행정연구원 상세 메타데이터](reports/inventory/2026-10-07-kipa-detail-metadata-294.json)는 저장 목록294개 전체의 조사정보를 확인했습니다. [Fitness Card294개](reports/inventory/2026-10-07-kipa-detail-card-references.json)를 로컬 MCP로 연결하고 카탈로그·카드 전체 반환을 대조했습니다. 조사 설명과 요청별 근거를 제공하며 원천 품질·모델 호환성은 미평가입니다.
강원의 원래 링크 오류 7개·빈 응답 1개와 개별 뷰어·버전 관계는 미평가입니다.
HIRA는 누적 125개입니다. 전체 13페이지의 시점 합집합 125개가 누적 카탈로그와 일치합니다. 단일 시점 전수 여부와 이용 조건은 미확인입니다.
기관·지역별 전수와 개별 이용 조건은 미확인입니다. 서울캠퍼스의 기존 XLSX 목록 473행은
개별 ID·URL이 없어 정규화 합계에서 제외했습니다. 재유통 참조를 새 독립 원천으로 세지 않습니다.
과거 배포 파일의 ID·URL이 없거나 손상된 12,593행은 정규화에서 제외하고, 서울시 1행·교통 6행은 격리했습니다.
이는 제공처별 snapshot의 합계이며 전국 전수나 사람 검토 콘텐츠 수를 뜻하지 않습니다.
별도 환경에서 기존 합성 CPU 입력 테스트 11개와 DataLoader 2개도 통과했습니다.
실제 데이터·모델 학습 검증이나 카드 승격으로 집계하지 않습니다.
PoC 클라이언트의 `--card-repository-root`로 기존 카드의 검토 근거를 별도로 참조할 수 있습니다.
심평원 소개 3건의 접근·비용·이용허락 표기를 별도 카드 초안으로 연결하고 MCP 반환을 확인했습니다.
원천·첨부·모델은 미검사이며 이 참조 카드 3건은 목록 합계와 사람 승인 카드 수에 더하지 않습니다.
심평원 소개의 공식 링크 2개를 기존 국가포털 항목에 연결해 양쪽 목록 5건·카드 3건을 조회했습니다.
병원정보의 서로 다른 권리 표기는 출처·수정일과 함께 보존했습니다.
연결된 국가포털 상세 2건도 확보해 카드 초안을 총 5건으로 확장했습니다.
설정의 로컬 서버 6개를 순차 실행해 목록 객체 10개·카드 5개의 전체 반환을 대조했습니다.
이전 저장공간 중단 후 약 935MB를 확보해 5,406쪽부터 수집을 이어갔습니다.
고정 보고서48의 287개 snapshot 전체에서 ‘모델’을 MCP 검색해 1,485개 문자열 일치와 상세 171개를 대조했습니다.
AIHub 모델 소개 6건의 입력·출력·평가지표를 별도 카드 초안으로 연결했습니다.
[카드 연결 보고서](reports/inventory/2026-10-05-aihub-model-cards.json)는 기존 CLI의 카드6개와 두 서버 설정의 목록12개·카드6개 전체 반환을 검증합니다. 실제 모델 실행은 미검증입니다.
AIHub 검색 결과의 남은 상세10건을 확보해 참조 카드를16개로 확장했습니다.
[후속 보고서](reports/inventory/2026-10-05-aihub-query-details.json)에 안심존 표기와 외부 모델 문서 링크를 기록하고 목록32개·카드16개 전체 반환을 대조했습니다.
`--inventory-report`를 반복하고 `--source`로 주 목록과 별도 참조 목록을 함께 조회할 수 있습니다.
[다중 보고서 실행 예제](docs/mcp-preview.md#여러-수집-보고서-조회)는 기존 stdio MCP를 사용합니다.
현재 입력의 검증 상태와 버전 동일성은 계속 `not_assessed`로 표시합니다.

IBS의 남은 하위 메뉴56개를 확인해55개 정상·1개404를 기록했습니다. 변수 표50개·992행을 기존 상위5개 [MCP 참조 카드](reports/inventory/2026-10-05-ibs-child-metadata.json)에 연결했습니다.
하위 자료·변수·링크를 신규 데이터셋 수에 더하지 않았고 원천 접근·모형 실행은 미검증입니다.
[IBS 진단 문서 후속 수집](reports/inventory/2026-10-07-ibs-diagnostic-navigation-v3.json)은 공식 링크70개 중68개에서 메타데이터를 추출하고404 주소2개를 보존했습니다. [MCP 참조 카드](reports/inventory/2026-10-07-ibs-diagnostic-card-references.json)는 기존5개 중CESM2-LENS 카드1개를 보강합니다. 카탈로그5개·카드5개의 전체 반환과 에이전트 조회5개를 검증했습니다. 문서·링크·모형 표기를 주 데이터셋 수에 더하지 않습니다.

AIHub 독자 AI모델 메뉴의 저장 목록22개는 [상세 검토·MCP 참조 카드](reports/inventory/2026-10-05-aihub-sovereign-details.json)로 연결했습니다.
신규 소개20개와 재사용2개이며, 전체22개 카드 반환을 대조했습니다. 생성 방식 표기(LLM13·LMM9)는 실행 가능한 모델 수를 뜻하지 않습니다.

AIHub 기관 제공 메뉴의 남은 소개43건을 확보해, 이전31개와 합친 [저장 별도메뉴74개 카드](reports/inventory/2026-10-05-aihub-external-details.json)를 MCP에서 전체 대조했습니다.
새 소개의 모델 설명7곳은 제공처 문서로 기록하며, 모델 제공·실행 여부는 미검증입니다. 목록 합계는 유지합니다.

## 왜 필요한가

공개 AI 데이터를 도입하려는 개발자와 연구자는 같은 질문에서 시간을 씁니다.

- 신청·승인이 필요한가? 누가 쓸 수 있는가? 상업적으로 써도 되는가?
- 목록이 "공개"라고 해서 원본을 재배포해도 되는가? (대개 아닙니다)
- 제공처 설명과 실제 파일 구조·결측·중복이 일치하는가?
- 누군가 "좋은 데이터"라고 했다면 문서만 본 것인가, 실제로 분석한 것인가?
- 그 분석을 내가 다시 재현할 수 있는가?

KODFC는 이 답을 공통 형식으로 기록하고, 그 기록이 근거를 갖추었는지 기계적으로 검사합니다.
배경과 설계는 [프로젝트 소개](docs/project-overview.md)에 자세히 있습니다.

## 무엇이 들어 있나

| 구성 요소 | 하는 일 | 상태 |
|---|---|---|
| 카탈로그 | 여러 제공처 데이터셋을 공식 출처·확인일과 함께 공통 형식으로 정리 | 도구 완료, 콘텐츠 초안 3건 |
| Fitness Card | 데이터셋별 조건·근거·검토 범위·한계 기록 | 도구 완료, 초안 2건 |
| 오프라인 수집기 | 사용자가 확보한 메타데이터 파일(범용 JSON·CSV, AIHub snapshot, NIA AIHub 공식 CSV)을 정규화 | 완료 |
| 로컬 프로파일러 | JSONL·CSV·TSV·TXT를 `allowed_root` 안에서 읽기 전용 분석, 원문 없는 집계 보고서 생성 | 완료 |
| CPU PyTorch 예제 | `Dataset`·`DataLoader` 로딩 확인 | 합성 fixture 예제 2종 |
| 검증·audit CLI | 스키마·연결·사람 승인·실행 증거·월별 gate 검사 | 완료 |
| MCP 실험판 | 로컬 stdio 읽기 전용 6개 조회 도구 | 완료 |

**하지 않는 것:** 순위·종합 점수, 원본 재배포, 불명확한 라이선스 추정, 라이브 스크래핑·자동
다운로드, 제한 데이터의 외부 LLM 전송. 이미지·오디오·GPU·원격 MCP·추천은 `v0.2` 이후입니다.

## 빠른 시작

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다. 목표 tested matrix는 CPython
3.12·3.13 × Linux·macOS입니다.

```bash
uv sync --all-groups
uv run kodfc catalog search catalog/datasets.jsonl --task retrieval --language ko
uv run kodfc repository status --repository-root .
uv run kodfc repository audit --repository-root .
uv run kodfc profile sample.csv --allowed-root examples/profiling --output-format markdown
```

합성 예제로 수집 → 검증 → 프로파일링 → 카드 연결까지 한 번에 따라 하려면
[클린룸 튜토리얼](docs/end-to-end-tutorial.md)을 봅니다.

개발 검증:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## 핵심 개념 세 가지

1. **카드는 한 줄 평가가 아니라 세 축입니다.** 검토 상태(`draft`→`in_review`→`published`), 검토 범위
   (`metadata`→`documentation`→`public_sample`→`local_profile`→`baseline`), 항목별 확인 상태
   (`verified`…`not_assessed`)를 따로 기록합니다.
2. **"검증 통과"에는 세 단계가 있습니다.** 구조 검증(`repository status`)은 형식과 연결만,
   acceptance audit(`repository audit`)는 사람 승인과 실행 증거를, readiness(`evidence readiness`)는
   월별 목표와 원격 CI·릴리스를 봅니다. 조회되는 카드가 곧 출판된 카드는 아닙니다.
3. **자동화는 초안까지입니다.** 수집기와 초안 생성기의 출력은 `draft`이며, 사람이 공식 근거를
   대조하고 승인 record를 남겨야 공개 상태가 됩니다.

필드와 작성 규칙은 [스키마 v0.1](docs/schema-v0.1.md)에 있습니다.

## 문서 지도

| 이런 분이라면 | 먼저 읽을 문서 |
|---|---|
| 프로젝트를 처음 접함 | [프로젝트 소개](docs/project-overview.md) |
| 계획과 일정을 알고 싶음 | [로드맵](docs/roadmap.md) |
| 지금 무엇이 진행·차단 중인지 알고 싶음 | [현재 작업](docs/current-work.md), [구현 상태](docs/roadmap-status.md) |
| 기여하고 싶음 | [기여 가이드](CONTRIBUTING.md), [행동강령](CODE_OF_CONDUCT.md) |
| 도구를 써 보고 싶음 | [튜토리얼](docs/end-to-end-tutorial.md), [수집 가이드](docs/collection-guide.md), [프로파일링 가이드](docs/profiling-guide.md) |
| AI 에이전트에서 조회하고 싶음 | [MCP 실험판](docs/mcp-preview.md) |
| 데이터 권리가 궁금함 | [데이터 이용 정책](docs/data-usage-policy.md), [권리·접근 조건 검토](docs/dataset-rights-review.md) |
| 승인·증거 체계를 알고 싶음 | [acceptance audit](docs/acceptance-audit.md), [program evidence](docs/program-evidence.md), [readiness](docs/roadmap-readiness.md) |
| 릴리스·운영 | [릴리스 체크리스트](docs/release-checklist.md), [릴리스 증거](docs/release-evidence.md), [알려진 제한](docs/known-limitations.md), [유지보수·보안 정책](docs/maintenance-security-policy.md) |
| 설계 이력과 제안 | [기존 설계 재검토](docs/existing-design-review.md), [로드맵 조정안](docs/mcp-workflow-roadmap.md) (미채택), [문제별 Fitness 분석 설계](docs/problem-fitness-assessment.md) (미구현) |

## CLI 명령

CLI의 출력과 오류는 한국어이고, 명령·스키마 필드·Python API는 영어 식별자를 씁니다. 사용법
오류는 종료 코드 2이며 입력값이나 절대경로를 다시 출력하지 않습니다. `kodfc <명령> --help`로
각 명령의 옵션을 볼 수 있습니다.

<details>
<summary>전체 명령 목록</summary>

```text
kodfc schema list
kodfc schema show <schema-name>
kodfc catalog collect <metadata.json|csv> --config <mapping.yaml> --collected-at YYYY-MM-DD
kodfc catalog collect-aihub <snapshot.json|csv> --format <json|csv> --collected-at YYYY-MM-DD
kodfc catalog collect-nia-aihub <official.csv> --collected-at YYYY-MM-DD [--encoding utf-8-sig|cp949]
kodfc catalog link-card <catalog.jsonl> --dataset-id <id> --card-path <path> --output <new.jsonl>
kodfc catalog validate <catalog.jsonl>
kodfc catalog search <catalog.jsonl> [filters]
kodfc card validate <card.yaml>
kodfc card init --repository-root <path> --dataset-id <id> --reviewer <name>
    [--reviewed-at YYYY-MM-DD] [--profile-report <path>] [--force]
kodfc profile <input> --allowed-root <path> [limits/output options]
kodfc repository status --repository-root <path>
kodfc repository audit --repository-root <path>
kodfc repository search --repository-root <path> [--query <text>] [--source <id>]
    [--modality <m>] [--task <t>] [--language <tag>] [--access-type <type>]
    [--offset N] [--limit N] [--max-results N]
kodfc repository get --repository-root <path> <dataset-id>
kodfc repository card --repository-root <path> <dataset-id>
kodfc evidence status --repository-root <path>
kodfc evidence remote-ci --repository-root <path>
kodfc evidence candidates --repository-root <path>
kodfc evidence release --repository-root <path> [--strict-publication]
kodfc evidence readiness --repository-root <path> [--month 2026-07|2026-08|2026-09|2026-10|2026-11]
kodfc mcp serve --repository-root <path> [--max-results N]
```

`schema show`가 받는 이름은 `uv run kodfc schema list`로 확인합니다(현재 11종).

</details>

## MCP 읽기 전용 실험판

저장소 경로를 명시해서 실행합니다. 호스트 설정에서는 절대경로를 권장합니다.

```bash
uv run kodfc-mcp --repository-root /absolute/path/to/KoDFC
```

도구는 `search_datasets`, `get_dataset`, `get_fitness_card`, `get_catalog_status`, `get_schema`,
`get_taxonomy` 여섯 개입니다. 서버는 원본 데이터·카드 artifact·외부 URL을 열지 않고, 프로파일러나
evidence 검사를 실행하지 않습니다. 설정 예시와 보안 경계는 [MCP 실험판](docs/mcp-preview.md)을 봅니다.

## 저장소 구조

```text
.
├── catalog/            # 데이터셋 목록(datasets.jsonl), 출처(sources.yaml), 분류체계(taxonomy.yaml)
├── cards/              # 출처별 Fitness Card
├── acceptance/         # 사람 검토·owner 승인 record
├── evidence/program/   # adapter·외부 세션·월별 gate·원격 CI·릴리스 증거
├── reports/            # 공개 profile·목록 수집 보고서
├── schemas/            # JSON Schema v0.1 (11종)
├── src/kodfc/          # 검증, 수집기, 프로파일러, Repository API, CLI, MCP
├── examples/           # 수집 mapping, 프로파일링, PyTorch, end-to-end 합성 예제
├── tests/              # pytest
├── scripts/            # 릴리스 아티팩트 검사, 설치본 MCP smoke
├── benchmarks/         # 검증 경로 벤치마크
└── docs/               # 소개, 로드맵, 가이드, 정책
```

## 데이터 이용 원칙

저장소에는 메타데이터, 공개 근거에 기반한 카드, 분석 코드와 재현 절차만 둡니다. 원본 데이터,
승인받은 샘플, 개인정보, 재배포할 수 없는 파생 데이터는 넣지 않습니다. KODFC의 코드 라이선스는
원본 데이터나 외부 메타데이터의 이용 권한을 부여하지 않습니다.
[데이터 이용 정책](docs/data-usage-policy.md)

## 기여하기

데이터셋 등록, 카드 작성·검토, 튜토리얼 피드백, 코드와 문서 개선을 환영합니다. 지금 가장 필요한
것은 **사람 검토 콘텐츠와 외부 사용자 피드백**입니다. [기여 가이드](CONTRIBUTING.md)와
[현재 작업](docs/current-work.md)을 봐 주세요. 보안 문제는 공개 이슈에 올리지 말고
[SECURITY.md](SECURITY.md)를 확인해 주세요.

## 라이선스

코드는 [Apache License 2.0](LICENSE)으로 배포합니다. 데이터셋과 외부 메타데이터에는 원출처의
이용 조건이 따로 적용됩니다.
