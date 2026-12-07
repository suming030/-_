"""최적 하차 정류장 추천 (서비스 핵심 로직)

흐름: 노선 선택 -> 현재 정류장(stop_sequence) 선택 -> 앞으로 지나갈 정류장 추출
      -> 정류장마다 반경 내 화장실 검색 -> (버스 이동시간 + 도보시간) 최소 조합 추천

  총 예상 소요시간 = 버스 이동시간(현재 정류장 -> 하차 정류장) + 도보시간(하차 정류장 -> 화장실)

※ 한계 (화면에도 표시)
  - 버스 이동시간: 정류장 간 실제 도로 거리(DB route_stop.road_dist_m, 서울시 노선정보조회 API) / 평균 속도
    + 정차 시간으로 '추정'한다. 도로 거리가 없는 구간(NULL)만 직선거리 x 도로 보정계수를 쓴다.
    타고 있는 버스를 실시간 API로 확정하면 그 버스의 도착예정시간을 쓴다.
  - 도보시간: 기본은 직선거리 x 우회 보정계수 / 보행 속도로 '추정'한다.
    T map 키가 있으면 유력 후보 몇 곳만 실제 보행자 경로(거리·시간·길)로 바꿔 다시 고른다.
  -> 결과는 '추정 소요시간 기준 추천'이며 실제 최단 도착시간을 보장하지 않는다.

저장소(mock/MySQL)에 의존하지 않고 repo의 공통 메서드만 사용한다.
"""
import math
from datetime import datetime

from backend import formatters as fmt
from backend.route_geometry import RouteGeometry

# ── 추정 모델 상수 (발표/튜닝 시 여기만 수정) ─────────────────────────
BUS_SPEED_KMH = 13.5        # 서울시 실시간 버스 위치로 잰 운행 속도(정차·신호 포함), 노선 44개 1,178회 관측, 2026-12-07 19:21~19:38 (data/bus_speed)
BUS_DWELL_SEC = 0           # 정차 시간은 실측 속도에 이미 포함
BUS_ROAD_FACTOR = 1.25      # 도로 경로가 없는 구간만: 정류장 간 직선거리 -> 도로거리 보정
WALK_SPEED_KMH = 4.0        # 보행 속도
WALK_DETOUR_FACTOR = 1.44   # T map 보행 경로 ÷ 직선거리, 정류장-화장실 300쌍 실측 (data/walk_detour)
CIRCULAR_GAP_M = 300        # 첫/마지막 정류장이 이 거리 이내면 순환 노선으로 간주
EARTH_RADIUS_M = 6370986    # ST_Distance_Sphere 기본값과 동일

DEFAULT_MAX_STOPS = 10
MAX_MAX_STOPS = 30
ROUTE_TOP_STOPS = 4         # 실제 도보 경로를 조회할 유력 정류장 수 (추정 총시간 순)
ROUTE_PER_STOP = 2          # 정류장마다 조회할 화장실 수 (추정 도보 순)

NOTE_BUS = "버스 이동시간은 정류장 간 거리로 추정한 값입니다."
NOTE_BUS_ROAD = "버스 이동시간은 정류장 간 실제 도로 거리(서울시 노선정보)를 서울시 실시간 버스 위치로 잰 평균 운행 속도로 나눈 값입니다."
NOTE_BUS_REALTIME = "버스 이동시간은 타고 있는 차량의 서울시 실시간 도착예정시간입니다(정보가 없는 정류장은 추정치)."
NOTE_WALK = "도보시간은 직선거리에 T map 실측 우회 계수를 곱한 추정치입니다."
NOTE_WALK_ROUTE = "도보시간은 유력 후보만 T map 실제 보행자 경로로 계산했고, 나머지는 직선거리에 T map 실측 우회 계수를 곱한 추정치입니다."
NOTE_TAIL = "실제 도착시간과 다를 수 있습니다."


