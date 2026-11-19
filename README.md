# 빌려가요

가족 보호자와 생활지원사, 주민이 서초구 공공 대여처에서 수동 휠체어나 전동드릴을 빌릴 때 출발·도착·수령 시각이 담긴 방문안을 만드는 서비스다. 재고와 예약은 기관에 확인하고, 앱에 확인 결과와 반납 일정을 기록한다.

## 사용 흐름

아래는 서초구 공개 대여처 자료와 실제 카카오 자동차 이동시간을 사용해 앱에서 기록한 수동 휠체어 대여 흐름이다. 공유누리 후보 가운데 데모 대여처는 화면에서 별도로 표시한다.

### 1. 대여 조건 입력

수동 휠체어를 선택하고 출발지 `양재역`, 수령 가능 시간, 편도 이동 상한과 대여 기간을 입력한다. 이용자 거주 지역과 수령 담당자도 선택한다.

![수동 휠체어를 선택하고 양재역 출발 조건과 생활지원사 수령을 입력한 화면](docs/screenshots/01-conditions.png)

### 2. 방문안 비교

기관별 출발·도착·수령 종료 예상 시각과 편도 이동시간을 비교한다. 확인할 항목과 대여처 정보도 함께 볼 수 있다.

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

### 5. 실행 기록 조회

조회와 재탐색이 어떻게 진행됐는지 같은 세션의 실행 기록에서 확인한다. 캡처 시나리오에서는 테스트용 품절 상태를 기록한 뒤 다시 조회했다.

![출발지 선택 이후 대여처·공휴일·자동차 경로 Tool이 실행된 기록](docs/screenshots/04-execution-log.png)

## 로컬 실행

Python 3.10 이상을 사용한다. 저장소 루트에서 실행한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

[빌려가요](http://localhost:8000/)를 열면 키 없이 데모를 사용할 수 있다. API 요청 형식은 [Swagger](http://localhost:8000/docs)에서 확인한다. 데모와 실연동의 계획·실행 기록은 각각 `demo.sqlite3`와 `live.sqlite3`에 저장한다.

## 구성

| 경로 | 역할 |
| --- | --- |
| `app/` | FastAPI, LangGraph, 외부 API Tool, SQLite 저장소 |
| `frontend/` | 계획 입력, 후보 비교, 내 계획, 실행 기록 화면 |
| `data/` | 서초구 휠체어 대여 기관 공개 데이터 |
| `tests/` | 조회, 계획 관리, 기록 관리, 프론트 응답 검증 |

LangGraph는 분석 → 계획 → 실행 → 판단 → 응답 순서로 조건과 조회 결과를 처리한다. 조건이 부족하면 같은 세션에서 이어서 묻는다. FastAPI는 방문안 생성·대안 탐색을 `/api/chat`에서, 저장 계획과 실행 기록 관리를 `/api/plans`와 `/api/logs`에서 제공한다.

## 데이터와 환경변수

실연동은 `.env`에 승인된 키와 `BILLYEOGAYO_MODE=live`를 설정한다. 이 경우에도 `ESHARE_ENABLED=false`이면 공유누리 목록·상세는 데모 응답을 사용한다. 실제 예약·재고는 기관에서 확인한다.

| 환경변수 | 용도 |
| --- | --- |
| `ESHARE_ENABLED`, `ESHARE_LIST_KEY`, `ESHARE_DETAIL_KEY` | 승인 후 공유누리 실제 조회 활성화. [물품 목록](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=16) · [상세 정보](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=2) |
| `KAKAO_REST_API_KEY` | 주소·장소 좌표 및 자동차 이동시간. [카카오맵](https://developers.kakao.com/docs/ko/kakaomap/rest-api) · [카카오모빌리티 미래 운행 길찾기](https://developers.kakaomobility.com/guide/navi-api/future) |
| `DATA_GO_KR_SERVICE_KEY` | 공휴일 조회. [한국천문연구원 특일 정보](https://www.data.go.kr/data/15012690/openapi.do) |
| `GMS_KEY`, `LLM_MODEL` | 자연어 조건 추출과 Tool 선택. [SSAFY GMS](https://gms.ssafy.io/web/) |

서초구 휠체어 CSV는 2025-12-12 기준 18개 주민센터의 공개 자료로, 이용허락범위 제한이 없다. 앱에서는 위치·연락처와 자료 기준일을 후보 표시에 활용한다. [서초구 휠체어 대여 현황](https://www.data.go.kr/data/15156416/fileData.do)

## 검증 명령

```powershell
.\.venv\Scripts\python.exe tool_check.py --mode demo
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
