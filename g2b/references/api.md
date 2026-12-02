# 나라장터 공사 OpenAPI 호출

2026-12-02의 `R26BK01835480-000` 및 `R26BK01861115-000` 분석에서 정상 응답을 확인한 호출 조합입니다. 운영 명세가 바뀌면 공식 API 문서를 우선합니다.

- 입찰공고 기본 주소 `https://apis.data.go.kr/1230000/ad/BidPublicInfoService02`. [입찰공고정보서비스 명세](https://www.data.go.kr/data/15129394/openapi.do)
- 낙찰정보 기본 주소 `https://apis.data.go.kr/1230000/as/ScsbidInfoService`. [낙찰정보서비스 명세](https://www.data.go.kr/data/15129397/openapi.do)

기본 주소 뒤에 아래 오퍼레이션을 붙여 HTTPS GET으로 요청합니다. 모든 행의 공통 요청값은 `serviceKey`, `pageNo`, `numOfRows`, `type=json`입니다. `serviceKey`에는 `SKILL.md`에 지정된 해당 서비스 키를 사용합니다. 조회일시는 한국시간 `YYYYMMDDHHMM`입니다. 번호·차수는 선행 0을 유지한 문자열로 다룹니다.

| 용도 | 오퍼레이션 | 이 조회에 필요한 추가 파라미터 | 확인할 응답 |
|---|---|---|---|
| 공고번호로 공사 공고 조회 | `getBidPblancListInfoCnstwk02` | `inqryDiv=2`, `bidNtceNo` | `bidNtceNo`, `bidNtceOrd`, `presmptPrce`, `sucsfbidMthdNm`, `sucsfbidLwltRate`. 원하는 차수의 행을 선택합니다. |
| 개찰일별 공사 공고 일괄 조회 | `getBidPblancListInfoCnstwkPPSSrch02` | `inqryDiv=2`, `inqryBgnDt`, `inqryEndDt`. 후보 검색에는 `indstrytyCd`, `prtcptLmtRgnCd` 등을 쓸 수 있습니다. | 공고번호·차수, 공종, 공고기관, 개찰일시, 낙찰 방법·하한율, 공고 원문 및 첨부 링크. |
| 공고번호·차수로 기초금액 조회 | `getBidPblancListInfoCnstwkBsisAmount02` | `inqryDiv=2`, `bidNtceNo`, `bidNtceOrd` | `bssamt`, `rsrvtnPrceRngBgnRate`, `rsrvtnPrceRngEndRate`. 조회값에 차수가 맞는지 확인합니다. |
| 참가가능지역 조회 | `getBidPblancListInfoPrtcptPsblRgn02` | `inqryDiv=2`, `bidNtceNo`, `bidNtceOrd` | `prtcptPsblRgnNm`. 이 값과 공고 목록의 소재지 기준 코드는 원문 확인의 보조자료로 사용합니다. |
| 개찰일 기준 유사 공사 검색 | `getOpengResultListInfoCnstwkPPSSrch` | `inqryDiv=2`, `inqryBgnDt`, `inqryEndDt`. 비교 조건이 있을 때 `indstrytyCd`, `prtcptLmtRgnCd`, `presmptPrceBgn`, `presmptPrceEnd`를 사용합니다. | 공고번호·차수·입찰분류번호·재입찰번호, 개찰·입력 일시, 진행상태, 예비가격 파일 여부. |
| 회차별 개찰 예비가격 상세 | `getOpengResultListInfoCnstwkPreparPcDetail` | `inqryDiv=2`, `bidNtceNo`. 대상 회차 식별을 위해 `bidNtceOrd`, `bidClsfcNo`, `rbidNo`도 전달합니다. | 반환 행에서 네 식별자를 직접 대조합니다. 회차별 `plnprc`(예정가격), `bssamt`(기초금액), `bsisPlnprc`(개별 예비가격), `drwtYn`(선택 여부)을 확인합니다. |

예를 들어 `R26BK01835480-000`의 기초금액 조회에 `bidNtceNo=R26BK01835480`, `bidNtceOrd=000`을 각각 넣습니다. 명시 예가범위는 응답에 담긴 하한 `-3`, 상한 `+3`입니다. 후보 기록에는 API 오퍼레이션과 응답 필드명 또는 공고 원문 링크와 적용 차수를 남깁니다. API와 원문의 값이 다르면 해당 개찰에 적용된 정정 시점과 차수를 대조하고, 해소되지 않으면 후보를 보류합니다.

## 호출 제한과 결과 검증

1. 서비스마다 `pageNo=1`, `numOfRows=1`로 확인합니다. HTTP 상태와 `response.header.resultCode`를 모두 봅니다. 게이트웨이 오류는 JSON 또는 XML의 `cmmMsgHeader.returnReasonCode`도 확인합니다. 정상 응답의 `totalCount=0`은 정상 빈 결과로 기록합니다.
2. 날짜 조회는 공식 문서의 기간 상한 내에서 구간을 나눕니다. 2026-12-02 확인 기준은 7일입니다. 날짜별 공백과 경계 중복을 확인하고, 각 구간의 `totalCount`와 합산 페이지 행 수를 대조합니다. 누락 페이지가 있는 구간은 부분 수집으로 표시합니다. 조회 실행 안에서는 같은 요청 결과를 재사용합니다.
3. 24개월 이상 조회에서는 날짜별 공고 일괄 조회로 후보를 먼저 확보합니다. 공고번호·차수로 중복을 제거하고, 공종과 가격 방식으로 명백한 비대상부터 줄입니다. 이미 일괄 응답에서 확인한 공고 세부 항목은 재호출하지 않습니다. 그 뒤 공고 원문·기초금액·개찰 상세에서 부족한 항목만 조회합니다. 지역 코드와 소재지 분류는 후보 검색의 보조 정보입니다. 이미 확보한 원문과 충돌하면 그 분류만으로 제외하지 않습니다. 요청은 낮은 동시성으로 시작합니다. 과거 실조회에서 통과한 시작 간격은 전체 요청 간 약 0.36초이며, 이는 서비스 보장 한도가 아닙니다.
4. 응답 본문에 일일 한도 `22`가 있으면 HTTP 상태와 관계없이 해당 서비스 조회를 중단합니다. 그 외 HTTP `429` 또는 초당 호출 제한 `23`이면 `Retry-After`를 따릅니다. 헤더가 없으면 대기 시간을 점차 늘리고 요청 속도를 낮춘 뒤 실패한 요청만 최대 두 번 재시도합니다. 키·권한 오류 `20`·`30`·`31`과 서비스 주소 오류 `12`는 해당 설정이나 주소를 확인합니다. 최종 실패 건에는 서비스·오퍼레이션, 기간 또는 공고 식별자, 상태 코드를 남깁니다. 키가 포함된 요청 URL은 기록하지 않습니다.

5. 처리 시간이 길어 중단해야 할 때는 완료한 기간·페이지와 원문 미확인 후보를 보관하고 `부분 수집`으로 표시합니다. 이어서 실행할 때 같은 기준시각·조회 조건을 유지하고 이미 확보한 공개 자료를 재사용합니다. 빠른 시험 기간을 전체 분석 기간으로 기록하지 않습니다.
