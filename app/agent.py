import calendar
import json
import math
import re
from datetime import datetime, time, timedelta
from time import perf_counter
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .llm import Interpreter
from .schemas import Candidate, ChatRequest, ChatResponse, Context, Issue, KST, Place, ReplanOption, TraceEvent, VisitProposal, now
from .tools import ITEM_LABELS, Providers, ToolError, kakao_links


QUESTIONS = {
    "item_type": "수동 휠체어와 전동드릴 중 어느 품목이 필요하신가요?",
    "origin_query": "어디에서 출발하시나요?",
    "pickup_windows": "수령이 가능한 날짜와 시간 범위를 알려 주세요.",
    "needed_by": "물품이 언제까지 필요하신가요?",
    "borrow_days": "며칠 동안 사용하시나요?",
    "resident_district": "휠체어를 사용할 분은 어느 구에 거주하시나요?",
    "collector_role": "본인, 가족, 생활지원사 중 누가 수령하나요?",
    "eligibility_context": "거주지, 직장 또는 학교가 어느 구인지 알려 주세요.",
}
EXTRA_DISTRICT = "다른 날짜로도 어려우면 관악구까지 찾아 주세요."
PICKUP_BUFFER_MIN = 10


class GraphState(TypedDict):
    run: "Run"


class Run:
    def __init__(self, providers: Providers, request: ChatRequest, session: str, previous: dict, excluded: str | None):
        self.providers = providers
        self.request = request
        self.session_id = session
        self.run_id = uuid4().hex
        self.conditions = Context.model_validate(previous)
        self.excluded = excluded
        self.events: list[TraceEvent] = []
        self.issues: list[Issue] = []
        self.missing: list[str] = []
        self.candidates: list[Candidate] = []
        self.proposals: list[VisitProposal] = []
        self.origins: list[Place] = []
        self.routing: dict = {}
        self.cache: dict = {}
        self.interpreter: Interpreter | None = None
        self.tasks: list[str] = []
        self.rows: list[dict] = []
        self.batches = []
        self.place: Place | None = None
        self.attempt = 0
        self.reply = ""
        self.result: ChatResponse | None = None

    def event(self, stage, event_type, message, status="ok", tool=None, duration=None, evidence=None):
        self.events.append(TraceEvent(
            session_id=self.session_id, run_id=self.run_id, sequence=len(self.events) + 1,
            timestamp=now(), stage=stage, event_type=event_type, message=message, status=status,
            tool_name=tool, duration_ms=duration, evidence=evidence,
        ))

    def issue(self, code, message, candidate_id=None):
        issue = Issue(code=code, message=message, candidate_id=candidate_id)
        if issue not in self.issues:
            self.issues.append(issue)

    def tool(self, name, arguments, *, candidate_id=None):
        # 공유누리와 서초 CSV는 방문일이 달라도 같은 최신 자료를 조회한다.
        cache_arguments = {k: v for k, v in arguments.items() if k != "query_date"}
        cache_key = (name, json.dumps(cache_arguments, sort_keys=True, default=str))
        if cache_key in self.cache:
            self.event("execution", "tool_cache_hit", "이전 조회 결과를 재사용했습니다.", tool=name)
            return self.cache[cache_key]
        safe_args = {k: v for k, v in arguments.items() if k not in {"query", "origin", "destination"}}
        self.event("execution", "tool_requested", "도구를 호출했습니다.", tool=name, evidence=safe_args)
        start = perf_counter()
        result = self.providers.tools[name].run(**arguments)
        duration = round((perf_counter() - start) * 1000)
        if result["ok"]:
            data = result["data"]
            summary = {"source": result["meta"]["source"]}
            if name == "get_drive_estimate":
                summary.update(duration_seconds=data["duration_seconds"], distance_m=data["distance_m"])
            elif name == "find_rental_items":
                summary.update(candidate_ids=[item["candidate_id"] for item in data["items"]], warnings=data["warnings"])
                for warning in data["warnings"]:
                    self.issue(**warning)
            elif name == "get_rental_details":
                summary["resources"] = [{k: row.get(k) for k in ("provider_resource_id", "free", "active")} for row in data]
            else:
                summary["count"] = len(data)
            self.event("execution", "tool_completed", "조회 결과를 받았습니다.", tool=name, duration=duration, evidence=summary)
        else:
            error = result["error"]
            self.issue(**error, candidate_id=candidate_id)
            self.event("execution", "tool_completed", error["message"], "error", name, duration, {"code": error["code"]})
            data = None
        self.cache[cache_key] = data
        return data


