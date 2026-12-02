"""실시간 위치(GPS) -> 타고 있는 버스 노선 후보 + 방금 지난 정류장 추측

급할 때 노선·정류장을 하나하나 고를 시간이 없으므로 위치만으로 추측한다.

방법 (DB 3개 테이블만 사용: bus_stop, route_stop, bus_route)
 1. 마지막 위치 반경 300m 정류장 -> 그 정류장을 지나는 노선이 후보
 2. 각 노선의 정류장을 stop_sequence 순서로 이은 선(정류장 i -> i+1 구간)에 위치를 투영
 3. 마지막 위치와 가까운 구간 = 지금 지나는 구간 -> 그 구간 시작 정류장 = '방금 지난 정류장'
 4. 이전 위치들이 그 구간 '뒤쪽'(이전 정류장 쪽)에 놓이면 진행 방향이 맞는 것
    (반대 방향 노선은 이전 위치가 '앞쪽'에 놓여 점수가 나빠진다)
 5. 점수(평균 거리 + 역방향 벌점)가 낮은 순으로 노선 후보를 정렬

한계
 - 위치 1개(정지 상태)로는 진행 방향을 알 수 없다 -> 반대 방향 후보(alt)를 함께 내려준다.
 - 같은 도로를 달리는 노선들은 구분이 어렵다 -> 후보 목록에서 한 번 눌러 고르게 한다.
"""
import math

NEAR_STOP_M = 300       # 후보 노선을 찾을 정류장 반경
ON_ROUTE_M = 150        # 노선 선(정류장 사이 직선)에서 이 거리 안이면 '노선 위'로 간주
BACK_WINDOW = 25        # 이전 위치를 찾아볼 뒤쪽 구간 수
BACK_TOLERANCE_M = 30   # GPS 오차 허용
MOVING_M = 40           # 이 이상 움직였으면 방향 판단 가능
MAX_CANDIDATES = 6

_route_cache = {}


def _xy(lat0, lng0):
    kx = 111_320 * math.cos(math.radians(lat0))
    ky = 110_540
    return lambda p: ((p["lng"] - lng0) * kx, (p["lat"] - lat0) * ky)


def _seg(p, a, b):
    """점 p에서 선분 ab까지 거리, 투영 비율 t(0~1)"""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(p[0] - qx, p[1] - qy), t


def _route_stops(repo, rid):
    if rid not in _route_cache:
        _route_cache[rid] = repo.route_stops(rid)
    return _route_cache[rid]


def _stop_brief(s):
    return {k: s[k] for k in ("stop_sequence", "stop_id", "ars_id", "stop_name", "latitude", "longitude")}


def locate_on_route(repo, route_id, lat, lng, hint_seq=None, window=3):
    """좌표가 노선의 어느 구간에 있는지 -> (방금 지난 정류장, 다음 정류장).
    hint_seq(실시간 API의 sectOrd)가 있으면 그 근처 구간만 본다 (순번 해석 차이 ±1 흡수)."""
    stops = _route_stops(repo, route_id)
    if len(stops) < 2:
        return None
    to_xy = _xy(lat, lng)
    sxy = [to_xy({"lat": s["latitude"], "lng": s["longitude"]}) for s in stops]
    rng = range(len(stops) - 1)
    if hint_seq is not None:
        idx = next((i for i, s in enumerate(stops) if s["stop_sequence"] == hint_seq), None)
        if idx is not None:
            rng = range(max(0, idx - window), min(len(stops) - 1, idx + window + 1))
    # 정류장 바로 위(두 구간 경계)면 뒤 구간을 택한다 = 그 정류장을 '방금 지난' 것으로 본다
    best = min(((round(_seg((0.0, 0.0), sxy[j], sxy[j + 1])[0], 1), -j) for j in rng), default=None)
    if best is None:
        return None
    j = -best[1]
    return {"from_seq": stops[j]["stop_sequence"], "current_stop": _stop_brief(stops[j]),
            "next_stop": _stop_brief(stops[j + 1]), "distance_m": round(best[0], 1)}


