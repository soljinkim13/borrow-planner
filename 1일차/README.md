# 빌려가요 1일차

서초구에서 수동 휠체어와 전동드릴을 빌릴 수 있는 기관을 찾고 수령 계획을 만들기 위한 Tool 검증 버전이다. 후보 목록의 자원번호를 상세 조회에 전달하고, 출발지를 좌표로 바꿔 자동차 이동시간을 조회한다. 대여 기간과 방문일을 계산할 때 사용할 공휴일도 확인한다.

## 실행

이 폴더에서 아래 명령을 실행한다. Python 3.10 이상을 사용한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tool_check.py --mode demo
```

등록한 Tool의 이름·설명·입력 규격, 도구별 정상 응답, 잘못된 지역에 대한 실패 응답을 JSON으로 출력한다. `ok: true`는 선택한 모드에서 준비된 검증이 통과했다는 뜻이다.

## 데이터 출처

- [공유누리 물품 목록](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=16)과 [상세 공유자원 정보](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=2)는 승인 대기 중이라 데모 응답으로 검증한다. 승인 후 `ESHARE_ENABLED=true`와 목록·상세 키를 설정한다.
- [카카오맵](https://developers.kakao.com/docs/ko/kakaomap/rest-api)은 주소·장소 좌표, [카카오모빌리티](https://developers.kakaomobility.com/guide/navi-api/future)는 미래 출발 기준 자동차 이동시간을 제공한다. `KAKAO_REST_API_KEY`를 사용한다.
- [한국천문연구원 특일 정보](https://www.data.go.kr/data/15012690/openapi.do)는 공휴일을 조회한다. `DATA_GO_KR_SERVICE_KEY`에 활용 승인된 키를 설정한다.
- [서초구 휠체어 현황 CSV](https://www.data.go.kr/data/15156416/fileData.do)는 기관 후보를 보완하는 데 사용한다. 2025-12-12 기준 자료이며 이용허락범위 제한 없음으로 공개됐다. 실제 재고는 기관 안내에서 확인한다.

실제 연동 시험에는 `.env.example`을 `.env`로 복사해 키를 넣고 `tool_check.py --mode live`를 실행한다. 공유누리 승인이 완료되기 전에는 live 모드에서도 공유누리 목록·상세에 데모 응답이 사용된다. 이 단계는 Tool 검증까지 제공한다.
