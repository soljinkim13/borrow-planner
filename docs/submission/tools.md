# 빌려가요 Tool 정의서

## 실행 계약

Tool은 이름, 설명, Pydantic 입력 모델, 출처, 실행 함수를 갖는다. `Tool.definition()`은 LLM에 전달할 JSON Schema를 만들고, `Tool.run()`은 검증한 입력을 실행한다.

```json
{"ok": true, "data": [], "meta": {"source": "제공처", "queried_at": "2026-11-20T11:30:00+09:00"}}
```

```json
{"ok": false, "error": {"code": "INVALID_KEY", "message": "KAKAO_REST_API_KEY 설정이 필요합니다."}}
```

결과가 없는 정상 조회는 빈 목록으로 반환한다. 입력 오류(`BAD_ARGUMENT`), 키 누락·승인·권한 오류, 시간 초과, 응답 오류는 코드와 현지화한 메시지로 전달한다. 비밀 값과 공급자 원문 오류는 응답에 넣지 않는다.

## Tool 목록

| 이름 | 입력 | 성공 `data` | 오류와 처리 |
| --- | --- | --- | --- |
| `find_rental_items` | `item_type`, 지역명 배열 `district_codes`(1~2개), 선택 `query_date` | `items`, `query_date`, `warnings`. 각 후보는 기관·자원 ID·주소·좌표·출처·기준일 등을 포함 | 지역별 요청 실패는 `warnings`에 남긴다. 페이지 제한을 적용하며, 서초 휠체어 검색은 CSV 후보로 보완한다. |
| `get_rental_details` | `provider_resource_ids`(1~30개, ID 1~50자) | 자원 ID별 무료·중단·예약 규칙과 제공된 정책 메모 | 미응답 자원이나 누락 필드는 목록과 합친 뒤 확인 대상으로 남긴다. |
| `resolve_place` | `query`, 선택 `district_hint` | 장소 ID·이름·주소·경위도·지도 링크 목록 | 주소 일치가 없으면 키워드 검색. 복수 일치는 선택을 요청하고, 빈 목록이면 출발지 입력을 다시 요청한다. |
| `get_drive_estimate` | 출발지·목적지 좌표 객체 `origin`, `destination`, 미래 `departure_at` | `duration_seconds`, `distance_m`, `source_url`, `basis` | 미래 경로 조회 실패 시 해당 이동시간을 확인 항목으로 남긴다. |
| `get_public_holidays` | `year`(2000~2100), `month`(1~12) | 날짜 `date`, 공휴일명 `name`, `is_holiday` 목록 | 인증·권한 및 XML 응답 오류 시 수령일 운영시간 확인을 안내하고 경로 조회를 계속한다. |
| `list_calendar_events` | 시간대가 포함된 `start_at`, `end_at`. 최대 31일 | `event_id`, `title`, `start_at`, `end_at`, nullable `plan_id` 목록 | 조회 실패 시 일정 겹침 확인이 필요하다고 표시한다. 종료 시각과 다음 일정 시작이 맞닿는 경우는 겹치지 않는다. |
| `register_calendar_event` | 저장한 `plan_id`만 받음 | 동일한 구조의 일정 한 건 | 계획이 없으면 `NOT_FOUND`, 수령 완료·반납 완료·종료 시간이 지난 계획은 `BAD_STATE`. 동일 계획은 중복 등록하지 않는다. |

후보 조회 결과의 `source_as_of`는 자료 기준일이고 `meta.queried_at`은 Tool이 호출된 시각이다. 방문 요청일은 현재 기준 데이터를 조회할 때 과거의 재고·예약 상태를 재현하는 조건으로 사용하지 않는다. 이동시간은 출발 시각 기준 예상치다.

## 등록과 확장

`app/tools.py`의 `Providers.tools`에 이름, 설명, 입력 모델, 실행 함수를 등록한다. 장소와 목록 Tool은 LLM 계획 단계의 후보이며 상세·공휴일·경로는 서버가 조건과 이전 결과에 맞춰 호출한다. 조회를 추가할 때는 실행 순서와 실패 처리, 응답 정규화, 테스트를 함께 갱신한다. 일정 Tool은 `app/main.py`에서 등록하고, `CalendarProvider.list(period)`와 `register(plan)`를 구현하면 동일한 Tool을 다른 저장소에 연결할 수 있다.

## 출처와 이용 조건

공개 문서의 일반 기준을 아래에 정리했다. 실제 이용 시에는 발급 계정의 승인과 적용 쿼터를 확인한다.

| 서비스 | 발급·이용 조건 |
| --- | --- |
| 공유누리 | 기관 심의 승인 후 사용한다. 물품 목록의 공개 한도는 하루 1,000건이고 승인일 기준 활용 기간은 24개월이다. 목록과 상세는 각각 신청한다. [물품 목록](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=16) · [상세 정보](https://www.eshare.go.kr/OpenApi/Info/detail.do?svcNo=2) |
| 서초구 수동 휠체어 공개자료 | 공개 페이지에 이용허락범위 제한 없음으로 표시되어 있다. 프로젝트에는 2025-12-12 기준 제공 파일을 사용했다. [공공데이터포털](https://www.data.go.kr/data/15156416/fileData.do) |
| 카카오 장소 검색 | 카카오맵 API 활성화와 REST API 키가 필요하다. 공개 일일 무료 쿼터의 주소 변환·키워드 검색은 각각 10만 건이며, 무료 쿼터 적용 앱 조건이 있다. [이용 정책](https://developers.kakao.com/docs/ko/kakaomap/common) · [쿼터](https://developers.kakao.com/docs/ko/getting-started/quota) |
| 카카오모빌리티 미래 운행 | Android/iOS SDK 없이 서버의 미래 운행 REST API로 예상 이동시간을 조회한다. 공개 일일 무료 쿼터는 5,000건이다. [길찾기 API 이용 안내](https://developers.kakaomobility.com/guide/navi-api/start.html) · [쿼터 및 가격](https://developers.kakaomobility.com/price/) |
| 한국천문연구원 특일 정보 | 활용 승인과 일반 인증키가 필요하다. 공개 문서의 비용은 무료이고 이용허락범위 제한 없음으로 표시된다. 실제 한도는 승인 화면을 기준으로 한다. [특일 정보](https://www.data.go.kr/data/15012690/openapi.do) |
| SSAFY GMS | 교육 계정에서 발급된 키와 사용 가능한 모델이 필요하다. 발급 계정의 호출 한도와 이용 조건을 따른다. [SSAFY GMS](https://gms.ssafy.io/web/) |
| Google Calendar | 선택 연동이다. 대상 캘린더의 이벤트 조회·쓰기 권한을 가진 OAuth 토큰이 필요하다. 분당 프로젝트 및 사용자별 한도와 데이터 처리 정책을 따른다. [Calendar 쿼터](https://developers.google.com/workspace/calendar/api/guides/quota) · [Google API 약관](https://developers.google.com/terms) |