def guess(repo, points):
    """points: [{lat, lng}, ...] 오래된 것 -> 최신 순"""
    last = points[-1]
    to_xy = _xy(last["lat"], last["lng"])
    pts = [to_xy(p) for p in points]
    moved = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))

    near = repo.bus_stops_nearby(last["lat"], last["lng"], NEAR_STOP_M, limit=40)
    route_ids = repo.routes_for_stops([s["stop_id"] for s in near])

    candidates = []
    for rid in route_ids:
        stops = _route_stops(repo, rid)
        if len(stops) < 2:
            continue
        sxy = [to_xy({"lat": s["latitude"], "lng": s["longitude"]}) for s in stops]
        seglen = [math.hypot(sxy[i + 1][0] - sxy[i][0], sxy[i + 1][1] - sxy[i][1]) for i in range(len(stops) - 1)]
        cum = [0.0]
        for L in seglen:
            cum.append(cum[-1] + L)

        legs = []  # 이 노선 위에서 가능한 '지금 위치' 후보들 (왕복이면 보통 2개)
        for j in range(len(stops) - 1):
            d, t = _seg(pts[-1], sxy[j], sxy[j + 1])
            if d > ON_ROUTE_M:
                continue
            prog = cum[j] + t * seglen[j]
            dists, penalty, prev = [d], 0.0, prog
            for p in reversed(pts[:-1]):
                best_d, best_prog = None, None
                for k in range(max(0, j - BACK_WINDOW), j + 1):
                    dk, tk = _seg(p, sxy[k], sxy[k + 1])
                    if best_d is None or dk < best_d:
                        best_d, best_prog = dk, cum[k] + tk * seglen[k]
                dists.append(best_d)
                if best_prog > prev + BACK_TOLERANCE_M:   # 이전 위치가 앞쪽 -> 역방향
                    penalty += best_prog - prev
                prev = min(prev, best_prog)
            score = sum(dists) / len(dists) + 0.5 * penalty
            legs.append({"score": score, "dist": d, "j": j})

        if not legs:
            continue
        legs.sort(key=lambda x: x["score"])
        # 같은 지점 근처의 연속 구간은 하나로 보고, 멀리 떨어진 구간(반대 방향)을 alt로
        best = legs[0]
        alt = next((lg for lg in legs[1:] if abs(lg["j"] - best["j"]) > 3), None)

        def leg_info(lg):
            j = lg["j"]
            return {"from_seq": stops[j]["stop_sequence"],
                    "current_stop": _stop_brief(stops[j]),
                    "next_stop": _stop_brief(stops[j + 1]),
                    "distance_m": round(lg["dist"], 1),
                    "score": round(lg["score"], 1)}

        route = repo.get_route(rid)
        candidates.append({
            "route": route,
            **leg_info(best),
            # 정지 상태면 방향을 모르므로 반대 방향도 제시, 움직였어도 점수가 비슷하면 제시
            "alt": leg_info(alt) if alt and (moved < MOVING_M or alt["score"] - best["score"] < 25) else None,
        })

    candidates.sort(key=lambda c: (c["score"], len(c["route"]["route_name"] or "")))
    candidates = candidates[:MAX_CANDIDATES]

    if not candidates:
        confidence = "none"
    elif moved < MOVING_M:
        confidence = "low"
    elif len(candidates) == 1 or candidates[1]["score"] - candidates[0]["score"] > 30:
        confidence = "high"
    else:
        confidence = "medium"

    return {
        "moved_m": round(moved, 1),
        "point_count": len(points),
        "confidence": confidence,
        "message": {
            "none": "근처에 버스 노선이 없습니다. 버스 정류장 300m 이내에서 다시 시도해 주세요.",
            "low": "아직 이동 거리가 짧아 방향이 불확실해요. 버스가 움직이면 자동으로 더 정확해져요.",
            "medium": "같은 길을 지나는 노선이 여러 개예요. 타고 있는 버스를 한 번 눌러 확인해 주세요.",
            "high": "타고 있는 버스를 찾았어요.",
        }[confidence],
        "candidates": candidates,
    }