def node(stage):
    def register(function):
        def wrapped(state: GraphState) -> GraphState:
            run = state["run"]
            run.event(stage, "stage_started", "단계를 시작했습니다.")
            function(run)
            run.event(stage, "stage_finished", "단계를 마쳤습니다.")
            return state
        return wrapped
    return register


@node("analysis")
def analyze(run: Run):
    changes = {}
    message = run.request.message or ""
    if message.strip() in {EXTRA_DISTRICT, EXTRA_DISTRICT.rstrip(".")}:
        changes["allowed_districts"] = ["관악구"]
    elif message and not run.request.action:
        if re.fullmatch(r"(안녕(하세요)?|반가워요)[!. ]*", message):
            run.reply = "안녕하세요. 수동 휠체어 또는 전동드릴의 대여 방문 계획을 만들어 드립니다."
        elif re.fullmatch(r"(사용법|도움말|어떻게 쓰나요)[?!. ]*", message):
            run.reply = "품목, 출발지, 수령 가능 시간과 필요한 기간을 알려 주세요."
        elif run.providers.mode == "live":
            try:
                run.interpreter = Interpreter()
                interpreted = run.interpreter.interpret(message, run.conditions)
                run.event("analysis", "decision", "GMS가 사용자 요청의 의도와 변경 조건을 분류했습니다.",
                          evidence={"intent": interpreted.intent, "changed_fields": sorted(interpreted.changes.model_fields_set)})
                if interpreted.intent in {"greeting", "help"}:
                    run.reply = "품목, 출발지, 수령 가능 시간과 필요한 기간을 알려 주세요."
                changes = interpreted.changes.model_dump(exclude_unset=True, exclude_none=True)
            except ToolError as exc:
                run.issue(exc.code, exc.message)
                if run.request.request_context is None:
                    run.reply = exc.message
        else:
            changes = demo_changes(message)
    if run.request.request_context is not None:
        changes.update(run.request.request_context.model_dump(exclude_unset=True))
    previous = run.conditions.model_dump()
    if "origin_query" in changes and changes["origin_query"] != previous["origin_query"] and "origin_place_id" not in changes:
        changes["origin_place_id"] = None
    if "item_type" in changes and changes["item_type"] != previous["item_type"]:
        for name in ("resident_district", "collector_role", "eligibility_context", "return_window"):
            previous[name] = None
    if changes.get("needed_until") is not None and "borrow_days" not in changes:
        previous["borrow_days"] = None
    if changes.get("borrow_days") is not None and "needed_until" not in changes:
        previous["needed_until"] = None
    run.conditions = Context.model_validate({**previous, **changes})
    condition = run.conditions
    if run.reply:
        return
    required = ["item_type", "origin_query", "pickup_windows", "needed_by"]
    if condition.needed_until is None:
        required.append("borrow_days")
    if condition.item_type == "manual_wheelchair":
        required += ["resident_district", "collector_role"]
    elif condition.item_type == "electric_drill":
        required += ["eligibility_context"]
    run.missing = [name for name in required if getattr(condition, name) is None]
    if run.missing:
        return
    if condition.needed_until and condition.needed_until < condition.needed_by:
        run.missing = ["needed_until"]
        run.issue("BAD_ARGUMENT", "사용 종료 시각은 물품 필요 시각과 같거나 늦어야 합니다.")
        return
    windows = sorted(condition.pickup_windows, key=lambda window: window.start_at)
    windows = [window for window in windows if min(window.end_at, condition.needed_by) > max(now(), window.start_at)]
    if not windows:
        run.missing = ["pickup_windows"]
        run.issue("BAD_ARGUMENT", "물품이 필요한 시각보다 앞선 미래 수령 시간을 입력해 주세요.")
        return
    primary = ["서초구"]
    first, *later = windows
    run.batches = [(primary, [first])]
    if later:
        run.batches.append((primary, later))
    if "관악구" in (condition.allowed_districts or []):
        run.batches.append((["관악구"], windows))


