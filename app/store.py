import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .schemas import ChatResponse, LogSummary, OverlapWarning, Plan, TraceEvent, now


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
                    conditions TEXT NOT NULL, response TEXT NOT NULL, routing TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS runs_by_session ON runs(session_id);
                CREATE TABLE IF NOT EXISTS events (
                    session_id TEXT NOT NULL, sequence INTEGER NOT NULL, event TEXT NOT NULL,
                    PRIMARY KEY(session_id, sequence)
                );
                CREATE TABLE IF NOT EXISTS log_sessions (
                    session_id TEXT PRIMARY KEY, summary TEXT NOT NULL, started_at TEXT NOT NULL,
                    last_status TEXT NOT NULL, run_count INT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS plans (
                    plan_id TEXT PRIMARY KEY, plan_json TEXT NOT NULL, context TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS calendar_plans (
                    plan_id TEXT PRIMARY KEY
                );
            """)

    def latest_conditions(self, session_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT conditions FROM runs WHERE session_id=? ORDER BY rowid DESC LIMIT 1", (session_id,),
            ).fetchone()
        return json.loads(row["conditions"]) if row else None

    def save_run(self, result: ChatResponse, routing: dict):
        # 대화 상태와 실행 기록은 별도로 보존한다.
        with self.connect(write=True) as db:
            db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?)", (
                result.run_id, result.session_id, result.conditions.model_dump_json(exclude_none=True),
                result.model_dump_json(exclude={"trace"}), json.dumps(routing, ensure_ascii=False),
            ))

    def get_run(self, session_id, run_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT response, routing FROM runs WHERE session_id=? AND run_id=?", (session_id, run_id),
            ).fetchone()
        if row:
            return ChatResponse.model_validate_json(row["response"]), json.loads(row["routing"])
        return None

    def save_events(self, result: ChatResponse):
        with self.connect(write=True) as db:
            offset = db.execute(
                "SELECT COALESCE(MAX(sequence),0) FROM events WHERE session_id=?", (result.session_id,),
            ).fetchone()[0]
            events = [event.model_copy(update={"sequence": offset + event.sequence}) for event in result.trace]
            db.execute("""
                INSERT INTO log_sessions VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(session_id) DO UPDATE SET
                    last_status=excluded.last_status, run_count=log_sessions.run_count+1
                """, (
                    result.session_id, {"electric_drill": "전동드릴", "manual_wheelchair": "수동 휠체어"}.get(
                        result.conditions.item_type, "대여 상담",
                    ), events[0].timestamp.isoformat(), result.status,
                ))
            db.executemany("INSERT INTO events VALUES (?, ?, ?)", (
                (event.session_id, event.sequence, event.model_dump_json()) for event in events
            ))
        return events

    def logs(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM log_sessions ORDER BY started_at DESC").fetchall()
        return [LogSummary.model_validate(dict(row)) for row in rows]

    def log_detail(self, session_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM log_sessions WHERE session_id=?", (session_id,)).fetchone()
            if row is None:
                return None
            events = db.execute(
                "SELECT event FROM events WHERE session_id=? ORDER BY sequence", (session_id,),
            ).fetchall()
        return LogSummary.model_validate(dict(row)), [TraceEvent.model_validate_json(event[0]) for event in events]

    def delete_log(self, session_id):
        with self.connect(write=True) as db:
            deleted = db.execute("DELETE FROM log_sessions WHERE session_id=?", (session_id,)).rowcount
            db.execute("DELETE FROM events WHERE session_id=?", (session_id,))
        return bool(deleted)

    def plans(self):
        with self.connect() as db:
            rows = db.execute("SELECT plan_json FROM plans ORDER BY rowid DESC").fetchall()
        return [with_reminder(Plan.model_validate_json(row[0])) for row in rows]

    def get_plan(self, plan_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
        if row:
            return with_reminder(Plan.model_validate_json(row["plan_json"])), json.loads(row["context"])
        return None

    def save_plan(self, plan, context=None, expected_update=None):
        with self.connect(write=True) as db:
            if expected_update is None:
                db.execute("INSERT INTO plans VALUES (?, ?, ?)", (
                    plan.plan_id, plan.model_dump_json(), json.dumps(context, ensure_ascii=False),
                ))
            else:
                entry = db.execute("SELECT plan_json FROM plans WHERE plan_id=?", (plan.plan_id,)).fetchone()
                if entry is None:
                    raise LookupError
                if Plan.model_validate_json(entry[0]).updated_at != expected_update:
                    raise RuntimeError("계획이 다른 요청에서 변경됐습니다. 최신 계획을 다시 불러와 주세요.")
                db.execute("UPDATE plans SET plan_json=? WHERE plan_id=?", (plan.model_dump_json(), plan.plan_id))
            rows = db.execute("SELECT plan_json FROM plans WHERE plan_id != ?", (plan.plan_id,)).fetchall()
        warnings = []
        for row in rows:
            other = Plan.model_validate_json(row[0])
            if other.pickup_date == plan.pickup_date and (
                plan.depart_at < other.pickup_end_at and other.depart_at < plan.pickup_end_at
            ):
                warnings.append(OverlapWarning(
                    plan_id=other.plan_id, agency_name=other.agency_name,
                    depart_at=other.depart_at, pickup_end_at=other.pickup_end_at,
                ))
        return with_reminder(plan), warnings

    def delete_plan(self, plan_id):
        with self.connect(write=True) as db:
            db.execute("DELETE FROM calendar_plans WHERE plan_id=?", (plan_id,))
            return bool(db.execute("DELETE FROM plans WHERE plan_id=?", (plan_id,)).rowcount)

    def calendar_plans(self):
        with self.connect() as db:
            rows = db.execute("""
                SELECT plans.plan_json FROM calendar_plans
                JOIN plans ON plans.plan_id=calendar_plans.plan_id
            """).fetchall()
        return [Plan.model_validate_json(row[0]) for row in rows]

    def register_calendar_plan(self, plan_id, expected_update):
        with self.connect(write=True) as db:
            row = db.execute("SELECT plan_json FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
            if row is None:
                raise LookupError
            plan = Plan.model_validate_json(row[0])
            if plan.updated_at != expected_update:
                raise RuntimeError("계획이 변경됐습니다. 최신 계획에서 다시 시도해 주세요.")
            db.execute("INSERT OR IGNORE INTO calendar_plans VALUES (?)", (plan_id,))
        return plan


def with_reminder(plan: Plan) -> Plan:
    due = plan.plan_status == "picked_up" and plan.confirmed_return_date is not None and (
        plan.confirmed_return_date - now().date()
    ).days <= 1
    return plan.model_copy(update={"return_reminder_due": due})
