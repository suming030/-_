"""실시간 버스 차량 매칭 — '내가 타고 있는 버스'를 차량 단위로 확정

아이디어: 같은 도로를 달리는 다른 노선 버스는 있어도, '같은 시각에 같은 자리'에 있는 차량은 내가 탄 버스뿐이다.

 1. 위치로 뽑은 노선 후보(상위 3개)의 운행 차량 위치를 서울시 버스위치 API로 받는다.
 2. 차량 데이터 시각(dataTm)의 내 위치를 내 GPS 기록에서 보간해, 차량과의 거리를 잰다.
    허용거리 = 기본 60m + (시각 차이 x 버스 최대 속도) — 시각이 어긋날수록 넉넉하게.
 3. 연속으로 허용거리 안에 들어온 횟수(streak)를 세션별로 누적한다.
 4. streak 2회 이상인 차량이 하나뿐이면 '확정'. 둘 이상(버스 두 대가 붙어 달림)이면 후보로 제시.
 5. 확정된 차량의 위치(+ API의 구간순번 sectOrd)로 방금 지난 정류장·방향을 정한다.

DB는 그대로: bus_route / route_stop / bus_stop 만 사용, 새 테이블 없음.
"""
import math
import time
from datetime import datetime

from backend import trip_guess as tg

BASE_TOL_M = 60          # GPS 오차 + 버스 길이
BUS_MAX_MPS = 12         # 시각 차이 1초당 허용거리 증가분 (약 43km/h)
MAX_GAP_SEC = 90         # 이보다 오래된 차량 데이터는 무시
CONFIRM_STREAK = 2
SESSION_TTL_SEC = 30 * 60
MAX_ROUTES = 3

_sessions = {}


def _dist(a, b):
    R = 6370986
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lng"] - a["lng"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _epoch(data_tm):
    """'YYYYMMDDHHMMSS' 또는 'YYYY-MM-DD HH:MM:SS' (서울 시각) -> epoch 초"""
    if not data_tm:
        return None
    digits = "".join(ch for ch in str(data_tm) if ch.isdigit())[:14]
    try:
        dt = datetime.strptime(digits, "%Y%m%d%H%M%S")
    except ValueError:
        return None
    try:
        from zoneinfo import ZoneInfo
        return dt.replace(tzinfo=ZoneInfo("Asia/Seoul")).timestamp()
    except Exception:
        return dt.timestamp()


def _user_at(points, t):
    """시각 t의 내 위치 (GPS 기록 보간) + 기록 범위를 벗어난 시간(초)"""
    pts = [p for p in points if p.get("t")]
    if not pts or t is None:
        return points[-1], 0.0
    if t <= pts[0]["t"]:
        return pts[0], pts[0]["t"] - t
    if t >= pts[-1]["t"]:
        return pts[-1], t - pts[-1]["t"]
    for a, b in zip(pts, pts[1:]):
        if a["t"] <= t <= b["t"]:
            f = 0 if b["t"] == a["t"] else (t - a["t"]) / (b["t"] - a["t"])
            return {"lat": a["lat"] + (b["lat"] - a["lat"]) * f, "lng": a["lng"] + (b["lng"] - a["lng"]) * f}, 0.0
    return pts[-1], 0.0


def _cleanup():
    now = time.time()
    for sid in [k for k, v in _sessions.items() if now - v["t"] > SESSION_TTL_SEC]:
        del _sessions[sid]


def match(provider, repo, session_id, points, route_ids):
    """points: [{lat, lng, t(epoch 초)}], route_ids: 위치 추측 상위 노선"""
    _cleanup()
    sess = _sessions.setdefault(session_id or "anon", {"t": 0, "veh": {}})
    sess["t"] = time.time()
    route_ids = list(dict.fromkeys(route_ids))[:MAX_ROUTES]

    seen = []
    for rid in route_ids:
        for v in provider.positions(rid):
            bt = v.get("t") or _epoch(v.get("data_tm"))
            if bt is not None and points[-1].get("t") and points[-1]["t"] - bt > MAX_GAP_SEC:
                continue  # 너무 오래된 차량 데이터
            me, gap = _user_at(points, bt)
            d = _dist(me, v)
            tol = BASE_TOL_M + BUS_MAX_MPS * gap
            rec = sess["veh"].setdefault(v["veh_id"], {"streak": 0, "hits": 0})
            if d <= tol:
                rec["streak"] += 1
                rec["hits"] += 1
            else:
                rec["streak"] = 0
            rec.update(vehicle=v, distance_m=round(d, 1), tolerance_m=round(tol))
            seen.append(v["veh_id"])

    # 이번에 안 보인 차량은 연속 기록 초기화
    for vid, rec in sess["veh"].items():
        if vid not in seen:
            rec["streak"] = 0

    near = sorted((r for vid, r in sess["veh"].items() if vid in seen and r["streak"] > 0),
                  key=lambda r: (-r["streak"], r["distance_m"]))
    strong = [r for r in near if r["streak"] >= CONFIRM_STREAK]

    def info(rec):
        v = rec["vehicle"]
        loc = tg.locate_on_route(repo, v["route_id"], v["lat"], v["lng"], hint_seq=v.get("sect_ord"))
        route = repo.get_route(v["route_id"])
        return {"route": route, "veh_id": v["veh_id"], "plain_no": v.get("plain_no"),
                "lat": v["lat"], "lng": v["lng"],
                "sect_ord": v.get("sect_ord"), "stop_flag": v.get("stop_flag"), "data_tm": v.get("data_tm"),
                "distance_m": rec["distance_m"], "streak": rec["streak"], **(loc or {})}

    if len(strong) == 1:
        status, matched = "confirmed", info(strong[0])
    elif len(strong) > 1:
        status, matched = "ambiguous", info(strong[0])
    elif near:
        status, matched = "checking", info(near[0])
    else:
        status, matched = "no_match", None

    return {
        "available": True,
        "provider": provider.name,
        "status": status,
        "message": {
            "confirmed": "실시간 버스 위치와 내 위치가 계속 일치해요. 타고 있는 버스를 확인했어요.",
            "ambiguous": "버스 두 대가 나란히 달리고 있어요. 조금 더 지나면 구분돼요.",
            "checking": "실시간 버스와 내 위치를 맞춰 보는 중이에요…",
            "no_match": "아직 내 위치와 겹치는 운행 차량이 없어요. 버스에 타고 있다면 잠시 후 다시 확인해요.",
        }[status],
        "matched": matched,
        "others": [info(r) for r in strong[1:3]] if status == "ambiguous" else [],
        "routes_checked": route_ids,
        "vehicles_checked": len(seen),
    }
