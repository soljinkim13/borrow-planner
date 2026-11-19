# 빌려가요

SSAFY AI 코어 프로젝트 3회차. 동네 공공기관에서 물품을 빌릴 수 있는 곳을 찾고 자동차 이동시간을 반영해 수령 일정을 제안한다.

## 2일차 공개 버전

대여처, 자원 상세, 장소 검색, 자동차 이동시간, 공휴일 Tool을 LangGraph에 연결했다. 대화에서 받은 조건이 부족하면 필요한 값을 질문하고, 같은 세션으로 입력을 이어받아 방문안을 제시한다.

## 실행

저장소 루트에서 아래 명령을 실행한다. Python 3.10 이상을 사용한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

[Swagger](http://localhost:8001/docs)에서 `POST /api/chat`에 `{"message":"휠체어"}`를 보내면 필요한 조건을 확인할 수 있다. 응답의 `session_id`와 추가 `request_context`를 보내면 대화가 이어진다. 방문 시각은 미래 날짜와 `+09:00` 오프셋을 포함해 입력한다. 실행 흐름은 응답의 `trace`에서 확인한다.

`python tool_check.py --mode demo`로 Tool의 입력 규격, 정상 응답, 잘못된 지역에 대한 실패 응답을 확인할 수 있다.

## 데이터 출처와 설정

- [공유누리 물품 목록](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=16)과 [상세 공유자원 정보](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=2)는 승인 대기 중이라 데모 응답을 사용한다. 승인 후 `ESHARE_ENABLED=true`와 목록·상세 키를 설정한다.
- [카카오맵](https://developers.kakao.com/docs/ko/kakaomap/rest-api)은 주소·장소의 좌표를 조회하고, [카카오모빌리티](https://developers.kakaomobility.com/guide/navi-api/future)는 미래 출발 기준 자동차 이동시간을 계산한다. `KAKAO_REST_API_KEY`를 사용한다.
- [한국천문연구원 특일 정보](https://www.data.go.kr/data/15012690/openapi.do)는 공휴일을 조회한다. `DATA_GO_KR_SERVICE_KEY`에 활용 승인된 키를 설정한다.
- [서초구 휠체어 현황 CSV](https://www.data.go.kr/data/15156416/fileData.do)는 기관 후보를 보완한다. 2025-12-12 기준으로 공개된 자료이며 이용허락범위 제한이 없다. 실제 재고는 기관에 확인한다.

실제 연동을 확인하려면 `.env.example`을 `.env`로 복사해 키를 설정하고 `tool_check.py --mode live`를 실행한다. 공유누리 활용 승인 전에는 이 모드에서도 목록·상세에 데모 응답이 사용된다.

서버의 실제 연동에는 `BILLYEOGAYO_MODE=live`를 지정한다. 자연어 조건 추출과 Tool 선택에는 `GMS_KEY`와 `LLM_MODEL`을 사용한다.
