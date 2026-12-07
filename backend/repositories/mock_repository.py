"""임시 데이터 저장소 — backend/mock_data/*.json (엑셀 변환본)을 메모리에 올려 조회.

MySQL이 완성되기 전 시연용. MySQLRepository와 같은 반환 구조를 가진다.
JOIN은 source_record_id 기준 dict 조회로, 반경 검색은 ST_Distance_Sphere와 같은 공식으로 흉내낸다.
"""
import json
import math
from collections import defaultdict

from backend import formatters as fmt

# MySQL ST_Distance_Sphere 기본 지구 반지름 (m) — 같은 값으로 계산해야 결과가 일치한다
EARTH_RADIUS_M = 6370986


def distance_sphere(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def _load(data_dir, name):
    path = data_dir / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} 가 없습니다. 먼저 `python scripts/excel_to_json.py` 를 실행하세요.")
    return json.loads(path.read_text(encoding="utf-8"))


class MockRepository:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.bus_stops = [s for s in _load(data_dir, "bus_stop")
                          if s.get("latitude") is not None and s.get("longitude") is not None]
        self.stop_by_id = {str(s["stop_id"]): s for s in self.bus_stops}
        self.route_name = {str(r["route_id"]): r.get("route_name") for r in _load(data_dir, "bus_route")}

        self.routes_by_stop = defaultdict(list)
        self.stops_by_route = defaultdict(list)
        for rs in _load(data_dir, "route_stop"):
            self.routes_by_stop[str(rs["stop_id"])].append(rs)
            self.stops_by_route[str(rs["route_id"])].append(rs)
        for lst in self.stops_by_route.values():
            lst.sort(key=lambda rs: rs["stop_sequence"])

        self.restrooms = [r for r in _load(data_dir, "restroom")
                          if r.get("latitude") is not None and r.get("longitude") is not None]
        self.restroom_by_id = {r["source_record_id"]: r for r in self.restrooms}
        self.hours = {h["source_record_id"]: h for h in _load(data_dir, "restroom_hours")}
        self.facility = {f["source_record_id"]: f for f in _load(data_dir, "restroom_facility")}
        self.fixture = {f["source_record_id"]: f for f in _load(data_dir, "restroom_fixture")}
        meta_path = data_dir / "_meta.json"
        self.meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}

    def info(self):
        return {"data_source": "mock", "source_file": self.meta.get("source_file"),
                "converted_at": self.meta.get("converted_at"),
                "bus_stop_count": len(self.bus_stops), "restroom_count": len(self.restrooms)}

    # ── 버스 정류장 ─────────────────────────────────────────────
    def search_bus_stops(self, keyword, limit=30):
        kw = keyword.strip()
        kw_nospace = kw.replace(" ", "")
        scored = []
        for s in self.bus_stops:
            name = (s.get("stop_name") or "").replace(" ", "")
            ars = str(s.get("ars_id") or "")
            if ars == kw:
                rank = 0
            elif name == kw_nospace:
                rank = 1
            elif ars.startswith(kw) and kw.isdigit():
                rank = 2
            elif name.startswith(kw_nospace):
                rank = 3
            elif kw_nospace in name:
                rank = 4
            else:
                continue
            scored.append((rank, s.get("stop_name") or "", s))
        scored.sort(key=lambda x: (x[0], x[1]))
        return [fmt.format_bus_stop(s) for _, _, s in scored[:limit]]

    def get_bus_stop(self, stop_id):
        s = self.stop_by_id.get(str(stop_id))
        if s is None:
            return None
        out = fmt.format_bus_stop(s)
        routes = sorted(self.routes_by_stop.get(str(stop_id), []),
                        key=lambda rs: self.route_name.get(str(rs["route_id"])) or "")
        out["routes"] = [{"route_id": str(rs["route_id"]),
                          "route_name": self.route_name.get(str(rs["route_id"])),
                          "stop_sequence": rs.get("stop_sequence")} for rs in routes]
        return out

    def bus_stops_in_bounds(self, sw_lat, sw_lng, ne_lat, ne_lng, limit=300):
        found = [s for s in self.bus_stops
                 if sw_lat <= s["latitude"] <= ne_lat and sw_lng <= s["longitude"] <= ne_lng]
        return [fmt.format_bus_stop(s) for s in found[:limit]]

    def bus_stops_nearby(self, lat, lng, radius_m=500, limit=20):
        """내 위치 기준 가까운 정류장 (위치 검색용)"""
        found = []
        for s in self.bus_stops:
            if abs(s["latitude"] - lat) > 0.01 or abs(s["longitude"] - lng) > 0.013:
                continue
            d = distance_sphere(lat, lng, s["latitude"], s["longitude"])
            if d <= radius_m:
                found.append((d, s))
        found.sort(key=lambda x: x[0])
        return [{**fmt.format_bus_stop(s), "distance_m": round(d, 1)} for d, s in found[:limit]]

    # ── 버스 노선 ───────────────────────────────────────────────
    def _route_summary(self, route_id):
        return {"route_id": route_id, "route_name": self.route_name.get(route_id),
                "stop_count": len(self.stops_by_route.get(route_id, []))}

    def search_routes(self, keyword, limit=30):
        kw = keyword.strip().upper()
        scored = []
        for rid, name in self.route_name.items():
            n = (name or "").upper()
            if n == kw:
                rank = 0
            elif n.startswith(kw):
                rank = 1
            elif kw in n:
                rank = 2
            else:
                continue
            scored.append((rank, len(n), n, rid))
        scored.sort()
        return [self._route_summary(rid) for *_, rid in scored[:limit]]

    def routes_for_stops(self, stop_ids):
        """이 정류장들을 지나는 노선 ID 목록"""
        out = []
        for sid in stop_ids:
            for rs in self.routes_by_stop.get(str(sid), []):
                rid = str(rs["route_id"])
                if rid not in out:
                    out.append(rid)
        return out

    def get_route(self, route_id):
        route_id = str(route_id)
        return self._route_summary(route_id) if route_id in self.route_name else None

    def route_stops(self, route_id):
        """노선의 경유 정류장 전체 (stop_sequence 순). 같은 정류장을 두 번 지나면 두 번 나온다."""
        out = []
        for rs in self.stops_by_route.get(str(route_id), []):
            s = self.stop_by_id.get(str(rs["stop_id"]))
            if s is None:
                continue
            out.append({"stop_sequence": rs["stop_sequence"], **fmt.format_bus_stop(s),
                        "road_dist_m": rs.get("road_dist_m")})
        return out

    # ── 화장실 ─────────────────────────────────────────────────
    def nearby_restrooms(self, stop, radius_m, filters):
        lat0, lng0 = stop["latitude"], stop["longitude"]
        # SQL의 bounding box 사전 필터와 동일한 역할 (1도 위도 ≈ 111km)
        dlat = radius_m / 111_000
        dlng = radius_m / (111_000 * math.cos(math.radians(lat0)))
        cols = [fmt.FILTER_COLUMNS[k] for k in filters]

        items = []
        for r in self.restrooms:
            if abs(r["latitude"] - lat0) > dlat or abs(r["longitude"] - lng0) > dlng:
                continue
            d = distance_sphere(lat0, lng0, r["latitude"], r["longitude"])
            if d > radius_m:
                continue
            fac = self.facility.get(r["source_record_id"])
            # 필터는 TRUE인 것만 통과 (NULL=미확인은 제외)
            if cols and (fac is None or not all(fac.get(c) is True for c in cols)):
                continue
            items.append(fmt.format_restroom_summary(r, self.hours.get(r["source_record_id"]), fac, d))
        items.sort(key=lambda x: x["distance_m"])
        return items

    def restrooms_in_bounds(self, sw_lat, sw_lng, ne_lat, ne_lng, filters, center=None, limit=300):
        """지도에 보이는 영역 안 화장실 (정류장 없이 지도에 바로 표시). center가 있으면 가까운 순."""
        cols = [fmt.FILTER_COLUMNS[k] for k in filters]
        found = []
        for r in self.restrooms:
            if not (sw_lat <= r["latitude"] <= ne_lat and sw_lng <= r["longitude"] <= ne_lng):
                continue
            fac = self.facility.get(r["source_record_id"])
            if cols and (fac is None or not all(fac.get(c) is True for c in cols)):
                continue
            d = distance_sphere(center[0], center[1], r["latitude"], r["longitude"]) if center else None
            found.append((d or 0, r, fac))
        found.sort(key=lambda x: x[0])
        return [fmt.format_restroom_summary(r, self.hours.get(r["source_record_id"]), fac, d if center else None)
                for d, r, fac in found[:limit]]

    def get_restroom(self, restroom_id, stop=None):
        r = self.restroom_by_id.get(restroom_id)
        if r is None:
            return None
        d = None
        if stop is not None:
            d = distance_sphere(stop["latitude"], stop["longitude"], r["latitude"], r["longitude"])
        rid = r["source_record_id"]
        return fmt.format_restroom_detail(r, self.hours.get(rid), self.facility.get(rid),
                                          self.fixture.get(rid), d)
