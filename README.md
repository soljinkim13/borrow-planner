# 빌려가요

가족 보호자와 생활지원사, 주민이 서초구 공공 대여처에서 수동 휠체어나 전동드릴을 빌릴 때 출발·도착·수령 시각이 담긴 방문안을 만드는 서비스다. 기관에 확인한 재고·예약 결과와 반납일을 기록하고, 저장한 방문을 내 일정에 추가할 수 있다.

## 주요 기능

- **대여처 탐색** — 품목과 출발지, 방문 가능 시간, 대여 기간을 폼이나 대화로 입력한다. 후보가 없으면 사용자가 허용한 다른 날짜와 관악구를 차례대로 탐색한다.
- **방문안 비교** — 기관별 출발·도착·수령 종료 시각과 편도 이동시간을 비교하고, 확인이 필요한 조건과 제외 사유를 확인한다.
- **계획 관리** — 방문안을 저장하고 기관 확인 결과와 수령·반납 상태를 기록한다. 품절이나 예약 거절 시 같은 조건에서 다른 대여처를 찾을 수 있다.
- **실행 기록** — 세션별로 실행 단계, Tool 호출 결과와 재탐색 과정을 조회한다.
- **심화 기능 F3023** — 저장한 방문안을 일정에 추가한다. 다음 계획을 만들 때 이미 등록한 일정과 겹치지 않는 방문 시간을 찾는다.

## 기술 스택

| 영역 | 기술 |
| --- | --- |
| 프론트엔드 | HTML, CSS, JavaScript |
| 백엔드 | Python, FastAPI, Pydantic, Uvicorn |
| Agent | LangGraph, SSAFY GMS Claude Haiku 5.5 |
| 저장소 | SQLite |
| 외부 연동 | 공유누리, 서초구 공개 대여 자료, 카카오 로컬·미래 운행, 특일 정보, 선택 연동 Google Calendar |

브라우저가 FastAPI에 대여 조건을 보내면 LangGraph가 입력 분석, 조회 계획, Tool 실행, 조건 판단, 응답을 순서대로 처리한다. 실행 기록과 방문 계획, 로컬 일정은 SQLite에 저장한다.

## 폴더 구조

```text
빌려가요/
├─ app/                    FastAPI와 Agent
│  ├─ main.py              API와 웹 화면 진입점
│  ├─ agent.py             대여처 탐색과 방문안 판단
│  ├─ tools.py             대여처·장소·이동시간·공휴일 조회
│  ├─ calendar.py          일정 조회와 등록
│  ├─ llm.py               SSAFY GMS 연동
│  ├─ schemas.py           요청·응답 모델
│  └─ store.py             SQLite 저장소
├─ data/                   서초구 휠체어 대여 공개자료
├─ frontend/               웹 화면
│  ├─ index.html           화면 구조
│  ├─ assets/              스타일과 이미지
│  └─ ui/                  이벤트·화면 렌더링·API 호출
├─ requirements.txt        Python 의존성
└─ README.md               프로젝트와 실행 방법
```

## 로컬 실행

Python 3.10 이상이 필요하다. Windows PowerShell에서 저장소 루트로 이동한 뒤 실행한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

