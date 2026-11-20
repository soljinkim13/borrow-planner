from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


KST = timezone(timedelta(hours=9), "KST")
ItemType = Literal["manual_wheelchair", "electric_drill"]
District = Literal["서초구", "관악구"]
Role = Literal["self", "family", "care_worker", "other"]
PlanStatus = Literal["draft", "confirmed", "picked_up", "returned"]
ChatStatus = Literal["needs_input", "proposed", "no_candidates", "partial_failure", "answered"]
DataMode = Literal["demo", "live"]
Text = Annotated[str, Field(min_length=1, max_length=200)]


def now() -> datetime:
    return datetime.now(KST)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Window(Input):
    start_at: AwareDatetime
    end_at: AwareDatetime

    @field_validator("start_at", "end_at")
    @classmethod
    def korean_time(cls, value: datetime) -> datetime:
        return value.astimezone(KST)

    @model_validator(mode="after")
    def valid_interval(self):
        if self.end_at <= self.start_at:
            raise ValueError("종료 시각은 시작 시각보다 늦어야 합니다.")
        return self


class Context(Input):
    item_type: ItemType | None = None
    origin_query: Text | None = None
    origin_place_id: Text | None = None
    pickup_windows: list[Window] | None = Field(None, min_length=1, max_length=8)
    needed_by: AwareDatetime | None = None
    borrow_days: int | None = Field(None, ge=1, le=365)
    needed_until: AwareDatetime | None = None
    resident_district: Text | None = None
    collector_role: Role | None = None
    eligibility_context: Text | None = None
    return_window: Window | None = None
    max_drive_min: int | None = Field(None, ge=1, le=180)
    allowed_districts: list[District] | None = Field(None, max_length=2)

    @field_validator("needed_by", "needed_until")
    @classmethod
    def korean_time(cls, value):
        return value.astimezone(KST) if value is not None else None


class ChatRequest(Input):
    session_id: Text | None = None
    message: str | None = Field(None, min_length=1, max_length=2000)
    request_context: Context | None = None
    action: Literal["replan_from_plan"] | None = None
    plan_id: Text | None = None

    @model_validator(mode="after")
    def valid_action(self):
        if self.action:
            if not self.session_id or not self.plan_id:
                raise ValueError("저장 계획 재탐색에는 session_id와 plan_id가 필요합니다.")
        elif self.plan_id or (not self.message and self.request_context is None):
            raise ValueError("메시지 또는 계획 조건을 입력해 주세요.")
        return self


class Issue(BaseModel):
    code: str
    message: str
    candidate_id: str | None = None


class Place(BaseModel):
    place_id: str
    name: str
    address: str
    longitude: float
    latitude: float
    url: str | None = None


class Candidate(BaseModel):
    candidate_id: str
    item_type: ItemType
    agency_name: str
    address: str | None = None
    match_status: Literal["matched", "needs_confirmation", "excluded"]
    reasons: list[str] = Field(default_factory=list)
    confirmation_items: list[str] = Field(default_factory=list)
    source_as_of: date | None = None
    queried_at: AwareDatetime
    source_url: str
    public_status_url: str | None = None
    booking_url: str | None = None
    phone: str | None = None
    rental_data_mode: DataMode = "live"
    map_url: str | None = None
    directions_url: str | None = None


class VisitProposal(BaseModel):
    proposal_id: str
    candidate_id: str
    pickup_date: date
    depart_at: AwareDatetime
    arrive_at: AwareDatetime
    pickup_end_at: AwareDatetime
    drive_minutes: int
    booking_deadline_at: AwareDatetime | None = None
    estimated_return_date: date | None = None
    calendar_adjusted: bool = False


class TraceEvent(BaseModel):
    session_id: str
    run_id: str
    sequence: int
    timestamp: AwareDatetime
    event_type: str
    stage: str
    tool_name: str | None = None
    duration_ms: int | None = None
    status: str
    message: str
    evidence: dict | None = None


class ReplanOption(BaseModel):
    label: str
    message: str


class ChatResponse(BaseModel):
    session_id: str
    run_id: str
    status: ChatStatus
    answer: str
    conditions: Context
    data_mode: DataMode
    candidates: list[Candidate] = Field(default_factory=list)
    visit_proposals: list[VisitProposal] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    replan_options: list[ReplanOption] = Field(default_factory=list)
    origin_options: list[Place] = Field(default_factory=list)


class ConfirmationInput(Input):
    stock_status: Literal["unknown", "available", "unavailable"] | None = None
    proxy_status: Literal["unknown", "allowed", "denied", "not_required"] | None = None
    booking_status: Literal["unknown", "not_required", "submitted", "approved", "rejected"] | None = None
    confirmed_pickup_at: AwareDatetime | None = None
    source: Text | None = None
    visit_unavailable: bool | None = None


class AgencyConfirmation(ConfirmationInput):
    stock_status: Literal["unknown", "available", "unavailable"] = "unknown"
    proxy_status: Literal["unknown", "allowed", "denied", "not_required"] = "unknown"
    booking_status: Literal["unknown", "not_required", "submitted", "approved", "rejected"] = "unknown"
    visit_unavailable: bool = False
    confirmed_at: AwareDatetime | None = None


class PlanCreate(Input):
    session_id: Text
    run_id: Text
    proposal_id: Text
    collector_alias: Text | None = None


class PlanPatch(Input):
    collector_alias: Text | None = None
    pickup_date: date | None = None
    requested_pickup_at: AwareDatetime | None = None
    confirmed_return_date: date | None = None
    plan_status: PlanStatus | None = None
    agency_confirmation: ConfirmationInput | None = None

    @model_validator(mode="after")
    def check_patch(self):
        if not self.model_fields_set:
            raise ValueError("변경할 항목을 입력해 주세요.")
        for key in {"pickup_date", "requested_pickup_at", "plan_status", "agency_confirmation"} & self.model_fields_set:
            if getattr(self, key) is None:
                raise ValueError(f"{key}에는 값이 필요합니다.")
        return self


class Plan(VisitProposal):
    plan_id: str
    session_id: str
    item_type: ItemType
    quantity: Literal[1] = 1
    agency_name: str
    agency_address: str | None = None
    collector_role: Role | None = None
    collector_alias: str | None = None
    plan_status: PlanStatus = "draft"
    agency_confirmation: AgencyConfirmation = Field(default_factory=AgencyConfirmation)
    confirmed_return_date: date | None = None
    return_reminder_due: bool = False
    source_url: str
    booking_url: str | None = None
    public_status_url: str | None = None
    phone: str | None = None
    data_mode: DataMode
    rental_data_mode: DataMode = "live"
    map_url: str | None = None
    directions_url: str | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime


class PlanList(BaseModel):
    items: list[Plan]


class PlanDetail(BaseModel):
    plan: Plan


class OverlapWarning(BaseModel):
    plan_id: str
    agency_name: str
    depart_at: AwareDatetime
    pickup_end_at: AwareDatetime


class PlanResult(PlanDetail):
    overlap_warnings: list[OverlapWarning]


class LogSummary(BaseModel):
    session_id: str
    summary: str
    started_at: AwareDatetime
    last_status: ChatStatus
    run_count: int


class LogList(BaseModel):
    items: list[LogSummary]


class LogDetail(BaseModel):
    session: LogSummary
    events: list[TraceEvent]
