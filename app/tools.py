import csv
import hashlib
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

import requests
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from .schemas import District, ItemType, KST, Text, now


ESHARE = "https://www.eshare.go.kr"
SEOCHO_FILE = "https://www.data.go.kr/data/15156416/fileData.do"
SEOCHO_STATUS = "https://www.seocho.go.kr/site/seocho/WheelChairList.do"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEOCHO_CSV = PROJECT_ROOT / "data" / "seocho-wheelchairs-2025-12-12.csv"
KAKAO_DRIVE = "https://developers.kakaomobility.com/guide/navi-api/future"
HOLIDAYS = "https://www.data.go.kr/data/15012690/openapi.do"
DISTRICT_CODES = {"서초구": "650", "관악구": "620"}
ITEM_LABELS = {"manual_wheelchair": "수동 휠체어", "electric_drill": "전동드릴"}


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message


def key(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ToolError("INVALID_KEY", f"{name} 설정이 필요합니다.")
    return value


def fetch(url: str, **kwargs) -> requests.Response:
    for attempt in range(2):
        try:
            response = requests.get(url, timeout=(2.5, 4), **kwargs)
        except requests.Timeout:
            if attempt == 0:
                continue
            raise ToolError("TIMEOUT", "외부 서비스 응답 시간이 초과됐습니다.") from None
        except requests.RequestException:
            raise ToolError("UPSTREAM_ERROR", "외부 서비스에 연결할 수 없습니다.") from None
        if response.status_code in (502, 503, 504) and attempt == 0:
            continue
        errors = {
            400: ("BAD_ARGUMENT", "외부 서비스에서 조회 조건을 확인하지 못했습니다."),
            401: ("INVALID_KEY", "외부 서비스 인증 키를 확인해 주세요."),
            403: ("PERMISSION_DENIED", "외부 서비스 활용 승인과 키 권한을 확인해 주세요."),
            404: ("RESOURCE_NOT_FOUND", "외부 서비스에서 해당 정보를 찾을 수 없습니다."),
            429: ("RATE_LIMIT", "외부 서비스의 호출 한도에 도달했습니다."),
        }
        if response.status_code in errors:
            raise ToolError(*errors[response.status_code])
        if not response.ok:
            raise ToolError("UPSTREAM_ERROR", "외부 서비스에서 오류가 발생했습니다.")
        return response
    raise ToolError("UPSTREAM_ERROR", "외부 서비스를 조회할 수 없습니다.")


def date_value(value) -> str | None:
    if not value:
        return None
    value = str(value).strip()
    try:
        if len(value) == 8 and value.isascii() and value.isdigit():
            return datetime.strptime(value, "%Y%m%d").date().isoformat()
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def public_url(value) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    parsed = urlsplit(value.strip())
    if parsed.scheme in {"https", "http"} and parsed.hostname and not parsed.username and not parsed.password:
        return value.strip()
    return None


def coordinate(value, bound: int) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if -bound <= number <= bound else None


def resource_url(resource_id: str) -> str:
    return f"{ESHARE}/UserPortal/Upv/UprResrcGds/index.do?rsrc_no={quote(resource_id, safe='')}"


def share_rows(payload) -> tuple[list[dict], int | None]:
    # 공유누리 목록과 상세를 공통 목록 형식으로 정규화한다.
    total = None
    if isinstance(payload, dict):
        root = payload.get("response", payload)
        if not isinstance(root, dict):
            raise ToolError("UPSTREAM_ERROR", "공유누리 응답 구조를 확인할 수 없습니다.")
        header = root.get("header") or {}
        code = header.get("resultCode") or root.get("resultCode")
        if code is not None and str(code) not in {"00", "0", "200"}:
            raise ToolError("UPSTREAM_ERROR", "공유누리에서 조회 오류를 반환했습니다.")
        body = root.get("body", root)
        if isinstance(body, dict):
            raw_total = body.get("totalCount")
            total = int(raw_total) if str(raw_total).isdigit() else None
            payload = next((body[name] for name in ("items", "data", "result", "list", "rsrcList") if name in body), body)
        else:
            payload = body
    if isinstance(payload, dict) and "item" in payload:
        payload = payload["item"]
    if isinstance(payload, dict) and "rsrcNo" in payload:
        payload = [payload]
    if payload is None or payload == "" or total == 0:
        return [], total
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ToolError("UPSTREAM_ERROR", "공유누리 응답 구조를 확인할 수 없습니다.")
    return payload, total


def matches(name: str, item_type: ItemType) -> bool:
    name = re.sub(r"\s+", "", name)
    if item_type == "manual_wheelchair":
        return "휠체어" in name and "전동" not in name
    return any(word in name for word in ("전동드릴", "충전드릴", "해머드릴"))


def share_candidate(row: dict, district: District) -> dict:
    rsrc_id = str(row["rsrcNo"])
    address = " ".join(str(row[k]).strip() for k in ("addr", "daddr") if row.get(k)) or None
    return {
        "candidate_id": f"eshare:{rsrc_id}",
        "provider_resource_id": rsrc_id,
        "agency_name": row.get("lcInsttNm") or row.get("rsrcInstNm") or row["rsrcNm"],
        "item_name": row["rsrcNm"],
        "district": district,
        "address": address,
        "longitude": coordinate(row.get("lot"), 180),
        "latitude": coordinate(row.get("lat"), 90),
        "source_url": public_url(row.get("dtlUrlAddr")) or resource_url(rsrc_id),
        "source_as_of": date_value(row.get("updYmd")),
        "booking_url": public_url(row.get("instUrlAddr")),
        "free": {"Y": True, "N": False}.get(row.get("freeYn")),
        "active": {"Y": True, "N": False}.get(row.get("usePsblYn")),
        "booking_required": {"Y": False, "N": True}.get(row.get("rsvtNdlsYn")),
        "deleted": row.get("delYn") == "Y",
    }


def load_seocho_csv(path: Path) -> list[dict]:
    content = path.read_bytes()
    try:
        lines = content.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        lines = content.decode("cp949").splitlines()
    reader = csv.DictReader(lines)
    fields = {key.strip().replace(" ", "") for key in reader.fieldnames or []}
    if not {"동주민센터", "경도", "위도"} <= fields:
        raise ToolError("INVALID_SOURCE", "서초구 CSV의 열 이름을 확인해 주세요.")
    items = []
    for row in reader:
        data = {k.strip().replace(" ", ""): v for k, v in row.items() if k}
        agency = (data.get("동주민센터") or "").strip()
        if not agency:
            continue
        address = data.get("도로명주소") or data.get("지번주소") or None
        row_id = hashlib.sha256(f"{agency}:{address}".encode()).hexdigest()[:16]
        items.append({
            "candidate_id": f"seocho:{row_id}",
            "agency_name": agency if "주민센터" in agency else f"{agency} 주민센터",
            "item_name": "수동 휠체어",
            "district": "서초구",
            "address": address,
            "longitude": coordinate(data.get("경도"), 180),
            "latitude": coordinate(data.get("위도"), 90),
            "phone": data.get("연락처") or None,
            "source_url": SEOCHO_FILE,
            "source_as_of": date_value(data.get("데이터기준일자")),
            "public_status_url": SEOCHO_STATUS,
            "free": True,
            "eligible_district": "서초구",
            "rental_months": 2,
        })
    return items


class SearchInput(BaseModel):
    item_type: ItemType
    district_codes: list[District] = Field(min_length=1, max_length=2)
    query_date: date | None = None


class DetailsInput(BaseModel):
    provider_resource_ids: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,50}$")]] = Field(min_length=1, max_length=30)


