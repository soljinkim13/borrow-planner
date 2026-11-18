import argparse
import json
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

from app.schemas import now
from app.tools import Providers


def check_tools(providers, origin_query):
    tools = providers.tools
    report = {"registered_tools": [tool.definition() for tool in tools.values()]}
    calls = report["checks"] = {}
    calls["find_rental_items"] = tools["find_rental_items"].run(
        item_type="electric_drill", district_codes=["서초구"],
    )
    found = calls["find_rental_items"]
    candidates = found["data"]["items"] if found["ok"] else []
    candidate = next((item for item in candidates if item.get("provider_resource_id")), None)
    if candidate:
        calls["get_rental_details"] = tools["get_rental_details"].run(
            provider_resource_ids=[candidate["provider_resource_id"]],
        )

    calls["resolve_place"] = tools["resolve_place"].run(query=origin_query)
    resolved = calls["resolve_place"]
    places = resolved["data"] if resolved["ok"] else []
    departure = now() + timedelta(days=1)
    if places and candidate and candidate.get("longitude") is not None and candidate.get("latitude") is not None:
        origin = places[0]
        calls["get_drive_estimate"] = tools["get_drive_estimate"].run(
            origin={"longitude": origin["longitude"], "latitude": origin["latitude"]},
            destination={"longitude": candidate["longitude"], "latitude": candidate["latitude"]},
            departure_at=departure,
        )
    calls["get_public_holidays"] = tools["get_public_holidays"].run(
        year=departure.year, month=departure.month,
    )
    calls["invalid_district"] = tools["find_rental_items"].run(
        item_type="electric_drill", district_codes=["지원하지 않는 지역"],
    )
    report["ok"] = (
        all(calls.get(name, {}).get("ok") for name in tools)
        and not (found["ok"] and found["data"]["warnings"])
        and calls["invalid_district"].get("error", {}).get("code") == "BAD_ARGUMENT"
    )
    return report


def main():
    load_dotenv(Path(__file__).with_name(".env"), override=True)
    parser = argparse.ArgumentParser(description="빌려가요 Tool 개별 호출 및 연결 확인")
    parser.add_argument("--mode", choices=["demo", "live"], default=os.getenv("BILLYEOGAYO_MODE", "demo"))
    parser.add_argument("--origin", default="양재역")
    args = parser.parse_args()
    if args.mode not in {"demo", "live"}:
        parser.error("BILLYEOGAYO_MODE는 demo 또는 live여야 합니다.")
    provider = Providers(args.mode, eshare_enabled=os.getenv("ESHARE_ENABLED", "false").lower() == "true")
    report = check_tools(provider, args.origin)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
