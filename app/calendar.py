import hashlib
import os
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from pydantic import AwareDatetime, BaseModel, model_validator

from .schemas import KST, Input, Plan, Text, Window, now
from .store import Store
from .tools import ITEM_LABELS, Tool, ToolError, key


class CalendarRange(Window):
    @model_validator(mode="after")
    def check_range(self):
        if self.end_at - self.start_at > timedelta(days=31):
            raise ValueError("일정 조회 범위는 최대 31일입니다.")
        return self


class Registration(Input):
    plan_id: Text


class CalendarEvent(BaseModel):
    event_id: str
    title: str
    start_at: AwareDatetime
    end_at: AwareDatetime
    plan_id: str | None = None


class CalendarList(BaseModel):
    items: list[CalendarEvent]
    source: str


class CalendarProvider(Protocol):
    source: str

    def list(self, period: CalendarRange) -> list[CalendarEvent]: ...

    def register(self, plan: Plan) -> CalendarEvent: ...


def visit_event(plan: Plan) -> CalendarEvent:
    return CalendarEvent(
        event_id=plan.plan_id, title=f"{ITEM_LABELS[plan.item_type]} 수령 · {plan.agency_name}",
        start_at=plan.depart_at, end_at=plan.pickup_end_at, plan_id=plan.plan_id,
    )


class LocalCalendar:
    source = "빌려가요 내 일정"

    def __init__(self, store: Store):
        self.store = store

    def list(self, period: CalendarRange) -> list[CalendarEvent]:
        return sorted([
            visit_event(plan) for plan in self.store.calendar_plans()
            if plan.depart_at < period.end_at and period.start_at < plan.pickup_end_at
        ], key=lambda event: event.start_at)

    def register(self, plan: Plan) -> CalendarEvent:
        try:
            return visit_event(self.store.register_calendar_plan(plan.plan_id, plan.updated_at))
        except RuntimeError as error:
            raise ToolError("BAD_STATE", str(error)) from None


class GoogleCalendar:
    source = "Google Calendar"

    def request(self, method, event_id=None, **options):
        calendar_id = quote(os.getenv("GOOGLE_CALENDAR_ID", "primary"), safe="")
        url = f"https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events"
        if event_id:
            url += "/" + quote(event_id, safe="")
        token = key("GOOGLE_CALENDAR_ACCESS_TOKEN")
        try:
            response = requests.request(method, url, headers={"Authorization": f"Bearer {token}"}, timeout=6, **options)
        except requests.Timeout:
            raise ToolError("TIMEOUT", "Google Calendar 응답 시간이 초과됐습니다.") from None
        except requests.RequestException:
            raise ToolError("UPSTREAM_ERROR", "Google Calendar에 연결할 수 없습니다.") from None
        if response.status_code in {401, 403}:
            raise ToolError("PERMISSION_DENIED", "Google Calendar 연결과 권한을 확인해 주세요.")
        if not response.ok and response.status_code != 409:
            raise ToolError("UPSTREAM_ERROR", "Google Calendar 요청을 처리할 수 없습니다.")
        return response

    def list(self, period: CalendarRange) -> list[CalendarEvent]:
        params = {"timeMin": period.start_at.isoformat(), "timeMax": period.end_at.isoformat(),
                  "singleEvents": "true", "orderBy": "startTime"}
        events = []
        for _ in range(10):
            page = self.request("GET", params=params).json()
            try:
                zone = ZoneInfo(page.get("timeZone") or "Asia/Seoul")
            except ZoneInfoNotFoundError:
                zone = KST
            for event in page.get("items", []):
                if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
                    continue
                start = self.get_time(event["start"], zone)
                end = self.get_time(event["end"], zone)
                if start < period.end_at and period.start_at < end:
                    plan_id = event.get("extendedProperties", {}).get("private", {}).get("billyeogayo_plan_id")
                    events.append(CalendarEvent(
                        event_id=event["id"], title=event.get("summary", "대여 수령") if plan_id else "등록된 일정",
                        start_at=start, end_at=end, plan_id=plan_id,
                    ))
            next_page = page.get("nextPageToken")
            if not next_page:
                return events
            params["pageToken"] = next_page
        raise ToolError("UPSTREAM_ERROR", "일정이 너무 많습니다. 조회 기간을 줄여 주세요.")

    @staticmethod
    def get_time(value, zone):
        if "dateTime" in value:
            parsed = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)
        return datetime.combine(date.fromisoformat(value["date"]), time.min, zone)

    def register(self, plan: Plan) -> CalendarEvent:
        event = visit_event(plan)
        event_id = hashlib.sha256(plan.plan_id.encode()).hexdigest()
        body = {
            "summary": event.title,
            "start": {"dateTime": event.start_at.isoformat()},
            "end": {"dateTime": event.end_at.isoformat()},
            "extendedProperties": {"private": {"billyeogayo_plan_id": plan.plan_id}},
        }
        existing = self.request("POST", json={**body, "id": event_id})
        if existing.status_code == 409:
            updated = self.request("PATCH", event_id, json=body)
            if updated.status_code == 409:
                raise ToolError("UPSTREAM_ERROR", "일정이 동시에 변경됐습니다. 다시 시도해 주세요.")
        return event.model_copy(update={"event_id": event_id})


class CalendarTools:
    def __init__(self, store: Store, provider: CalendarProvider):
        self.store = store
        self.provider = provider
        self.listing = Tool("list_calendar_events", "방문 가능 시간과 겹치는 등록 일정을 조회한다.", CalendarRange, provider.source, self.list)
        self.registration = Tool("register_calendar_event", "사용자가 고른 저장 계획을 내 일정에 추가한다.", Registration, provider.source, self.register)

    def list(self, period):
        try:
            return [event.model_dump(mode="json") for event in self.provider.list(period)]
        except sqlite3.Error:
            raise ToolError("UPSTREAM_ERROR", "등록한 일정을 불러올 수 없습니다.") from None

    def register(self, request):
        try:
            stored = self.store.get_plan(request.plan_id)
            if stored is None:
                raise LookupError
            plan, _ = stored
            if plan.plan_status in {"picked_up", "returned"} or plan.pickup_end_at <= now():
                raise ToolError("BAD_STATE", "아직 수령하지 않은 미래 방문안을 일정에 추가할 수 있습니다.")
            return self.provider.register(plan).model_dump(mode="json")
        except LookupError:
            raise ToolError("NOT_FOUND", "추가할 방문 계획을 찾을 수 없습니다.") from None
        except sqlite3.Error:
            raise ToolError("UPSTREAM_ERROR", "방문 일정을 저장할 수 없습니다.") from None