class PlaceInput(BaseModel):
    query: Text
    district_hint: District | None = None


class Coordinates(BaseModel):
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)

    def pair(self) -> str:
        return f"{self.longitude},{self.latitude}"


def kakao_links(agency_name: str, address: str | None, *, demo: bool, destination=None, origin=None) -> dict[str, str]:
    if demo:
        return {}

    base = "https://map.kakao.com/link"
    try:
        point = Coordinates.model_validate(destination)
    except ValidationError:
        query = (address or "").strip() or agency_name.strip()
        return {"map_url": f"{base}/search/{quote(query, safe='')}"} if query else {}

    name = quote(agency_name, safe="")
    target = f"{name},{point.latitude},{point.longitude}"
    links = {"map_url": f"{base}/map/{target}"}
    try:
        start = Coordinates.model_validate(origin)
    except ValidationError:
        return links
    start_label = quote("출발지", safe="")
    links["directions_url"] = f"{base}/by/car/{start_label},{start.latitude},{start.longitude}/{target}"
    return links


class DriveInput(BaseModel):
    origin: Coordinates
    destination: Coordinates
    departure_at: AwareDatetime


class HolidayInput(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


@dataclass
class Tool:
    name: str
    description: str
    inputs: type[BaseModel]
    source: str
    execute: Callable

    def definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.inputs.model_json_schema(),
            },
        }

    def run(self, **arguments) -> dict:
        try:
            data = self.execute(self.inputs.model_validate(arguments))
            return {"ok": True, "data": data, "meta": {"source": self.source, "queried_at": now().isoformat()}}
        except ValidationError:
            error = ToolError("BAD_ARGUMENT", "조회 인자 형식이 올바르지 않습니다.")
        except ToolError as exc:
            error = exc
        except (KeyError, TypeError, ValueError, OSError, ElementTree.ParseError):
            error = ToolError("UPSTREAM_ERROR", "조회 결과를 처리할 수 없습니다.")
        return {"ok": False, "error": {"code": error.code, "message": error.message}}


