import mimetypes
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from math import ceil
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime

from .agent import PICKUP_BUFFER_MIN, run_chat
from .calendar import CalendarEvent, CalendarList, CalendarTools, GoogleCalendar, LocalCalendar, Registration
from .schemas import (
    AgencyConfirmation, ChatRequest, ChatResponse, Context, KST, LogDetail, LogList, Plan, PlanCreate,
    PlanDetail, PlanList, PlanPatch, PlanResult, now,
)
from .store import Store
from .tools import Providers, kakao_links


ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
# Windows의 확장자 매핑에 관계없이 브라우저에서 JS 모듈을 실행한다.
mimetypes.add_type("text/javascript", ".js")
# 프로젝트에 지정한 키를 이전 세션에서 물려받은 키보다 우선한다.
load_dotenv(ROOT / ".env", override=True)


def create_app(db_path=None, mode=None):
    selected = mode or os.getenv("BILLYEOGAYO_MODE", "demo")
    if selected not in {"demo", "live"}:
        raise ValueError("BILLYEOGAYO_MODE에는 demo 또는 live를 지정해 주세요.")
    base_path = ROOT / ("demo.sqlite3" if selected == "demo" else "live.sqlite3")
    store = Store(Path(db_path or os.getenv("BILLYEOGAYO_DB_PATH") or base_path))
    providers = Providers(selected, eshare_enabled=os.getenv("ESHARE_ENABLED", "false").lower() == "true")
    calendar = CalendarTools(
        store, GoogleCalendar() if selected == "live" and os.getenv("BILLYEOGAYO_CALENDAR") == "google" else LocalCalendar(store),
    )
    providers.tools[calendar.listing.name] = calendar.listing
    providers.tools[calendar.registration.name] = calendar.registration

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
        yield

    app = FastAPI(title="빌려가요 API", version="0.3.0", lifespan=lifespan)
    if (FRONTEND / "index.html").is_file():
        app.mount("/ui", StaticFiles(directory=FRONTEND / "ui"), name="ui")
        app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?",
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, error):
        issues = [{"loc": list(item["loc"]), "msg": item["msg"], "type": item["type"]} for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": issues})

    @app.get("/health")
    def health():
        return {"status": "ok", "data_mode": selected, "eshare_enabled": selected == "live" and providers.eshare_enabled}

    @app.get("/logs/{session_id}", include_in_schema=False)
    @app.get("/logs", include_in_schema=False)
    @app.get("/calendar", include_in_schema=False)
    @app.get("/plans/{plan_id}", include_in_schema=False)
    @app.get("/plans", include_in_schema=False)
    @app.get("/", include_in_schema=False)
    def index():
        page = FRONTEND / "index.html"
        return FileResponse(page) if page.is_file() else RedirectResponse("/docs")

    @app.get("/api/calendar", response_model=CalendarList)
    def list_calendar(start_at: AwareDatetime, end_at: AwareDatetime):
        return CalendarList(items=calendar_result(calendar.listing.run(start_at=start_at, end_at=end_at)),
                            source=calendar.provider.source)

    @app.post("/api/calendar", response_model=CalendarEvent)
    def register_calendar(request: Registration):
        return calendar_result(calendar.registration.run(plan_id=request.plan_id))

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(request: ChatRequest):
        session = request.session_id or uuid4().hex
        if request.action:
            plan, payload = load_plan(store, request.plan_id)
            if plan.session_id != session:
                raise HTTPException(404, "해당 대화의 저장 계획을 찾을 수 없습니다.")
            previous = payload["conditions"]
            confirmation = plan.agency_confirmation
            excluded = plan.candidate_id if (
                confirmation.stock_status == "unavailable" or confirmation.booking_status == "rejected"
                or confirmation.proxy_status == "denied" or confirmation.visit_unavailable
            ) else None
        else:
            previous = store.latest_conditions(session) or {}
            excluded = None
        result, routing = run_chat(providers, request, session, previous, excluded)
        store.save_run(result, routing)
        if os.getenv("BILLYEOGAYO_LOGGING", "1") != "0":
            # 기록 구독자의 저장 장애는 사용자 답변을 막지 않는다.
            try:
                result.trace = store.save_events(result)
            except sqlite3.Error:
                pass
        return result

    @app.post("/api/plans", response_model=PlanResult, status_code=201)
    def create_plan(request: PlanCreate):
        saved_run = store.get_run(request.session_id, request.run_id)
        if saved_run is None:
            raise HTTPException(404, "저장 가능한 실행을 찾을 수 없습니다.")
        chat_result, routing = saved_run
        proposal = next((item for item in chat_result.visit_proposals if item.proposal_id == request.proposal_id), None)
        if proposal is None:
            raise HTTPException(404, "저장할 방문안을 찾을 수 없습니다.")
        candidate = next(item for item in chat_result.candidates if item.candidate_id == proposal.candidate_id)
        instant = now()
        plan = Plan(
            **proposal.model_dump(), plan_id=uuid4().hex, session_id=request.session_id,
            item_type=candidate.item_type, agency_name=candidate.agency_name, agency_address=candidate.address,
            collector_role=chat_result.conditions.collector_role, collector_alias=request.collector_alias,
            source_url=candidate.source_url, booking_url=candidate.booking_url, public_status_url=candidate.public_status_url,
            phone=candidate.phone, data_mode=chat_result.data_mode, created_at=instant, updated_at=instant,
            rental_data_mode=candidate.rental_data_mode,
        )
        route = routing.get(proposal.proposal_id)
        saved, warnings = store.save_plan(plan, {
            "conditions": chat_result.conditions.model_dump(mode="json", exclude_none=True),
            "route": route,
        })
        return PlanResult(plan=with_kakao_links(saved, route), overlap_warnings=warnings)

    @app.get("/api/plans", response_model=PlanList)
    def list_plans():
        return PlanList(items=store.plans())

    @app.get("/api/plans/{plan_id}", response_model=PlanDetail)
    def get_plan(plan_id: str):
        plan, payload = load_plan(store, plan_id)
        return PlanDetail(plan=with_kakao_links(plan, payload.get("route")))

    @app.patch("/api/plans/{plan_id}", response_model=PlanResult)
    def patch_plan(plan_id: str, request: PlanPatch):
        plan, payload = load_plan(store, plan_id)
        updated = apply_changes(plan, request, payload, providers)
        try:
            saved, warnings = store.save_plan(updated, expected_update=plan.updated_at)
        except LookupError:
            raise HTTPException(404, "계획을 찾을 수 없습니다.") from None
        except RuntimeError:
            raise HTTPException(409, "계획이 변경됐습니다. 최신 계획을 다시 불러와 주세요.") from None
        return PlanResult(plan=with_kakao_links(saved, payload.get("route")), overlap_warnings=warnings)

    @app.delete("/api/plans/{plan_id}", status_code=204)
    def delete_plan(plan_id: str):
        if not store.delete_plan(plan_id):
            raise HTTPException(404, "계획을 찾을 수 없습니다.")
        return Response(status_code=204)

    @app.get("/api/logs", response_model=LogList)
    def list_logs():
        return LogList(items=store.logs())

    @app.get("/api/logs/{session_id}", response_model=LogDetail)
    def get_log(session_id: str):
        result = store.log_detail(session_id)
        if result is None:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        session, events = result
        return LogDetail(session=session, events=events)

    @app.delete("/api/logs/{session_id}", status_code=204)
    def delete_log(session_id: str):
        if not store.delete_log(session_id):
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        return Response(status_code=204)

    return app


def load_plan(store, plan_id):
    result = store.get_plan(plan_id)
    if result is None:
        raise HTTPException(404, "계획을 찾을 수 없습니다.")
    return result


def calendar_result(result):
    if result["ok"]:
        return result["data"]
    error = result["error"]
    status = {"BAD_ARGUMENT": 422, "NOT_FOUND": 404, "BAD_STATE": 409}.get(error["code"], 503)
    raise HTTPException(status, error["message"])


def with_kakao_links(plan: Plan, route: dict | None) -> Plan:
    links = kakao_links(
        plan.agency_name, plan.agency_address,
        demo=plan.data_mode == "demo" or plan.rental_data_mode == "demo",
        **(route or {}),
    )
    return plan.model_copy(update=links)


def changed_schedule(plan: Plan, request: PlanPatch, payload: dict, providers: Providers) -> dict:
    arrival = request.requested_pickup_at or plan.arrive_at
    arrival = arrival.astimezone(KST)
    if request.pickup_date:
        if request.requested_pickup_at and arrival.date() != request.pickup_date:
            raise HTTPException(422, "수령 날짜와 시각이 서로 다릅니다.")
        if request.requested_pickup_at is None:
            arrival = datetime.combine(request.pickup_date, arrival.timetz())
    if arrival == plan.arrive_at:
        return {}
    if plan.plan_status in {"picked_up", "returned"}:
        raise HTTPException(422, "수령이 끝난 계획의 방문 시각은 변경할 수 없습니다.")
    route = payload.get("route")
    if not route or plan.data_mode != providers.mode:
        raise HTTPException(409, "경로 조건을 다시 확인한 뒤 일정을 변경해 주세요.")
    estimate = plan.drive_minutes
    for _ in range(3):
        depart = arrival - timedelta(minutes=estimate)
        if depart <= now() or depart.date() != arrival.date():
            raise HTTPException(422, "같은 날의 미래 출발·수령 시각으로 입력해 주세요.")
        result = providers.tools["get_drive_estimate"].run(**route, departure_at=depart)
        if not result["ok"]:
            raise HTTPException(503, result["error"]["message"])
        drive = ceil(result["data"]["duration_seconds"] / 60)
        if drive <= estimate:
            conditions = Context.model_validate(payload["conditions"])
            end = arrival + timedelta(minutes=PICKUP_BUFFER_MIN)
            if conditions.needed_by and end > conditions.needed_by:
                raise HTTPException(422, "변경한 수령 시간이 물품을 써야 하는 시각을 넘습니다.")
            if conditions.max_drive_min and drive > conditions.max_drive_min:
                raise HTTPException(422, "변경한 일정의 이동시간이 설정한 상한을 넘습니다.")
            return {
                "pickup_date": arrival.date(), "depart_at": depart, "arrive_at": arrival, "pickup_end_at": end,
                "drive_minutes": drive, "booking_deadline_at": None, "estimated_return_date": None,
                "confirmed_return_date": None, "agency_confirmation": AgencyConfirmation(), "plan_status": "draft",
            }
        estimate = drive
    raise HTTPException(409, "예상 이동시간이 계속 달라집니다. 새 시간으로 방문안을 다시 찾아 주세요.")


def apply_changes(plan: Plan, request: PlanPatch, payload: dict, providers: Providers) -> Plan:
    updates = changed_schedule(plan, request, payload, providers) if (
        request.pickup_date or request.requested_pickup_at
    ) else {}
    base_status = updates.get("plan_status", plan.plan_status)
    if request.agency_confirmation:
        existing = updates.get("agency_confirmation", plan.agency_confirmation)
        fields = request.agency_confirmation.model_dump(exclude_unset=True)
        for enum in ("stock_status", "proxy_status", "booking_status", "visit_unavailable"):
            if enum in fields and fields[enum] is None:
                raise HTTPException(422, f"{enum} 값을 입력해 주세요.")
        confirmed_pickup = fields.get("confirmed_pickup_at")
        if confirmed_pickup and confirmed_pickup.astimezone(KST).date() != updates.get("pickup_date", plan.pickup_date):
            raise HTTPException(422, "확정 수령일과 계획 수령일이 서로 다릅니다.")
        updates["agency_confirmation"] = AgencyConfirmation.model_validate({
            **existing.model_dump(), **fields, "confirmed_at": now(),
        })
    if "confirmed_return_date" in request.model_fields_set:
        return_date = request.confirmed_return_date
        if return_date and return_date < updates.get("pickup_date", plan.pickup_date):
            raise HTTPException(422, "반납일은 수령일과 같거나 늦어야 합니다.")
        updates["confirmed_return_date"] = return_date
    if "collector_alias" in request.model_fields_set:
        updates["collector_alias"] = request.collector_alias
    if request.plan_status and request.plan_status != base_status:
        transitions = {"draft": {"confirmed"}, "confirmed": {"draft", "picked_up"}, "picked_up": {"returned"}, "returned": set()}
        if request.plan_status not in transitions[base_status]:
            raise HTTPException(422, "현재 단계에서 요청한 상태로 변경할 수 없습니다.")
        updates["plan_status"] = request.plan_status
    confirmation = updates.get("agency_confirmation", plan.agency_confirmation)
    if confirmation.stock_status == "unavailable" or confirmation.proxy_status == "denied" or (
        confirmation.booking_status == "rejected" or confirmation.visit_unavailable
    ):
        if updates.get("plan_status", base_status) == "picked_up" and plan.plan_status != "picked_up":
            raise HTTPException(422, "기관에서 수령 불가를 확인한 계획은 수령 완료할 수 없습니다.")
        if updates.get("plan_status", base_status) == "confirmed":
            updates["plan_status"] = "draft"
    return plan.model_copy(update={**updates, "updated_at": now()})


app = create_app()
