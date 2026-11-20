import os
import sqlite3
import unittest
from contextlib import ExitStack
from datetime import datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import unquote

from fastapi.testclient import TestClient

from app.calendar import CalendarRange, GoogleCalendar
from app.main import create_app
from app.schemas import KST, Plan, now
from app.tools import Providers, kakao_links


def future_weekday():
    day = now().date() + timedelta(days=1)
    while day.weekday() > 4:
        day += timedelta(days=1)
    return datetime.combine(day, time(15), KST)


def window(start, minutes=120):
    return {"start_at": start.isoformat(), "end_at": (start + timedelta(minutes=minutes)).isoformat()}


def conditions():
    start = future_weekday()
    return {
        "item_type": "manual_wheelchair", "origin_query": "양재역", "pickup_windows": [window(start)],
        "needed_by": (start + timedelta(days=7)).isoformat(), "borrow_days": 10,
        "resident_district": "서초구", "collector_role": "care_worker", "max_drive_min": 25,
    }


class ToolsTest(unittest.TestCase):
    def test_map_without_coordinates_uses_search(self):
        links = kakao_links("서초1동 주민센터", "서울 서초구 사임당로 89", demo=False)
        self.assertEqual(unquote(links["map_url"]), "https://map.kakao.com/link/search/서울 서초구 사임당로 89")
        self.assertNotIn("directions_url", links)
        self.assertFalse(kakao_links("예시 기관", "예시 주소", demo=True))

    def test_official_wheelchair_csv_when_share_key_is_unavailable(self):
        with patch.dict(os.environ, {"ESHARE_LIST_KEY": "", "SEOCHO_WHEELCHAIR_CSV": ""}):
            data = Providers("live").tools["find_rental_items"].run(
                item_type="manual_wheelchair", district_codes=["서초구"],
            )
        self.assertTrue(data["ok"])
        self.assertEqual(data["data"]["warnings"][0]["code"], "INVALID_KEY")
        self.assertEqual(len(data["data"]["items"]), 18)
        self.assertTrue(all(
            item["source_as_of"] == "2025-12-12" and "provider_resource_id" not in item
            for item in data["data"]["items"]
        ))

    def test_share_demo_bypasses_network_in_live_mode(self):
        tools = Providers("live", eshare_enabled=False).tools
        with patch("app.tools.fetch", side_effect=AssertionError("공유누리 네트워크 호출")):
            result = tools["find_rental_items"].run(item_type="electric_drill", district_codes=["서초구"])
            self.assertTrue(result["ok"])
            items = result["data"]["items"]
            self.assertTrue(items and all(item["rental_data_mode"] == "demo" for item in items))
            detail = tools["get_rental_details"].run(provider_resource_ids=[items[0]["provider_resource_id"]])
            self.assertTrue(detail["ok"])
            self.assertTrue(detail["data"][0]["booking_required"])


class ApiTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = stack.enter_context(TemporaryDirectory())
        self.api = stack.enter_context(TestClient(create_app(Path(directory) / "test.sqlite3", "demo")))

    def chat(self, **request):
        response = self.api.post("/api/chat", json=request)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def save(self, result, index=0):
        response = self.api.post("/api/plans", json={
            "session_id": result["session_id"], "run_id": result["run_id"],
            "proposal_id": result["visit_proposals"][index]["proposal_id"],
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_clarification_context_and_openapi(self):
        greeting = self.chat(message="안녕하세요")
        self.assertEqual(greeting["status"], "answered")
        self.assertFalse(any(event["tool_name"] for event in greeting["trace"]))
        initial = self.chat(message="휠체어")
        self.assertIn("origin_query", initial["missing_fields"])
        fields = conditions()
        del fields["item_type"]
        result = self.chat(session_id=initial["session_id"], request_context=fields)
        self.assertEqual(result["data_mode"], "demo")
        self.assertEqual(result["status"], "proposed")
        self.assertEqual(len(result["visit_proposals"]), 2)
        self.assertTrue(self.api.get("/openapi.json").is_success)

    def test_frontend_deep_link_and_module_content_type(self):
        page = self.api.get("/plans")
        self.assertIn('id="planner"', page.text)
        module = self.api.get("/ui/app.js")
        self.assertTrue(module.headers["content-type"].startswith("text/javascript"))
        self.assertTrue(self.api.get("/assets/style.css").is_success)

    def test_kakao_links_for_real_candidates_and_saved_plans(self):
        origin = {"latitude": 37.4844, "longitude": 127.0343}
        place = {"place_id": "yangjae", "name": "양재역", "address": "서초구", **origin}
        with (
            TemporaryDirectory() as directory,
            patch.dict(os.environ, {"ESHARE_ENABLED": "false"}),
            patch("app.agent.Interpreter") as interpreter,
            patch.object(Providers, "place", return_value=[place]),
            patch.object(Providers, "drive", return_value={"duration_seconds": 600, "distance_m": 2200}),
            patch.object(Providers, "holidays", return_value=[]),
        ):
            interpreter.return_value.select_tools.return_value = ["resolve_place", "find_rental_items"]
            with TestClient(create_app(Path(directory) / "map.sqlite3", "live")) as client:
                response = client.post("/api/chat", json={"request_context": conditions()})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                by_id = {candidate["candidate_id"]: candidate for candidate in result["candidates"]}
                proposal = next(item for item in result["visit_proposals"] if by_id[item["candidate_id"]]["rental_data_mode"] == "live")
                candidate = by_id[proposal["candidate_id"]]
                map_url = unquote(candidate["map_url"])
                self.assertTrue(map_url.startswith("https://map.kakao.com/link/map/"))
                self.assertEqual(
                    unquote(candidate["directions_url"]),
                    "https://map.kakao.com/link/by/car/출발지,37.4844,127.0343/" + map_url.split("/map/", 1)[1],
                )
                for sample in (item for item in result["candidates"] if item["rental_data_mode"] == "demo"):
                    self.assertIsNone(sample["map_url"])
                    self.assertIsNone(sample["directions_url"])
                created = client.post("/api/plans", json={
                    "session_id": result["session_id"], "run_id": result["run_id"], "proposal_id": proposal["proposal_id"],
                })
                self.assertEqual(created.status_code, 201, created.text)
                plan = created.json()["plan"]
                self.assertEqual(plan["map_url"], candidate["map_url"])
                saved = client.get(f"/api/plans/{plan['plan_id']}").json()["plan"]
                self.assertEqual(saved["directions_url"], candidate["directions_url"])

    def test_draft_collision_stock_failure_and_independent_logs(self):
        result = self.chat(request_context=conditions())
        first = self.save(result)["plan"]
        duplicate = self.save(result)
        self.assertEqual(duplicate["overlap_warnings"][0]["plan_id"], first["plan_id"])
        plan_path = f"/api/plans/{first['plan_id']}"
        updated = self.api.patch(plan_path, json={
            "agency_confirmation": {"stock_status": "unavailable", "source": "전화"},
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        result = self.chat(session_id=first["session_id"], action="replan_from_plan", plan_id=first["plan_id"])
        self.assertEqual(len(result["visit_proposals"]), 1)
        self.assertNotEqual(result["visit_proposals"][0]["candidate_id"], first["candidate_id"])
        path = f"/api/logs/{first['session_id']}"
        log = self.api.get(path).json()
        sequences = [event["sequence"] for event in log["events"]]
        self.assertEqual(sequences, list(range(1, len(sequences) + 1)))
        self.assertEqual(self.api.delete(path).status_code, 204)
        self.assertEqual(self.api.get(path).status_code, 404)
        self.assertEqual(self.api.get(plan_path).status_code, 200)
        self.assertEqual(self.api.delete(plan_path).status_code, 204)
        self.assertEqual(self.api.get(plan_path).status_code, 404)

    def test_date_before_region_and_source_reuse(self):
        start = future_weekday()
        request = conditions()
        request.update(
            pickup_windows=[window(start, 5), window(start + timedelta(days=1), 5)],
            allowed_districts=["관악구"],
        )
        result = self.chat(request_context=request)
        self.assertEqual(result["status"], "no_candidates")
        replans = [event["message"] for event in result["trace"] if event["event_type"] == "replan"]
        self.assertEqual(replans, ["허용한 다음 날짜를 검토합니다.", "허용한 관악구로 검색을 확대합니다."])
        self.assertTrue(any(
            event["tool_name"] == "find_rental_items" and event["event_type"] == "tool_cache_hit"
            for event in result["trace"]
        ))

    def test_schedule_change_clears_confirmation_and_progresses(self):
        result = self.chat(request_context=conditions())
        first = self.save(result)["plan"]
        path = f"/api/plans/{first['plan_id']}"
        confirmed = self.api.patch(path, json={
            "plan_status": "confirmed", "agency_confirmation": {"stock_status": "available"},
        })
        self.assertTrue(confirmed.is_success, confirmed.text)
        arrival = datetime.fromisoformat(first["arrive_at"]) + timedelta(minutes=5)
        changed = self.api.patch(path, json={"requested_pickup_at": arrival.isoformat()})
        self.assertTrue(changed.is_success, changed.text)
        proposed = changed.json()["plan"]
        self.assertEqual(proposed["plan_status"], "draft")
        self.assertEqual(proposed["agency_confirmation"]["stock_status"], "unknown")
        self.assertEqual(datetime.fromisoformat(proposed["arrive_at"]), arrival)
        self.assertTrue(self.api.patch(path, json={"plan_status": "confirmed"}).is_success)
        self.assertTrue(self.api.patch(path, json={"plan_status": "picked_up"}).is_success)
        self.assertTrue(self.api.patch(path, json={"plan_status": "returned"}).is_success)

    def test_registered_visit_changes_the_next_proposal_and_tracks_plan_edits(self):
        request = conditions()
        start = future_weekday()
        first = self.save(self.chat(request_context=request))["plan"]
        plan_id = first["plan_id"]
        registration = {"plan_id": plan_id}
        range_query = window(start, 180)
        self.assertEqual(self.api.get("/calendar").status_code, 200)
        self.assertEqual(self.api.get("/api/calendar", params=range_query).json()["items"], [])
        self.assertEqual(self.api.post("/api/calendar", json={"plan_id": "missing"}).status_code, 404)
        self.assertEqual(self.api.post("/api/calendar", json={**registration, "title": "arbitrary"}).status_code, 422)
        self.assertEqual(self.api.get("/api/calendar", params=window(start, 0)).status_code, 422)
        for _ in range(2):
            registered = self.api.post("/api/calendar", json=registration)
            self.assertTrue(registered.is_success, registered.text)
        self.assertEqual(self.api.get("/api/calendar", params=range_query).json()["items"], [registered.json()])

        shifted = self.chat(request_context=request)
        self.assertTrue(shifted["visit_proposals"])
        self.assertTrue(all(proposal["calendar_adjusted"] for proposal in shifted["visit_proposals"]))
        self.assertTrue(all(datetime.fromisoformat(proposal["depart_at"]) >= datetime.fromisoformat(first["pickup_end_at"])
                            for proposal in shifted["visit_proposals"]))
        self.assertTrue(any(event["tool_name"] == "list_calendar_events" and event["event_type"] == "tool_completed"
                            for event in shifted["trace"]))
        blocked = self.chat(request_context={**request, "pickup_windows": [{
            "start_at": first["depart_at"], "end_at": first["pickup_end_at"],
        }]})
        self.assertEqual(blocked["status"], "no_candidates")
        self.assertTrue(any("등록한 일정" in reason for candidate in blocked["candidates"] for reason in candidate["reasons"]))

        with patch("app.calendar.LocalCalendar.list", side_effect=sqlite3.OperationalError("private detail")):
            fallback = self.chat(request_context=request)
            self.assertEqual(fallback["status"], "partial_failure")
            self.assertTrue(fallback["visit_proposals"])
            self.assertIn("내 일정과의 겹침", fallback["candidates"][0]["confirmation_items"])
            self.assertNotIn("private detail", str(fallback))

        path = f"/api/plans/{plan_id}"
        arrival = datetime.fromisoformat(first["arrive_at"]) + timedelta(minutes=25)
        edited = self.api.patch(path, json={"requested_pickup_at": arrival.isoformat()})
        self.assertTrue(edited.is_success, edited.text)
        self.assertEqual(self.api.get("/api/calendar", params=range_query).json()["items"][0]["start_at"],
                         edited.json()["plan"]["depart_at"])
        self.assertEqual(self.api.delete(path).status_code, 204)
        self.assertEqual(self.api.get("/api/calendar", params=range_query).json()["items"], [])
        self.assertFalse(self.chat(request_context=request)["visit_proposals"][0]["calendar_adjusted"])

    def test_google_calendar_adapter_uses_the_same_contract(self):
        plan = Plan.model_validate(self.save(self.chat(request_context=conditions()))["plan"])
        day = plan.pickup_date
        background = {"id": "all-day", "summary": "Private name", "start": {"date": day.isoformat()},
                      "end": {"date": (day + timedelta(days=1)).isoformat()}}
        period = CalendarRange(start_at=plan.depart_at, end_at=plan.pickup_end_at)
        responses = [
            Mock(status_code=200, ok=True, **{"json.return_value": {
                "timeZone": "Asia/Seoul", "items": [dict(background, transparency="transparent")], "nextPageToken": "next",
            }}),
            Mock(status_code=200, ok=True, **{"json.return_value": {"timeZone": "Asia/Seoul", "items": [background]}}),
            Mock(status_code=409, ok=False),
            Mock(status_code=200, ok=True),
        ]
        with patch.dict(os.environ, {"GOOGLE_CALENDAR_ACCESS_TOKEN": "fake-token", "GOOGLE_CALENDAR_ID": "primary"}):
            with patch("app.calendar.requests.request", side_effect=responses) as transport:
                calendar = GoogleCalendar()
                events = calendar.list(period)
                saved = calendar.register(plan)

        self.assertEqual([event.title for event in events], ["등록된 일정"])
        self.assertTrue(events[0].start_at <= plan.depart_at < events[0].end_at)
        self.assertEqual(saved.plan_id, plan.plan_id)
        first, second, insert, update = transport.call_args_list
        self.assertEqual(first.kwargs["headers"]["Authorization"], "Bearer fake-token")
        self.assertEqual(second.kwargs["params"]["pageToken"], "next")
        self.assertEqual(insert.args[0], "POST")
        self.assertEqual(insert.kwargs["json"]["id"], saved.event_id)
        self.assertEqual(update.args[0], "PATCH")
        self.assertTrue(update.args[1].endswith("/" + saved.event_id))
        self.assertEqual(update.kwargs["json"]["start"]["dateTime"], plan.depart_at.isoformat())

    def test_logging_disabled_and_invalid_dates(self):
        with patch.dict(os.environ, {"BILLYEOGAYO_LOGGING": "0"}):
            self.assertEqual(self.chat(message="안녕하세요")["status"], "answered")
            self.assertEqual(self.api.get("/api/logs").json()["items"], [])
        invalid = self.api.post("/api/chat", json={"request_context": {
            "pickup_windows": [{"start_at": "2026-11-18T15:30:00", "end_at": "2026-11-18T15:00:00"}],
        }})
        self.assertEqual(invalid.status_code, 422)

    def test_drill_reservation_and_return_window(self):
        pickup = future_weekday() + timedelta(days=3)
        while pickup.weekday() > 2:
            pickup += timedelta(days=1)
        return_at = pickup + timedelta(days=1)
        result = self.chat(request_context={
            "item_type": "electric_drill", "origin_query": "교대역", "pickup_windows": [window(pickup)],
            "needed_by": (pickup + timedelta(hours=1)).isoformat(),
            "needed_until": return_at.isoformat(), "eligibility_context": "서초구에 있는 직장에 다닙니다.",
            "return_window": window(return_at),
        })
        self.assertEqual(result["status"], "proposed")
        visit = result["visit_proposals"][0]
        self.assertEqual(visit["estimated_return_date"], return_at.date().isoformat())
        self.assertEqual(datetime.fromisoformat(visit["booking_deadline_at"]).date(), pickup.date() - timedelta(days=2))