class Providers:
    def __init__(self, mode: str, eshare_enabled: bool = True):
        self.mode = mode
        self.eshare_enabled = eshare_enabled
        self.tools = {
            tool.name: tool for tool in (
                Tool("find_rental_items", "지역에서 요청 품목의 대여 후보를 찾을 때 사용", SearchInput, "공유누리", self.find),
                Tool("get_rental_details", "후보의 자원번호로 무료 여부와 대여 조건을 알아볼 때 사용", DetailsInput, "공유누리", self.details),
                Tool("resolve_place", "장소명이나 주소를 경로 계산용 좌표로 바꿀 때 사용", PlaceInput, "카카오맵", self.place),
                Tool("get_drive_estimate", "자동차 출발·도착 가능 여부에 필요한 예상 이동시간을 구할 때 사용", DriveInput, "카카오모빌리티", self.drive),
                Tool("get_public_holidays", "방문 날짜나 대여 기간의 공휴일 정보를 확인할 때 사용", HolidayInput, "한국천문연구원", self.holidays),
            )
        }
        if mode == "demo":
            for tool in self.tools.values():
                tool.source = "데모 데이터"
        elif not eshare_enabled:
            self.tools["find_rental_items"].source = "공유누리 데모 데이터와 서초구 공개자료"
            self.tools["get_rental_details"].source = "공유누리 데모 데이터"

    def find(self, args: SearchInput) -> dict:
        if self.mode == "demo":
            return {"items": demo_items(args), "query_date": args.query_date, "warnings": []}
        items, warnings = [], []
        if self.eshare_enabled:
            for district in args.district_codes:
                try:
                    items.extend(self.share_list(district, args.item_type))
                except (ToolError, ValueError) as exc:
                    code = exc.code if isinstance(exc, ToolError) else "UPSTREAM_ERROR"
                    warnings.append({"code": code, "message": f"공유누리 {district}의 물품 목록을 확인하지 못했습니다."})
        else:
            items.extend(demo_items(args))
        csv_path = os.getenv("SEOCHO_WHEELCHAIR_CSV", "").strip()
        if args.item_type == "manual_wheelchair" and "서초구" in args.district_codes:
            try:
                official = load_seocho_csv(PROJECT_ROOT / csv_path if csv_path else SEOCHO_CSV)
                same_addresses = {re.sub(r"\s+", "", item["address"] or "") for item in items}
                items.extend(item for item in official if re.sub(r"\s+", "", item["address"] or "") not in same_addresses)
            except (OSError, UnicodeError, ToolError):
                warnings.append({"code": "INVALID_SOURCE", "message": "서초구 휠체어 CSV를 읽지 못했습니다."})
        return {"items": items, "query_date": args.query_date, "warnings": warnings}

    def share_list(self, district: District, item_type: ItemType) -> list[dict]:
        secret = quote(key("ESHARE_LIST_KEY"), safe="")
        url = f"{ESHARE}/eshare-openapi/rsrc/list/020000/{secret}"
        results = {}
        for page in range(1, 11):
            response = fetch(url, params={
                "ctpvCd": "11", "sggCd": DISTRICT_CODES[district], "pageNo": page, "numOfRows": 100,
            })
            rows, total = share_rows(response.json())
            for row in rows:
                if row.get("rsrcNo") and matches(str(row.get("rsrcNm") or ""), item_type):
                    results[row["rsrcNo"]] = share_candidate(row, district)
            if len(rows) < 100 or (total is not None and page * 100 >= total):
                return list(results.values())
        raise ToolError("SEARCH_LIMIT", "공유누리 지역 목록을 한 번에 모두 확인할 수 없습니다.")

    def details(self, args: DetailsInput) -> list[dict]:
        if self.mode == "demo" or not self.eshare_enabled:
            return [
                {"provider_resource_id": rsrc_id, "free": True, "active": True,
                 "booking_required": "-drill-" in rsrc_id, "source_as_of": None}
                for rsrc_id in args.provider_resource_ids
            ]
        secret = quote(key("ESHARE_DETAIL_KEY"), safe="")
        params = {"rsrcNoList": args.provider_resource_ids}
        rows, _ = share_rows(fetch(f"{ESHARE}/eshare-openapi/rsrc/detail/{secret}", params=params).json())
        result = []
        wanted = set(args.provider_resource_ids)
        for row in rows:
            if row.get("rsrcNo") not in wanted:
                continue
            details = share_candidate({**row, "rsrcNm": row.get("rsrcNm") or "공공물품"}, "서초구")
            details.pop("district")
            details.pop("agency_name")
            if row.get("lcInsttNm") or row.get("rsrcInstNm"):
                details["agency_name"] = row.get("lcInsttNm") or row["rsrcInstNm"]
            details["policy_notes"] = {
                name: str(row[field])[:500]
                for name, field in (("introduction", "rsrcIntr"), ("instructions", "atpn"), ("properties", "gdsAtrbCn"))
                if row.get(field)
            }
            result.append(details)
        return result

    def place(self, args: PlaceInput) -> list[dict]:
        if self.mode == "demo":
            return [{
                "place_id": "demo-origin", "name": f"데모 출발지 · {args.query}",
                "address": "서울시 예시 주소", "longitude": 127.01, "latitude": 37.48,
            }]
        headers = {"Authorization": f"KakaoAK {key('KAKAO_REST_API_KEY')}"}
        root = "https://dapi.kakao.com/v2/local/search"
        query = args.query if not args.district_hint or args.district_hint in args.query else f"{args.district_hint} {args.query}"
        rows = fetch(f"{root}/address.json", params={"query": query, "size": 5}, headers=headers).json()["documents"]
        if not rows:
            rows = fetch(f"{root}/keyword.json", params={"query": query, "size": 5}, headers=headers).json()["documents"]
        return [{
            "place_id": str(row.get("id") or f"{row['x']},{row['y']}"),
            "name": row.get("place_name") or row["address_name"],
            "address": row.get("road_address_name") or row["address_name"],
            "longitude": float(row["x"]), "latitude": float(row["y"]),
            "url": public_url(row.get("place_url")),
        } for row in rows]

    def drive(self, args: DriveInput) -> dict:
        if self.mode == "demo":
            seconds = 18 * 60 if args.destination.longitude >= 127 else 24 * 60
            return {"duration_seconds": seconds, "distance_m": 5800, "source_url": None, "basis": "demo"}
        headers = {"Authorization": f"KakaoAK {key('KAKAO_REST_API_KEY')}"}
        base = "https://apis-navi.kakaomobility.com/v1"
        params = {"origin": args.origin.pair(), "destination": args.destination.pair(), "summary": "true"}
        if args.departure_at <= now():
            raise ToolError("BAD_ARGUMENT", "미래 출발 시각이 필요합니다.")
        params["departure_time"] = args.departure_at.astimezone(KST).strftime("%Y%m%d%H%M")
        body = fetch(f"{base}/future/directions", params=params, headers=headers).json()
        route = next((route for route in body["routes"] if route.get("result_code") == 0), None)
        if route is None:
            raise ToolError("NO_RESULT", "미래 자동차 경로를 계산할 수 없습니다.")
        summary = route["summary"]
        seconds, meters = int(summary["duration"]), int(summary["distance"])
        if seconds < 0 or meters < 0:
            raise ToolError("UPSTREAM_ERROR", "자동차 경로 응답을 확인할 수 없습니다.")
        return {"duration_seconds": seconds, "distance_m": meters, "source_url": KAKAO_DRIVE, "basis": "future"}

    def holidays(self, args: HolidayInput) -> list[dict]:
        if self.mode == "demo":
            return []
        secret = unquote(key("DATA_GO_KR_SERVICE_KEY"))
        base = "https://apis.data.go.kr/B090041/openapi/service/SpcdeInfoService"
        response = fetch(f"{base}/getRestDeInfo", params={
            "ServiceKey": secret, "solYear": args.year, "solMonth": f"{args.month:02d}",
            "numOfRows": 40, "pageNo": 1,
        })
        xml = ElementTree.fromstring(response.content)
        code = xml.findtext("./header/resultCode")
        if code != "00":
            approval_error = xml.findtext(".//returnReasonCode")
            if approval_error in {"20", "30", "31"}:
                raise ToolError("PERMISSION_DENIED", "특일 정보 활용 승인과 인증키를 확인해 주세요.")
            raise ToolError("UPSTREAM_ERROR", "특일 정보 조회에 실패했습니다.")
        return [{
            "date": date_value(row.findtext("locdate")),
            "name": row.findtext("dateName"),
            "is_holiday": row.findtext("isHoliday") == "Y",
        } for row in xml.findall("./body/items/item")]


def demo_items(args: SearchInput) -> list[dict]:
    item = "wheelchair" if args.item_type == "manual_wheelchair" else "drill"
    items = []
    for district in args.district_codes:
        for index in range(1, 3):
            rsrc = f"demo-{item}-{DISTRICT_CODES[district]}-{index}"
            items.append({
                "candidate_id": rsrc, "provider_resource_id": rsrc, "agency_name": f"{district} 데모 대여처 {index}",
                "item_name": ITEM_LABELS[args.item_type], "district": district, "address": f"{district} 예시 주소 {index}",
                "longitude": 127.02 + index * 0.002 if district == "서초구" else 126.95 + index * 0.002,
                "latitude": 37.49, "source_url": "https://example.com/", "source_as_of": None,
                "rental_data_mode": "demo",
                "eligible_district": district, "opening_hours": (9, 18), "rental_days": 60 if item == "wheelchair" else 3,
                "booking_url": "https://example.com/" if item == "drill" else None,
            })
    return items