def _dist(a, b):
    p1, p2 = math.radians(a["latitude"]), math.radians(b["latitude"])
    dp, dl = p2 - p1, math.radians(b["longitude"] - a["longitude"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def _minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def now_seoul():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Asia/Seoul"))
    except Exception:  # tzdata 미설치 환경 -> 서버 로컬 시간
        return datetime.now()


def open_status(hours, at_minutes, weekday):
    """주어진 시각에 이용 가능한지.
    open      : 운영시간 안 (확인된 운영시간)
    closed    : 확인된 운영시간 밖 -> 추천에서 제외
    uncertain : 운영시간이 보완값일 수 있어 판단 불확실 (추천은 하되 경고)
    unknown   : 운영시간 정보 없음/미기재
    """
    if hours is None or hours.get("is_imputed"):
        return "unknown"
    if hours.get("is_24h"):
        return "open"
    o, c = hours.get("open_time"), hours.get("close_time")
    if not o or not c:
        return "unknown"
    if hours.get("schedule_type") == fmt.SCHEDULE_WEEKDAY and weekday >= 5:
        inside = False
    else:
        start, end = _minutes(o), _minutes(c)
        if hours.get("overnight"):
            end += 24 * 60
        inside = start <= at_minutes < end or start <= at_minutes + 24 * 60 < end
    if inside:
        return "open"
    return "uncertain" if hours.get("may_be_imputed") else "closed"


def upcoming_stops(stops, from_seq, max_stops):
    """현재 정류장 이후 정류장을 진행 순서대로 추출.
    - stop_sequence 기준이므로 같은 정류장을 두 번 지나는 노선도 순서대로 처리된다.
    - 순환 노선(첫/끝 정류장이 같은 곳)은 마지막 정류장 뒤에 처음 정류장들을 이어 붙인다.
    """
    idx = next((i for i, s in enumerate(stops) if s["stop_sequence"] == from_seq), None)
    if idx is None:
        return None, []
    current = stops[idx]
    ahead = [dict(s, wrapped=False) for s in stops[idx + 1: idx + 1 + max_stops]]

    if len(ahead) < max_stops and len(stops) > 2 and _dist(stops[0], stops[-1]) <= CIRCULAR_GAP_M:
        # 첫 정류장 = 마지막 정류장(같은 종점)이므로 두 번째부터 이어 붙인다
        for s in stops[1: idx]:
            if len(ahead) >= max_stops:
                break
            ahead.append(dict(s, wrapped=True))
    return current, ahead


def recommend(repo, route_id, from_seq, max_stops=DEFAULT_MAX_STOPS, radius_m=500,
              filters=(), at=None, include_current=False, alternatives=3, eta_by_seq=None, walker=None):
    """include_current=True: 버스가 현재 정류장에 정차 중이라 바로 내릴 수 있는 경우 후보에 포함
    eta_by_seq: {stop_sequence: 도착예정 초} — 실시간 API로 확정한 '내 버스'의 정류장별 도착예정시간.
                있으면 그 정류장의 버스 이동시간을 추정치 대신 이 값으로 쓴다.
    walker: 실제 도보 경로 조회기(walk_route.TmapWalker). 있으면 유력 후보의 도보를 실제 경로로 바꾼다."""
    eta_by_seq = eta_by_seq or {}
    route = repo.get_route(route_id)
    if route is None:
        raise LookupError("노선을 찾을 수 없습니다.")
    stops = repo.route_stops(route_id)
    current, ahead = upcoming_stops(stops, from_seq, max_stops)
    if current is None:
        raise LookupError("이 노선에 해당 순번(stop_sequence)의 정류장이 없습니다.")

    now = at or now_seoul()
    at_min, weekday = now.hour * 60 + now.minute, now.weekday()
    bus_m_per_min = BUS_SPEED_KMH * 1000 / 60
    walk_m_per_min = WALK_SPEED_KMH * 1000 / 60

    # 후보: (현재 정류장에서 바로 하차) + 앞으로 지나갈 정류장들
    candidates_src = ([(0, current)] if include_current else []) + \
                     [(i + 1, s) for i, s in enumerate(ahead)]

    geo = RouteGeometry(route_id, stops)
    candidates = []
    ride_m, prev = 0.0, current
    road_all = True                       # 지금까지 모든 구간이 도로 거리인지
    road_segments = 0
    bus_path = [[current["latitude"], current["longitude"]]]   # 지도에 그릴 버스 길 (현재 정류장부터)
    for stops_ahead, stop in candidates_src:
        if stops_ahead > 0:
            sect = stop.get("road_dist_m")    # DB: 직전 순번 정류장부터 실제 도로 거리 (없으면 NULL)
            if sect:
                ride_m += sect
                road_segments += 1
            else:
                ride_m += _dist(prev, stop) * BUS_ROAD_FACTOR
                road_all = False
            seg = geo.segment(prev, stop)
            bus_path += seg[1:] if seg and len(seg) > 1 else [[stop["latitude"], stop["longitude"]]]
            prev = stop
        ride_min = ride_m / bus_m_per_min + max(0, stops_ahead - 1) * BUS_DWELL_SEC / 60
        ride_basis = "estimated"
        if stops_ahead > 0 and not stop.get("wrapped") and stop["stop_sequence"] in eta_by_seq:
            ride_min = eta_by_seq[stop["stop_sequence"]] / 60
            ride_basis = "realtime"

        options, closed = [], 0
        for r in repo.nearby_restrooms(stop, radius_m, list(filters)):
            status = open_status(r.get("hours"), at_min, weekday)
            if status == "closed":
                closed += 1
                continue
            walk_m = r["distance_m"] * WALK_DETOUR_FACTOR
            walk_min = walk_m / walk_m_per_min
            options.append({**r, "open_status": status, "walk_m": round(walk_m),
                            "walk_min": round(walk_min, 1), "walk_basis": "estimated",
                            "total_min": round(ride_min + walk_min, 1)})
        options.sort(key=lambda o: o["walk_min"])

        candidates.append({
            "stop": {k: stop[k] for k in ("stop_sequence", "stop_id", "ars_id", "stop_name",
                                          "latitude", "longitude")},
            "stops_ahead": stops_ahead,
            "wrapped": stop.get("wrapped", False),
            "ride_m": round(ride_m),
            "ride_min": round(ride_min, 1),
            "ride_basis": ride_basis,
            "ride_dist_basis": "road" if (road_all and stops_ahead > 0) else ("none" if stops_ahead == 0 else "estimated"),
            "path_idx": len(bus_path) - 1,       # bus_path 에서 이 정류장 위치
            "restroom_count": len(options),
            "closed_count": closed,
            "_options": options,
        })

    walk_routed = _apply_walk_routes(candidates, walker, walk_m_per_min) if walker else 0

    for c in candidates:
        options = c.pop("_options")
        c["restroom"] = options[0] if options else None          # 도보가 가장 짧은 이용 가능 화장실
        c["restroom_confirmed"] = next((o for o in options if o["open_status"] == "open"), None)  # 운영 확인된 곳 중 최단
        c["alternatives"] = options[1: 1 + alternatives]
        c["total_min"] = options[0]["total_min"] if options else None

    def pick(key):
        pool = [(c[key]["total_min"], c["stops_ahead"], i) for i, c in enumerate(candidates) if c[key]]
        return min(pool)[2] if pool else None

    best_i, best_conf_i = pick("restroom"), pick("restroom_confirmed")
    for i, c in enumerate(candidates):
        c["is_best"] = i == best_i

    # 비교 기준: 다음 정류장에서 바로 내렸을 때
    next_stop = next((c for c in candidates if c["stops_ahead"] == 1), None)
    saving = None
    if best_i is not None and next_stop and next_stop["total_min"] is not None:
        saving = round(next_stop["total_min"] - candidates[best_i]["total_min"], 1)

    return {
        "route": route,
        "current_stop": {k: current[k] for k in ("stop_sequence", "stop_id", "ars_id", "stop_name",
                                                 "latitude", "longitude")},
        "query": {"radius_m": radius_m, "max_stops": max_stops, "filters": list(filters),
                  "include_current": include_current,
                  "evaluated_at": now.strftime("%Y-%m-%d %H:%M"), "weekday": weekday},
        "assumptions": {
            "time_basis": "realtime" if eta_by_seq else "estimated",
            "realtime_stop_count": sum(1 for c in candidates if c["ride_basis"] == "realtime"),
            "bus_speed_kmh": BUS_SPEED_KMH, "bus_dwell_sec": BUS_DWELL_SEC,
            "bus_road_factor": BUS_ROAD_FACTOR, "walk_speed_kmh": WALK_SPEED_KMH,
            "bus_road_segments": road_segments,
            "walk_detour_factor": WALK_DETOUR_FACTOR,
            "walk_route_provider": walker.name if walk_routed else None,
            "walk_routed_count": walk_routed,
            "note": " ".join([NOTE_BUS_REALTIME if eta_by_seq else (NOTE_BUS_ROAD if road_segments else NOTE_BUS),
                              NOTE_WALK_ROUTE if walk_routed else NOTE_WALK, NOTE_TAIL]),
        },
        "best_index": best_i,
        "best_confirmed_index": best_conf_i,
        "saving_vs_next_stop_min": saving,
        "candidates": candidates,
        "bus_path": bus_path,
        "bus_path_basis": "road" if geo.available else "straight",
    }


def _apply_walk_routes(candidates, walker, walk_m_per_min):
    """추정 총시간이 짧은 정류장 몇 곳 x 가까운 화장실 몇 곳만 실제 보행자 경로로 바꾼다.
    (모든 조합을 조회하면 느리고 API 한도를 금방 쓰므로 승부가 날 만한 곳만)
    실패한 조합은 추정치를 그대로 둔다. 반환: 실제 경로로 바꾼 개수"""
    ranked = sorted((c for c in candidates if c["_options"]),
                    key=lambda c: (c["_options"][0]["total_min"], c["stops_ahead"]))[:ROUTE_TOP_STOPS]
    targets = [(c, o) for c in ranked for o in c["_options"][:ROUTE_PER_STOP]]
    results = walker.routes([(c["stop"], o) for c, o in targets])
    done = 0
    for (c, o), res in zip(targets, results):
        if not res:
            continue
        walk_min = res["duration_s"] / 60 if res["duration_s"] else res["distance_m"] / walk_m_per_min
        o.update(walk_m=res["distance_m"], walk_min=round(walk_min, 1), walk_basis="route",
                 walk_path=res["path"], total_min=round(c["ride_min"] + walk_min, 1))
        done += 1
    for c in ranked:
        c["_options"].sort(key=lambda o: o["walk_min"])
    return done