기본값은 데모 모드다. 별도 키 없이 테스트용 대여처와 이동시간으로 방문 계획을 만들 수 있다. [서비스](http://localhost:8000/) · [Swagger API 문서](http://localhost:8000/docs)

## 사용 흐름

조건 입력과 후보 비교는 서초구 공개자료와 카카오 API를 사용한 화면이다. 내 일정과 실행 기록은 데모 대여처를 사용했다.

### 1. 대여 조건 입력

수동 휠체어를 선택하고 출발지 `양재역`, 수령 가능 시간, 편도 이동 상한과 대여 기간을 입력한다. 이용자 거주 지역과 수령 담당자도 선택한다.

![수동 휠체어를 선택하고 양재역 출발 조건과 생활지원사 수령을 입력한 화면](docs/screenshots/01-conditions.png)

### 2. 방문안 비교

기관별 출발·도착·수령 종료 시각과 편도 이동시간을 비교한다. 처음에는 최대 네 곳을 보여주고, **후보 모두 보기**로 나머지를 펼친다. 선택한 기관의 확인 항목, 지도와 저장 버튼은 비교표 바로 아래에 있다.

![대여처의 방문 시간과 카카오맵 및 자동차 길찾기 버튼이 표시된 후보 상세 화면](docs/screenshots/02-visit-options.png)

### 3. 카카오맵에서 위치와 경로 확인

후보 비교에서 **기관 이름을 누르면** 아래에 후보 상세 카드가 열린다. 카드 하단의 **이 방문안 저장** 옆에 **카카오맵**과 **자동차 길찾기**가 있다. 이미 저장한 방문안은 **내 계획 → 해당 계획 → 기관 확인**에서 같은 버튼을 이용한다.

**카카오맵**을 누르면 새 탭에서 대여처 위치와 지도 핀을 확인할 수 있다.

![카카오맵 새 탭에 표시된 서초2동 주민센터 위치](docs/screenshots/05-kakao-map.png)

**자동차 길찾기**를 누르면 새 탭에서 출발지와 대여처를 잇는 파란색 자동차 경로를 확인할 수 있다. 아래 예시에서 카카오맵의 **출발지**는 앱에서 선택한 양재역이고, 목적지는 서초2동 주민센터다. 두 위치의 좌표가 확인된 방문안에서 이 버튼이 표시된다.

![양재역에서 서초2동 주민센터까지 자동차 경로가 표시된 카카오맵 탭](docs/screenshots/06-kakao-directions.png)

### 4. 방문안 저장과 기관 확인

선택한 방문안을 임시 저장한다. 기관이 알려 준 내용을 기록하고, 품절이나 예약 거절이면 기존 조건으로 대안을 찾는다.

![카카오맵과 자동차 길찾기를 바로 열 수 있는 저장 계획 화면](docs/screenshots/03-saved-plan.png)

### 5. 내 일정에 등록하고 다음 방문 시간 찾기

저장한 계획에서 **내 일정에 반영**을 누르고 **해당 주 일정 보기**를 열면 출발부터 수령 종료까지의 시간을 확인할 수 있다. 빌려가요 내 일정은 같은 방문을 한 건으로 관리하며, 방문 계획을 바꾸거나 삭제하면 같이 반영한다.

![내 일정에서 등록한 휠체어 수령 방문의 시간과 주간 이동을 확인하는 화면](docs/screenshots/07-calendar.png)

같은 시간대에 다음 대여처를 찾으면 등록된 일정이 끝난 뒤부터 이동·수령을 마칠 수 있는 시간을 계산한다. 조정된 출발 시각에는 **일정 조정**을 표시한다. 남은 시간으로 방문이 어려우면 후보의 제외 사유를 보여주고, 허용한 경우 기존 탐색 순서인 날짜 변경과 지역 확대를 검토한다.

![등록한 첫 방문을 피해 다음 휠체어 방문의 출발 시각을 조정한 결과](docs/screenshots/08-calendar-aware-visit.png)

### 6. 실행 기록 조회

조회와 재탐색이 어떻게 진행됐는지 같은 세션의 실행 기록에서 확인한다. 각 요청을 펼치면 단계와 Tool별 성공 여부, 소요시간이 표시된다.

![요청의 분석과 조회 단계, Tool 호출 이력 및 소요시간이 표시된 실행 기록 화면](docs/screenshots/04-execution-log.png)

## 심화 기능 F3023

| Tool | API | 역할 |
| --- | --- | --- |
| `list_calendar_events` | `GET /api/calendar` | 지정한 기간의 일정 조회. 방문안 판단과 주간 화면에서 공통 사용 |
| `register_calendar_event` | `POST /api/calendar` | `plan_id`로 저장 계획을 불러와 출발부터 수령 종료까지를 일정에 등록 |

SQLite가 기본 캘린더다. Google Calendar로 바꿔도 같은 Tool 계약을 사용한다. 로컬 등록과 충돌 회피는 화면과 API에서 검증했다. Google Calendar의 조회·등록·갱신은 모의 응답으로 검증했으며 실제 계정 연결은 확인이 남아 있다.

## 실연동 설정

실연동을 사용할 때 프로젝트 루트에 `.env`를 만들고, 아래 발급 경로에서 받은 값과 `BILLYEOGAYO_MODE=live`를 설정한다. 공유누리 키 승인 전에는 `ESHARE_ENABLED=false`로 두면 목록·상세가 데모 응답으로 동작한다. 데모와 실연동의 데이터는 각각 `demo.sqlite3`와 `live.sqlite3`에 저장된다.

| 환경변수 | 용도 |
| --- | --- |
| `ESHARE_ENABLED`, `ESHARE_LIST_KEY`, `ESHARE_DETAIL_KEY` | 승인 후 공유누리 실제 조회 활성화. [물품 목록](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=16) · [상세 정보](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=2) |
| `KAKAO_REST_API_KEY` | 주소·장소 좌표 및 자동차 이동시간. [카카오맵](https://developers.kakao.com/docs/ko/kakaomap/rest-api) · [카카오모빌리티 미래 운행 길찾기](https://developers.kakaomobility.com/guide/navi-api/future) |
| `DATA_GO_KR_SERVICE_KEY` | 공휴일 조회. [한국천문연구원 특일 정보](https://www.data.go.kr/data/15012690/openapi.do) |
| `GMS_API_KEY` | Anthropic GMS의 `claude-haiku-5-5`를 이용한 자연어 조건 추출과 Tool 선택. 기존 `GMS_KEY` 설정도 읽을 수 있다. [SSAFY GMS](https://gms.ssafy.io/web/) |
| `BILLYEOGAYO_CALENDAR` | 기본값 `local`. 실연동 모드에서 `google`로 설정하면 Google Calendar에서 일정 조회 및 등록 |
| `GOOGLE_CALENDAR_ID`, `GOOGLE_CALENDAR_ACCESS_TOKEN` | 기본 캘린더 ID는 `primary`. 조회와 쓰기 권한이 있는 OAuth 액세스 토큰 필요. 만료 시 설정에서 토큰 교체. [Google Calendar 이벤트 API](https://developers.google.com/workspace/calendar/api/v3/reference/events) |

Google Calendar를 선택한 경우 변경한 계획을 **내 일정에 반영**으로 갱신한다. 삭제는 Google Calendar에서 직접 한다. 공개 쿼터와 실제 발급 계정의 이용 조건을 확인한다. [카카오 API 쿼터](https://developers.kakao.com/docs/ko/getting-started/quota) · [카카오모빌리티 쿼터](https://developers.kakaomobility.com/price/) · [Google Calendar 사용 한도](https://developers.google.com/workspace/calendar/api/guides/quota)

서초구 휠체어 CSV는 2025-12-12 기준 18개 주민센터의 공개 자료로, 이용허락범위 제한이 없다. 앱에서는 위치·연락처와 자료 기준일을 후보 표시에 활용한다. [서초구 휠체어 대여 현황](https://www.data.go.kr/data/15156416/fileData.do)

## 디자인과 사진 출처

직각 테두리와 얇은 구분선으로 입력, 비교표, 방문 일정을 나눴다. 크림색 바탕에 반투명 레이어를 겹치고, 저장과 일정 등록처럼 주요한 행동은 테라코타로 강조했다. 상단에는 서초구 잠원동 전경을, 품목 선택에는 휠체어와 전동드릴 예시 사진을 사용했다. [사진 출처와 라이선스](frontend/assets/photo-sources.txt)

입력 항목의 위계와 포커스 표시는 GOV.UK의 공공서비스 폼을, 기관·위치·예약 안내를 나눠 보여주는 구성은 공유누리의 대여 상세 화면을 참고했다. [GOV.UK 입력 가이드](https://design-system.service.gov.uk/components/text-input/) · [공유누리 물품 상세](https://www.eshare.go.kr/UserPortal/Upv/UprResrcGds/index.do?rsrc_no=CJ07P5114057)

## 최종 산출물

요구사항 정의서, Agent 설계 문서, Tool 정의서, API 명세서, 검증 결과, 셀프·상호 체크리스트, 구현 소스코드, README를 묶었다. [개인 GitLab 제출 ZIP](https://lab.ssafy.com/soljinkim13/aicorepjt03/-/raw/master/AI%20%EC%BD%94%EC%96%B4%ED%94%84%EB%A1%9C%EC%A0%9D%ED%8A%B83_%EB%B9%8C%EB%A0%A4%EA%B0%80%EC%9A%94_%EA%B4%91%EC%A3%BC_4%EB%B0%98_%EA%B9%80%EC%A7%84%EC%86%94.zip)