def demo_changes(message: str) -> dict:
    changes = {}
    if "휠체어" in message and "전동휠체어" not in message:
        changes["item_type"] = "manual_wheelchair"
    elif "드릴" in message:
        changes["item_type"] = "electric_drill"
    limit = re.search(r"(\d+)\s*분\s*(이내|안쪽|안으로|까지)", message)
    if limit and 1 <= int(limit[1]) <= 180:
        changes["max_drive_min"] = int(limit[1])
    if "생활지원사" in message:
        changes["collector_role"] = "care_worker"
    if "관악구까지" in message:
        changes["allowed_districts"] = ["관악구"]
    return changes


@node("planning")
def plan_tasks(run: Run):
    names = ["resolve_place", "find_rental_items"]
    if run.providers.mode == "live":
        try:
            interpreter = run.interpreter or Interpreter()
            tools = [run.providers.tools[name] for name in names]
            chosen = interpreter.select_tools(run.conditions, tools)
            run.event("planning", "decision", "GMS가 먼저 호출할 도구를 선택했습니다.", evidence={"selected": chosen})
            names = list(dict.fromkeys(chosen + names))
        except ToolError as exc:
            run.issue(exc.code, exc.message)
            run.event("planning", "decision", "필수 조회 순서를 서버에서 적용했습니다.", "warning", evidence={"code": exc.code})
    run.tasks = names
    run.event("planning", "decision", "대여처 상세와 등록 일정을 확인하고 이동시간을 계산합니다.",
              evidence={"order": names + ["get_rental_details", "get_public_holidays", "list_calendar_events", "get_drive_estimate"]})


@node("execution")
def execute(run: Run):
    condition = run.conditions
    districts, windows = run.batches[run.attempt]
    run.rows = []
    for name in run.tasks:
        if name == "resolve_place" and run.place is None:
            data = run.tool(name, {"query": condition.origin_query})
            run.origins = []
            for row in data or []:
                try:
                    run.origins.append(Place.model_validate(row))
                except ValidationError:
                    continue
            selected = next((place for place in run.origins if place.place_id == condition.origin_place_id), None)
            if len(run.origins) == 1 and condition.origin_place_id is None:
                selected = run.origins[0]
            run.place = selected
            if selected is None:
                if data is not None:
                    if run.origins:
                        run.missing = ["origin_place_id"]
                        run.issue("AMBIGUOUS_PLACE", "출발지 후보 중 하나를 선택해 주세요.")
                    else:
                        run.missing = ["origin_query"]
                        run.issue("NO_RESULT", "출발지를 찾을 수 없습니다. 도로명 주소나 장소명을 확인해 주세요.")
                return
        if name == "find_rental_items":
            found = run.tool(name, {
                "item_type": condition.item_type, "district_codes": districts,
                "query_date": windows[0].start_at.date().isoformat(),
            })
            run.rows = [row.copy() for row in found["items"]] if found else []
    ids = [row["provider_resource_id"] for row in run.rows
           if row.get("provider_resource_id") and row["candidate_id"] != run.excluded]
    details = []
    for start in range(0, len(ids), 30):
        details.extend(run.tool("get_rental_details", {"provider_resource_ids": ids[start:start + 30]}) or [])
    by_id = {row["provider_resource_id"]: row for row in details}
    for row in run.rows:
        detail = by_id.get(row.get("provider_resource_id"))
        if detail:
            row.update({k: v for k, v in detail.items() if v is not None})
        elif row.get("provider_resource_id") and row["candidate_id"] != run.excluded:
            run.issue("DETAIL_UNAVAILABLE", "자원의 상세 조건을 확인하지 못했습니다.", row["candidate_id"])


def add_months(start, months):
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    return start.replace(year=year, month=month + 1, day=min(start.day, calendar.monthrange(year, month + 1)[1]))


def check_duration(condition, row, departure):
    desired_end = condition.needed_until or (condition.needed_by + timedelta(days=condition.borrow_days))
    if row.get("rental_months") and desired_end.date() > add_months(departure.date(), row["rental_months"]):
        return "요청한 사용 기간이 기본 대여 기간을 넘습니다."
    if row.get("rental_days") and desired_end.date() > departure.date() + timedelta(days=row["rental_days"]):
        return "요청한 사용 기간이 대여 가능 기간을 넘습니다."
    return None


