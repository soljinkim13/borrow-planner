from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


KST = timezone(timedelta(hours=9), "KST")
ItemType = Literal["manual_wheelchair", "electric_drill"]
District = Literal["서초구", "관악구"]
Role = Literal["self", "family", "care_worker", "other"]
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

    @model_validator(mode="after")
    def require_input(self):
        if not self.message and self.request_context is None:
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
