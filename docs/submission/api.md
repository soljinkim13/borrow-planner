# 빌려가요 API 명세서

기본 주소는 `http://localhost:8000`이다. 본문은 JSON이고 시각은 오프셋을 포함한 ISO 8601 형식이다. 한국 시간 예시는 `2026-11-23T15:00:00+09:00`이다. [OpenAPI JSON](openapi.json)에 모델별 전체 필드와 제약이 있으며, 실행 중에는 `/docs`와 `/openapi.json`에서 확인할 수 있다.

| 메서드 · 경로 | 요청 | 정상 응답 |
| --- | --- | --- |
| `GET /health` | 없음 | 200 · `status`, `data_mode`, `eshare_enabled` |
| `POST /api/chat` | `message` 또는 `request_context`. 후속 요청에 `session_id` 전달 | 200 · 세션·실행 ID, 상태, 답변, 병합된 조건, 후보, 방문안, 실행 이력, 확인 이슈 |
| `POST /api/plans` | `session_id`, `run_id`, `proposal_id`, 선택 `collector_alias` | 201 · `plan`, `overlap_warnings` |
| `GET /api/plans` | 없음 | 200 · `items` |
| `GET /api/plans/{plan_id}` | 경로의 계획 ID | 200 · `plan` |
| `PATCH /api/plans/{plan_id}` | 변경 대상 필드만 JSON으로 전달 | 200 · `plan`, `overlap_warnings` |
| `DELETE /api/plans/{plan_id}` | 경로의 계획 ID | 204 · 응답 본문 없음 |
| `GET /api/logs` | 없음 | 200 · 세션별 `items` |
| `GET /api/logs/{session_id}` | 경로의 세션 ID | 200 · `session`, 순번으로 정렬된 `events` |
| `DELETE /api/logs/{session_id}` | 경로의 세션 ID | 204 · 응답 본문 없음 |
| `GET /api/calendar` | 쿼리 `start_at`, `end_at` | 200 · 겹치는 일정 `items`와 저장소 이름 `source` |
| `POST /api/calendar` | `{"plan_id":"저장한 계획 ID"}` | 200 · `event_id`, `title`, `start_at`, `end_at`, `plan_id` |

## 요청 예시

### 대여 방문안 조회

실행 시점 이후의 수령 가능 날짜와 시각으로 바꿔 호출한다.

```json
{
  "request_context": {
    "item_type": "manual_wheelchair",
    "origin_query": "양재역",
    "pickup_windows": [
      {"start_at": "2026-11-23T15:00:00+09:00", "end_at": "2026-11-23T17:00:00+09:00"}
    ],
    "needed_by": "2026-11-23T17:00:00+09:00",
    "borrow_days": 7,
    "resident_district": "서초구",
    "collector_role": "care_worker",
    "max_drive_min": 25
  }
}
```

`status`는 `needs_input`, `proposed`, `no_candidates`, `partial_failure`, `answered`다. `missing_fields`에는 필요한 입력 키가, `origin_options`에는 선택할 장소가, `replan_options`에는 조건 변경 행동이 들어간다. 응답의 `visit_proposals`에서 저장할 방문안 ID를 가져온다.

### 저장 계획 수정과 재탐색

`PATCH /api/plans/{plan_id}`에 `collector_alias`, `pickup_date`, `requested_pickup_at`, `confirmed_return_date`, `plan_status`, `agency_confirmation` 중 바꿀 항목을 보낸다. 상태는 `draft`(임시 저장), `confirmed`(기관 확인), `picked_up`(수령), `returned`(반납) 순서로 관리한다.

대안이 필요하면 대화 API에 `{"action":"replan_from_plan","session_id":"기존 세션 ID","plan_id":"저장 계획 ID"}`를 보낸다. 등록 일정 조회는 시작과 종료에 시간대를 지정하며, 일정 등록은 저장 계획의 식별자만 받는다.

## 오류

| 상태 | 발생 조건 |
| --- | --- |
| 404 | 계획·실행·세션·방문안이 없거나 재탐색 세션이 일치하지 않음 |
| 409 | 쓰는 동안 계획이 바뀌었거나 경로 재확인이 필요함. 현재 계획 상태에서는 일정에 등록할 수 없는 경우도 포함 |
| 422 | 입력 스키마·날짜 범위 또는 일정·진행 상태 변경 규칙 검증 실패 |
| 503 | 캘린더 등 필요한 연동 서비스를 이용할 수 없음 |

일반 오류의 `detail`은 메시지 문자열이다. FastAPI 입력 검증 오류는 `loc`, `msg`, `type` 목록을 반환한다. 대화에서 개별 Tool 조회가 실패하고 진행할 수 있으면 HTTP 200 응답의 `status`와 `issues`로 안내한다. [실행 예시와 로그](verification.md)