def demo_drill_dates(condition, departure, latest):
    """데모 기관의 규칙으로 예약 마감 및 반납 가능일을 계산한다."""
    open_day = departure.date()
    cutoff = datetime.combine(open_day - timedelta(days=2), time(23, 59), KST)
    if cutoff < now():
        return None, None, "데모 기관의 사전 예약 마감이 지났습니다."
    desired_end = condition.needed_until or (condition.needed_by + timedelta(days=condition.borrow_days))
    open_time = datetime.combine(open_day, time(9), KST)
    return_at = max(desired_end, condition.return_window.start_at) if condition.return_window else desired_end
    return_at = max(return_at, open_time)
    if return_at.hour >= 18:
        return_at = datetime.combine(return_at.date() + timedelta(days=1), time(9), KST)
    return_at = max(return_at, datetime.combine(return_at.date(), time(9), KST))
    while return_at.weekday() > 4:
        return_at = datetime.combine(return_at.date() + timedelta(days=1), time(9), KST)
    if return_at.date() > latest or (condition.return_window and return_at > condition.return_window.end_at):
        return None, None, "요청 기간과 반납 가능 시간을 함께 충족하는 날이 없습니다."
    return cutoff, return_at.date(), None


def calendar_slots(depart, latest, events):
    blocks = sorted((datetime.fromisoformat(item["start_at"]), datetime.fromisoformat(item["end_at"])) for item in events)
    cursor = depart
    for start, end in blocks:
        if end <= cursor:
            continue
        if start >= latest:
            break
        if cursor < start:
            yield cursor, start
        cursor = max(cursor, end)
    if cursor < latest:
        yield cursor, latest


def find_visit(run: Run, row: dict, checks: list[str]):
    condition = run.conditions
    _, windows = run.batches[run.attempt]
    exclusions = []
    for window in windows:
        depart = max(window.start_at, now().replace(second=0, microsecond=0) + timedelta(minutes=1))
        latest = min(window.end_at, condition.needed_by)
        if row.get("opening_hours"):
            start, end = row["opening_hours"]
            depart = max(depart, datetime.combine(depart.date(), time(start), KST))
            latest = min(latest, datetime.combine(depart.date(), time(end), KST))
            if depart.weekday() >= 5:
                exclusions.append("해당 방문일은 기관 휴무입니다.")
                continue
        if depart + timedelta(minutes=PICKUP_BUFFER_MIN) > latest:
            exclusions.append("요청한 수령 시간 안에 방문할 수 없습니다.")
            continue
        duration_error = check_duration(condition, row, depart)
        if duration_error:
            exclusions.append(duration_error)
            continue
        deadline, estimated_return = None, None
        if row.get("rental_data_mode") == "demo" and condition.item_type == "electric_drill":
            deadline, estimated_return, date_error = demo_drill_dates(
                condition, depart, depart.date() + timedelta(days=row["rental_days"]),
            )
            if date_error:
                exclusions.append(date_error)
                continue
        holidays = run.tool("get_public_holidays", {"year": depart.year, "month": depart.month})
        if holidays is None:
            checks.append("수령일 공휴일 및 기관 운영시간")
        elif any(data["date"] == depart.date().isoformat() and data["is_holiday"] for data in holidays):
            checks.append("공휴일 기관 운영 여부")
        longitude, latitude = row.get("longitude"), row.get("latitude")
        if (longitude is None or latitude is None) and row.get("address"):
            locations = run.tool("resolve_place", {"query": row["address"]}, candidate_id=row["candidate_id"])
            if locations and len(locations) == 1:
                longitude, latitude = locations[0]["longitude"], locations[0]["latitude"]
        if longitude is None or latitude is None:
            checks.append("기관 위치와 이동시간")
            run.issue("MISSING_REQUIRED_FIELD", "기관 좌표를 확인할 수 없습니다.", row["candidate_id"])
            continue
        origin = {"longitude": run.place.longitude, "latitude": run.place.latitude}
        destination = {"longitude": longitude, "latitude": latitude}
        events = run.tool("list_calendar_events", {
            "start_at": window.start_at.isoformat(), "end_at": min(window.end_at, condition.needed_by).isoformat(),
        })
        if events is None:
            checks.append("내 일정과의 겹침")
        elif run.request.action == "replan_from_plan":
            events = [event for event in events if event["plan_id"] != run.request.plan_id]
        window_rejections = []
        tried_slot = False
        for start, end in calendar_slots(depart, latest, events or []):
            if start.second or start.microsecond:
                start = start.replace(second=0, microsecond=0) + timedelta(minutes=1)
            if start + timedelta(minutes=PICKUP_BUFFER_MIN) > end:
                continue
            tried_slot = True
            route = run.tool("get_drive_estimate", {
                "origin": origin, "destination": destination, "departure_at": start.isoformat(),
            }, candidate_id=row["candidate_id"])
            if not route:
                checks.append("자동차 이동시간")
                continue
            drive_minutes = math.ceil(route["duration_seconds"] / 60)
            arrive = start + timedelta(minutes=drive_minutes)
            pickup_end = arrive + timedelta(minutes=PICKUP_BUFFER_MIN)
            if condition.max_drive_min and drive_minutes > condition.max_drive_min:
                window_rejections.append(f"자동차 {drive_minutes}분 예상으로 이동 상한을 넘습니다.")
                continue
            if pickup_end > end:
                window_rejections.append("등록한 일정과 방문 시간이 겹칩니다." if events else
                                         "예상 이동시간과 수령 준비 시간을 합치면 마감 시각을 넘습니다.")
                continue
            proposal = VisitProposal(
                proposal_id=uuid4().hex, candidate_id=row["candidate_id"], pickup_date=arrive.date(),
                depart_at=start, arrive_at=arrive, pickup_end_at=pickup_end, drive_minutes=drive_minutes,
                booking_deadline_at=deadline, estimated_return_date=estimated_return,
                calendar_adjusted=bool(events and start > depart),
            )
            run.routing[proposal.proposal_id] = {"origin": origin, "destination": destination}
            return proposal, []
        if events and not tried_slot:
            window_rejections.append("등록한 일정을 피할 수 있는 방문 시간이 없습니다.")
        exclusions.extend(dict.fromkeys(window_rejections))
    return None, exclusions


