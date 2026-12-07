"""MySQL 8.0 저장소 — 팀원이 구축한 7개 테이블을 직접 조회.

※ 팀원 스키마를 받으면 테이블/컬럼명이 엑셀과 같은지 확인할 것 (다르면 아래 SQL만 수정).
- 반경 검색: ST_Distance_Sphere(POINT(경도, 위도), POINT(경도, 위도)) -> m 단위 직선거리
  (POINT는 x=경도, y=위도 순서임에 주의)
- 위도·경도 BETWEEN 사전 필터로 후보를 줄인 뒤 정확한 거리로 거른다 (인덱스 활용 가능).
- 상세 조회는 restroom 기준 LEFT JOIN -> 운영시간/시설/설비 행이 없어도 기본정보는 나온다.
"""
import math

import pymysql
from pymysql.cursors import DictCursor

from backend import formatters as fmt

R = "r.source_record_id, r.restroom_name, r.road_address, r.lot_address, r.district_name, " \
    "r.latitude, r.longitude, r.phone_number, r.access_type, r.location_type, r.remarks"
H = "h.schedule_type, h.open_time, h.close_time"
F = ", ".join(f"f.{c}" for c in fmt.FACILITY_COLUMNS)
X = ", ".join(f"x.{c}" for c in fmt.FIXTURE_COLUMNS)


def _split(row):
    """JOIN 결과 1행 -> (기본, 운영시간, 시설, 설비) dict. 매칭 행이 없으면 None."""
    hours = row if row.get("_has_hours") else None
    facility = row if row.get("_has_facility") else None
    fixture = row if row.get("_has_fixture") else None
    return row, hours, facility, fixture


