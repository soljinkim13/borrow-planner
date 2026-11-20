# 빌려가요

가족 보호자와 생활지원사, 주민이 서초구 공공 대여처에서 수동 휠체어나 전동드릴을 빌릴 때 출발·도착·수령 시각이 담긴 방문안을 만드는 서비스다. 기관에 확인한 재고·예약 결과와 반납일을 기록하고, 저장한 방문을 내 일정에 추가할 수 있다.

## 제출 산출물

[개인 GitLab 제출 ZIP](https://lab.ssafy.com/soljinkim13/aicorepjt03/-/raw/master/AI%20%EC%BD%94%EC%96%B4%ED%94%84%EB%A1%9C%EC%A0%9D%ED%8A%B83_%EB%B9%8C%EB%A0%A4%EA%B0%80%EC%9A%94_%EA%B4%91%EC%A3%BC_4%EB%B0%98_%EA%B9%80%EC%A7%84%EC%86%94.zip)

| 항목 | 확인 위치 |
| --- | --- |
| 요구사항 정의서 | [서비스 범위, 필수·심화 요구사항, 기획 검증](docs/submission/requirements.md) |
| Agent 설계 문서 | [LangGraph 실행 단계, 재탐색, 대화 맥락과 로깅](docs/submission/agent.md) |
| Tool 정의서 | [입출력, 실패 처리, 외부 API와 이용 조건](docs/submission/tools.md) |
| API 명세서 | [경로와 예시](docs/submission/api.md) · [OpenAPI JSON](docs/submission/openapi.json) |
| 검증 결과 | [대표 시나리오와 캡처](docs/submission/verification.md) · [전체 실행 로그와 검증기록](docs/submission/verification-evidence.json) |
| 셀프·상호 체크리스트 | 제출 ZIP 루트의 `셀프체크리스트.xlsx`, `상호체크리스트.xlsx` |
| 구현 소스코드 | [백엔드](app/) · [프론트엔드](frontend/) · [테스트](tests/) |
| README.md | 프로젝트 개요, 사용 흐름, 실행과 API 설정 |

## 사용 흐름

조건 입력, 후보 비교, 카카오맵 화면은 서초구 공개자료와 카카오 API로 검증했다. 내 일정 화면은 같은 흐름을 데모 대여처로 재현했다. 공유누리 후보의 데이터 출처는 비교 화면에서 확인할 수 있다.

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

조회와 재탐색이 어떻게 진행됐는지 같은 세션의 실행 기록에서 확인한다. 캡처 시나리오에서는 테스트용 품절 상태를 기록한 뒤 다시 조회했다.

![출발지 선택 이후 대여처·공휴일·자동차 경로 Tool이 실행된 기록](docs/screenshots/04-execution-log.png)

## 로컬 실행

Python 3.10 이상을 사용한다. 저장소 루트에서 실행한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

[빌려가요](http://localhost:8000/)를 열면 키 없이 데모를 사용할 수 있다. API 요청 형식은 [Swagger](http://localhost:8000/docs)에서 확인한다. 데모와 실연동의 계획·실행 기록은 각각 `demo.sqlite3`와 `live.sqlite3`에 저장한다.

## 구성

| 경로 | 역할 |
| --- | --- |
| `app/` | FastAPI, LangGraph, 외부 API Tool, SQLite 저장소 |
| `frontend/` | 계획 입력, 후보 비교, 내 계획, 주간 일정, 실행 기록 화면 |
| `data/` | 서초구 휠체어 대여 기관 공개 데이터 |
| `tests/` | 조회, 계획 관리, 기록 관리, 프론트 응답 검증 |

LangGraph는 분석 → 계획 → 실행 → 판단 → 응답 순서로 조건과 조회 결과를 처리한다. 조건이 부족하면 같은 세션에서 이어서 묻는다. FastAPI는 방문안 생성·대안 탐색을 `/api/chat`에서, 저장 계획과 실행 기록 관리를 `/api/plans`와 `/api/logs`에서 제공한다.

### 심화 기능 F3023 · 일정 조회와 등록

| Tool | 입력 | 동작 |
| --- | --- | --- |
| `list_calendar_events` | `start_at`, `end_at` | 요청 범위에 겹치는 일정 조회. 방문안 판단과 주간 화면에서 공통 사용 |
| `register_calendar_event` | `plan_id` | 사용자가 고른 저장 계획의 출발·수령 종료 시각으로 일정 등록 또는 갱신 |

두 Tool은 각각 `GET /api/calendar`, `POST /api/calendar`로도 사용할 수 있다. 기본 저장소는 SQLite이며, 캘린더 조회에 실패하면 겹침 확인이 필요하다고 표시한다.

## 데이터와 환경변수

실연동은 `.env`에 승인된 키와 `BILLYEOGAYO_MODE=live`를 설정한다. 이 경우에도 `ESHARE_ENABLED=false`이면 공유누리 목록·상세는 데모 응답을 사용한다. 실제 예약·재고는 기관에서 확인한다.

실연동을 사용할 때만 프로젝트 루트에 `.env`를 만들고, 아래 발급 경로에서 받은 값을 서버에 설정한다. [외부 API 발급 조건과 이용 한도](docs/submission/tools.md)

| 환경변수 | 용도 |
| --- | --- |
| `ESHARE_ENABLED`, `ESHARE_LIST_KEY`, `ESHARE_DETAIL_KEY` | 승인 후 공유누리 실제 조회 활성화. [물품 목록](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=16) · [상세 정보](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=2) |
| `KAKAO_REST_API_KEY` | 주소·장소 좌표 및 자동차 이동시간. [카카오맵](https://developers.kakao.com/docs/ko/kakaomap/rest-api) · [카카오모빌리티 미래 운행 길찾기](https://developers.kakaomobility.com/guide/navi-api/future) |
| `DATA_GO_KR_SERVICE_KEY` | 공휴일 조회. [한국천문연구원 특일 정보](https://www.data.go.kr/data/15012690/openapi.do) |
| `GMS_API_KEY` | Anthropic GMS의 `claude-haiku-5-5`를 이용한 자연어 조건 추출과 Tool 선택. 기존 `GMS_KEY` 설정도 읽을 수 있다. [SSAFY GMS](https://gms.ssafy.io/web/) |
| `BILLYEOGAYO_CALENDAR` | 기본값 `local`. 실연동 모드에서 `google`로 설정하면 Google Calendar에서 일정 조회 및 등록 |
| `GOOGLE_CALENDAR_ID`, `GOOGLE_CALENDAR_ACCESS_TOKEN` | 기본 캘린더 ID는 `primary`. 조회와 쓰기 권한이 있는 OAuth 액세스 토큰 필요. 만료 시 설정에서 토큰 교체. [Google Calendar 이벤트 API](https://developers.google.com/workspace/calendar/api/v3/reference/events) |

Google Calendar를 선택하면 개인 일정의 제목은 **등록된 일정**으로 표시한다. 저장 계획을 변경한 뒤 **내 일정에 반영**을 누르면 Google 일정을 갱신한다. 삭제는 Google Calendar에서 직접 한다. Google 연동의 목록·등록·갱신은 테스트 응답으로 검증했다. 실제 계정 연결은 검증이 남아 있다.

서초구 휠체어 CSV는 2025-12-12 기준 18개 주민센터의 공개 자료로, 이용허락범위 제한이 없다. 앱에서는 위치·연락처와 자료 기준일을 후보 표시에 활용한다. [서초구 휠체어 대여 현황](https://www.data.go.kr/data/15156416/fileData.do)

## 검증 명령

```powershell
.\.venv\Scripts\python.exe tool_check.py --mode demo
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