@node("judgment")
def judge(run: Run):
    if run.place is None:
        return
    for row in run.rows:
        reason, checks = [], []
        if row["candidate_id"] == run.excluded:
            reason.append("기관 확인에서 품절·예약 거절 또는 방문 불가가 기록됐습니다.")
        if row.get("free") is False:
            reason.append("무료 대여 조건을 충족하지 않습니다.")
        if row.get("active") is False or row.get("deleted"):
            reason.append("제공처 데이터상 자원 사용이 중단됐습니다.")
        district = row.get("eligible_district")
        condition = run.conditions
        if district and condition.item_type == "manual_wheelchair" and district != condition.resident_district:
            reason.append(f"{district} 거주 요건을 충족하지 않습니다.")
        if row.get("free") is None:
            checks.append("무료 대여 여부")
        if row.get("opening_hours") is None:
            checks.append("기관 수령 가능 시간")
        if not district or condition.item_type == "electric_drill":
            checks.append("이용 대상과 증빙")
        if row.get("rental_months") is None and row.get("rental_days") is None:
            checks.append("대여 기간과 반납일")
        checks.append("현재 재고")
        if condition.collector_role not in {"self", None}:
            checks.append("대리 수령 가능 여부")
        if condition.item_type == "electric_drill" and row.get("booking_required") is not False:
            checks.append("사전 예약과 반납 기한")
        proposal = None
        if not reason:
            proposal, reason = find_visit(run, row, checks)
        if proposal:
            run.proposals.append(proposal)
        explanations = [f"자동차 {proposal.drive_minutes}분 예상", f"수령 준비 {PICKUP_BUFFER_MIN}분 가정"] if proposal else []
        if proposal and proposal.calendar_adjusted:
            explanations.append("내 일정이 끝난 뒤로 출발 시간을 조정했습니다.")
        rental_mode = row.get("rental_data_mode", "live")
        geo = run.routing[proposal.proposal_id] if proposal else {
            "destination": {"longitude": row.get("longitude"), "latitude": row.get("latitude")},
        }
        run.candidates.append(Candidate(
            candidate_id=row["candidate_id"], item_type=condition.item_type, agency_name=row["agency_name"],
            address=row.get("address"), match_status="excluded" if reason else "needs_confirmation",
            reasons=reason or explanations,
            confirmation_items=[] if reason else list(dict.fromkeys(checks)), source_as_of=row.get("source_as_of"),
            queried_at=now(), source_url=row["source_url"], public_status_url=row.get("public_status_url"),
            booking_url=row.get("booking_url"), phone=row.get("phone"),
            rental_data_mode=rental_mode,
            **kakao_links(row["agency_name"], row.get("address"),
                          demo=run.providers.mode == "demo" or rental_mode == "demo", **geo),
        ))
    # 날짜 변경 과정에서 같은 기관이 다시 검토되면 최신 판단을 표시한다.
    run.candidates = list({candidate.candidate_id: candidate for candidate in run.candidates}.values())
    run.proposals.sort(key=lambda value: (value.depart_at, value.drive_minutes))
    run.event("judgment", "decision", "무료·이동시간·대여 기간·수령 마감 조건을 비교했습니다.",
              evidence={"attempt": run.attempt, "proposals": len(run.proposals), "candidates": len(run.candidates)})