class MySQLRepository:
    def __init__(self, conf):
        self.conf = conf

    def _query(self, sql, params=()):
        conn = pymysql.connect(**self.conf, charset="utf8mb4", cursorclass=DictCursor,
                               connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()
        finally:
            conn.close()

    def info(self):
        rows = self._query("SELECT (SELECT COUNT(*) FROM bus_stop) AS s, (SELECT COUNT(*) FROM restroom) AS r")
        return {"data_source": "mysql", "database": self.conf["database"],
                "bus_stop_count": rows[0]["s"], "restroom_count": rows[0]["r"]}

    # ── 버스 정류장 ─────────────────────────────────────────────
    def search_bus_stops(self, keyword, limit=30):
        kw = keyword.strip()
        nospace = kw.replace(" ", "")
        sql = """
            SELECT stop_id, ars_id, stop_name, latitude, longitude
            FROM bus_stop
            WHERE ars_id = %s OR ars_id LIKE %s OR REPLACE(stop_name, ' ', '') LIKE %s
            ORDER BY CASE
                       WHEN ars_id = %s THEN 0
                       WHEN REPLACE(stop_name, ' ', '') = %s THEN 1
                       WHEN ars_id LIKE %s THEN 2
                       WHEN REPLACE(stop_name, ' ', '') LIKE %s THEN 3
                       ELSE 4 END,
                     stop_name
            LIMIT %s"""
        ars_prefix = f"{kw}%" if kw.isdigit() else "__no_match__"
        rows = self._query(sql, (kw, ars_prefix, f"%{nospace}%",
                                 kw, nospace, ars_prefix, f"{nospace}%", limit))
        return [fmt.format_bus_stop(r) for r in rows]

    def get_bus_stop(self, stop_id):
        rows = self._query("SELECT stop_id, ars_id, stop_name, latitude, longitude "
                           "FROM bus_stop WHERE stop_id = %s", (stop_id,))
        if not rows:
            return None
        out = fmt.format_bus_stop(rows[0])
        routes = self._query("""
            SELECT rs.route_id, br.route_name, rs.stop_sequence
            FROM route_stop rs JOIN bus_route br ON br.route_id = rs.route_id
            WHERE rs.stop_id = %s
            ORDER BY br.route_name""", (stop_id,))
        out["routes"] = [{"route_id": str(r["route_id"]), "route_name": r["route_name"],
                          "stop_sequence": r["stop_sequence"]} for r in routes]
        return out

    def bus_stops_in_bounds(self, sw_lat, sw_lng, ne_lat, ne_lng, limit=300):
        rows = self._query("""
            SELECT stop_id, ars_id, stop_name, latitude, longitude FROM bus_stop
            WHERE latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s
            LIMIT %s""", (sw_lat, ne_lat, sw_lng, ne_lng, limit))
        return [fmt.format_bus_stop(r) for r in rows]

    def bus_stops_nearby(self, lat, lng, radius_m=500, limit=20):
        dlat = radius_m / 111_000
        dlng = radius_m / (111_000 * math.cos(math.radians(lat)))
        rows = self._query("""
            SELECT stop_id, ars_id, stop_name, latitude, longitude,
                   ST_Distance_Sphere(POINT(longitude, latitude), POINT(%s, %s)) AS distance_m
            FROM bus_stop
            WHERE latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s
            HAVING distance_m <= %s
            ORDER BY distance_m LIMIT %s""",
            (lng, lat, lat - dlat, lat + dlat, lng - dlng, lng + dlng, radius_m, limit))
        return [{**fmt.format_bus_stop(r), "distance_m": round(float(r["distance_m"]), 1)} for r in rows]

    # ── 버스 노선 ───────────────────────────────────────────────
    def search_routes(self, keyword, limit=30):
        kw = keyword.strip()
        rows = self._query("""
            SELECT br.route_id, br.route_name, COUNT(rs.stop_sequence) AS stop_count
            FROM bus_route br
            LEFT JOIN route_stop rs ON rs.route_id = br.route_id
            WHERE br.route_name LIKE %s
            GROUP BY br.route_id, br.route_name
            ORDER BY CASE WHEN br.route_name = %s THEN 0
                          WHEN br.route_name LIKE %s THEN 1 ELSE 2 END,
                     CHAR_LENGTH(br.route_name), br.route_name
            LIMIT %s""", (f"%{kw}%", kw, f"{kw}%", limit))
        return [{"route_id": str(r["route_id"]), "route_name": r["route_name"],
                 "stop_count": int(r["stop_count"])} for r in rows]

    def routes_for_stops(self, stop_ids):
        if not stop_ids:
            return []
        marks = ",".join(["%s"] * len(stop_ids))
        rows = self._query(f"SELECT DISTINCT route_id FROM route_stop WHERE stop_id IN ({marks})",
                           tuple(stop_ids))
        return [str(r["route_id"]) for r in rows]

    def get_route(self, route_id):
        rows = self._query("""
            SELECT br.route_id, br.route_name, COUNT(rs.stop_sequence) AS stop_count
            FROM bus_route br LEFT JOIN route_stop rs ON rs.route_id = br.route_id
            WHERE br.route_id = %s GROUP BY br.route_id, br.route_name""", (route_id,))
        if not rows:
            return None
        r = rows[0]
        return {"route_id": str(r["route_id"]), "route_name": r["route_name"],
                "stop_count": int(r["stop_count"])}

    def route_stops(self, route_id):
        """노선 경유 정류장 (stop_sequence 순) — route_stop ⋈ bus_stop"""
        rows = self._query("""
            SELECT rs.stop_sequence, s.stop_id, s.ars_id, s.stop_name, s.latitude, s.longitude, rs.road_dist_m
            FROM route_stop rs
            JOIN bus_stop s ON s.stop_id = rs.stop_id
            WHERE rs.route_id = %s
            ORDER BY rs.stop_sequence""", (route_id,))
        return [{"stop_sequence": int(r["stop_sequence"]), **fmt.format_bus_stop(r),
                 "road_dist_m": int(r["road_dist_m"]) if r["road_dist_m"] is not None else None} for r in rows]

    # ── 화장실 ─────────────────────────────────────────────────
    def nearby_restrooms(self, stop, radius_m, filters):
        lat0, lng0 = stop["latitude"], stop["longitude"]
        dlat = radius_m / 111_000
        dlng = radius_m / (111_000 * math.cos(math.radians(lat0)))
        # 필터 컬럼은 화이트리스트(FILTER_COLUMNS)에서만 가져오므로 문자열 결합해도 안전
        filter_sql = "".join(f" AND f.{fmt.FILTER_COLUMNS[k]} = TRUE" for k in filters)
        sql = f"""
            SELECT {R}, {H}, {F},
                   h.source_record_id IS NOT NULL AS _has_hours,
                   f.source_record_id IS NOT NULL AS _has_facility,
                   ST_Distance_Sphere(POINT(r.longitude, r.latitude), POINT(%s, %s)) AS distance_m
            FROM restroom r
            LEFT JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
            LEFT JOIN restroom_facility f ON f.source_record_id = r.source_record_id
            WHERE r.latitude  BETWEEN %s AND %s
              AND r.longitude BETWEEN %s AND %s
              {filter_sql}
            HAVING distance_m <= %s
            ORDER BY distance_m"""
        rows = self._query(sql, (lng0, lat0, lat0 - dlat, lat0 + dlat,
                                 lng0 - dlng, lng0 + dlng, radius_m))
        out = []
        for row in rows:
            base, hours, facility, _ = _split(row)
            out.append(fmt.format_restroom_summary(base, hours, facility, row["distance_m"]))
        return out

    def restrooms_in_bounds(self, sw_lat, sw_lng, ne_lat, ne_lng, filters, center=None, limit=300):
        """지도에 보이는 영역 안 화장실. center(lat, lng)가 있으면 가까운 순."""
        filter_sql = "".join(f" AND f.{fmt.FILTER_COLUMNS[k]} = TRUE" for k in filters)
        dist_sql, order, params = "NULL AS distance_m", "", []
        if center:
            dist_sql = "ST_Distance_Sphere(POINT(r.longitude, r.latitude), POINT(%s, %s)) AS distance_m"
            order = "ORDER BY distance_m"
            params = [center[1], center[0]]
        sql = f"""
            SELECT {R}, {H}, {F}, {dist_sql},
                   h.source_record_id IS NOT NULL AS _has_hours,
                   f.source_record_id IS NOT NULL AS _has_facility
            FROM restroom r
            LEFT JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
            LEFT JOIN restroom_facility f ON f.source_record_id = r.source_record_id
            WHERE r.latitude  BETWEEN %s AND %s
              AND r.longitude BETWEEN %s AND %s
              {filter_sql}
            {order}
            LIMIT %s"""
        rows = self._query(sql, (*params, sw_lat, ne_lat, sw_lng, ne_lng, int(limit)))
        out = []
        for row in rows:
            base, hours, facility, _ = _split(row)
            out.append(fmt.format_restroom_summary(base, hours, facility, row["distance_m"]))
        return out

    def get_restroom(self, restroom_id, stop=None):
        dist_sql, params = "NULL AS distance_m", []
        if stop is not None:
            dist_sql = "ST_Distance_Sphere(POINT(r.longitude, r.latitude), POINT(%s, %s)) AS distance_m"
            params = [stop["longitude"], stop["latitude"]]
        sql = f"""
            SELECT {R}, {H}, {F}, {X}, {dist_sql},
                   h.source_record_id IS NOT NULL AS _has_hours,
                   f.source_record_id IS NOT NULL AS _has_facility,
                   x.source_record_id IS NOT NULL AS _has_fixture
            FROM restroom r
            LEFT JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
            LEFT JOIN restroom_facility f ON f.source_record_id = r.source_record_id
            LEFT JOIN restroom_fixture  x ON x.source_record_id = r.source_record_id
            WHERE r.source_record_id = %s"""
        rows = self._query(sql, (*params, restroom_id))
        if not rows:
            return None
        base, hours, facility, fixture = _split(rows[0])
        return fmt.format_restroom_detail(base, hours, facility, fixture, rows[0]["distance_m"])