def next_step(run: Run) -> str:
    if not run.proposals and run.place is not None and run.attempt + 1 < len(run.batches):
        run.attempt += 1
        area = run.batches[run.attempt][0][0]
        message = "허용한 다음 날짜를 검토합니다." if area == "서초구" else "허용한 관악구로 검색을 확대합니다."
        run.event("judgment", "replan", message, evidence={"attempt": run.attempt})
        return "execution"
    return "response"


@node("response")
def respond(run: Run):
    if run.missing:
        status = "needs_input"
        answer = " ".join(QUESTIONS.get(field, "선택 또는 입력한 조건을 확인해 주세요.") for field in run.missing)
    elif run.reply:
        status = "partial_failure" if run.issues else "answered"
        answer = run.reply
    elif run.proposals:
        status = "partial_failure" if run.issues else "proposed"
        answer = f"방문 계획 {len(run.proposals)}건을 찾았습니다. 기관 확인 항목을 확인해 주세요."
    else:
        status = "partial_failure" if run.issues else "no_candidates"
        answer = "요청하신 조건에 맞는 방문 시각을 제안할 수 없습니다. 조회 결과와 제외 이유를 확인해 주세요."
    if run.providers.mode == "demo" and (run.proposals or run.candidates):
        answer = f"데모 데이터 · {answer}"
    if run.conditions.item_type == "manual_wheelchair" and run.candidates:
        answer += " 보조기기 선택과 사용은 전문가와 상담해 주세요."
    options = []
    if not run.proposals and not run.missing and not run.reply and "관악구" not in (run.conditions.allowed_districts or []):
        options.append(ReplanOption(label="관악구까지 찾기", message=EXTRA_DISTRICT))
    run.result = ChatResponse(
        session_id=run.session_id, run_id=run.run_id, status=status, answer=answer, conditions=run.conditions,
        data_mode=run.providers.mode, candidates=run.candidates, visit_proposals=run.proposals,
        issues=run.issues, missing_fields=run.missing, replan_options=options,
        origin_options=run.origins if "origin_place_id" in run.missing else [],
    )


builder = StateGraph(GraphState)
builder.add_node("analysis", analyze)
builder.add_node("planning", plan_tasks)
builder.add_node("execution", execute)
builder.add_node("judgment", judge)
builder.add_node("response", respond)
builder.add_edge(START, "analysis")
builder.add_conditional_edges("analysis", lambda state: "response" if state["run"].missing or state["run"].reply else "planning",
                              ["response", "planning"])
builder.add_edge("planning", "execution")
builder.add_edge("execution", "judgment")
builder.add_conditional_edges("judgment", lambda state: next_step(state["run"]), ["execution", "response"])
builder.add_edge("response", END)
graph = builder.compile()


def run_chat(providers, request, session, previous, excluded=None):
    run = Run(providers, request, session, previous, excluded)
    graph.invoke({"run": run})
    return run.result.model_copy(update={"trace": run.events}), run.routing
