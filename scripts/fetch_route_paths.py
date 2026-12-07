"""서울시 버스 노선의 실제 도로 경로와 정류장 간 도로 거리를 받아 노선별 JSON 으로 저장한다.

사용: python scripts/fetch_route_paths.py            (이미 받은 노선은 건너뜀)
      python scripts/fetch_route_paths.py --force    (전부 다시 받기)
      python scripts/fetch_route_paths.py --only 100100118

- 서울시 노선정보조회 서비스(data.go.kr) 의 두 기능을 쓴다. 키: .env 의 SEOUL_BUS_API_KEY
    busRouteInfo/getRoutePath      : 노선이 지나는 도로 좌표(순서대로)
    busRouteInfo/getStaionByRoute  : 정류장 순번·ID 와 앞 정류장부터의 도로 거리(fullSectDist, m)
- 결과: backend/route_paths/<route_id>.json
    {"route_id", "fetched_at",
     "path":  [[lat, lng], ...]                      도로 좌표 (3m 오차 안에서 점을 줄임)
     "stops": [[seq, stop_id, path_idx, sect_m], ...] 정류장 순번, 정류장 ID, path 안 위치, 앞 정류장부터 도로 거리
    }
- DB 테이블은 만들지 않는다 (화면·추천 계산용 보조 파일).
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "backend" / "route_paths"
ROUTES = ROOT / "backend" / "mock_data" / "bus_route.json"
BASE = "http://ws.bus.go.kr/api/rest"
SIMPLIFY_M = 3.0


def load_key():
    key = os.getenv("SEOUL_BUS_API_KEY", "").strip()
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("SEOUL_BUS_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key or key == "demo":
        sys.exit("SEOUL_BUS_API_KEY 가 없습니다 (.env 확인)")
    return key


def call(key, path, route_id, tries=3):
    qs = urllib.parse.urlencode({"serviceKey": key, "busRouteId": route_id, "resultType": "json"})
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{BASE}/{path}?{qs}", timeout=15) as r:
                d = json.loads(r.read().decode("utf-8"))
            head = d.get("msgHeader") or {}
            if str(head.get("headerCd")) not in ("0", "4"):
                raise RuntimeError(f"{head.get('headerCd')} {head.get('headerMsg')}")
            return (d.get("msgBody") or {}).get("itemList") or []
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def to_xy(lat0):
    k = math.cos(math.radians(lat0))
    return lambda p: (p[1] * 111320.0 * k, p[0] * 110540.0)


def simplify(pts, tol, must=()):
    """Douglas-Peucker (반복형). pts: [[lat,lng],...] → 남길 인덱스 목록. must 의 점은 반드시 남긴다."""
    if len(pts) < 3:
        return list(range(len(pts)))
    xy = list(map(to_xy(pts[0][0]), pts))
    fixed = sorted({0, len(pts) - 1, *must})
    keep = set(fixed)
    stack = list(zip(fixed, fixed[1:]))
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        far, fi = -1.0, None
        for i in range(a + 1, b):
            px, py = xy[i]
            if L2 == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
                d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > far:
                far, fi = d, i
        if fi is not None and far > tol:
            keep.add(fi)
            stack += [(a, fi), (fi, b)]
    return sorted(keep)


def snap_stops(path, stops, sect_m, window_m=500):
    """정류장을 경로의 가장 가까운 선분 위로 투영하고, 그 점을 경로에 끼워 넣는다.
    순환 노선은 출발점과 종점이 겹치므로, 정류장 간 도로 거리 누적값으로 '경로상 대략 위치'를 먼저 잡고
    그 앞뒤 window_m 안의 선분만 본다 (순서는 항상 앞으로만).
    반환: (새 경로, 정류장별 경로 인덱스)"""
    f = to_xy(path[0][0])
    pxy = list(map(f, path))
    cum = [0.0]
    for i in range(1, len(pxy)):
        cum.append(cum[-1] + math.hypot(pxy[i][0] - pxy[i - 1][0], pxy[i][1] - pxy[i - 1][1]))
    scale = cum[-1] / max(1.0, sum(sect_m))
    snaps, seg0, target = [], 0, 0.0          # (선분 i, t, 좌표)
    for s, d in zip(stops, sect_m):
        target += d * scale
        sx, sy = f(s)
        segs = [i for i in range(seg0, len(path) - 1)
                if cum[i] - window_m <= target <= cum[i + 1] + window_m]
        if not segs:
            segs = range(seg0, len(path) - 1)
        best = None
        for i in segs:
            (ax, ay), (bx, by) = pxy[i], pxy[i + 1]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((sx - ax) * dx + (sy - ay) * dy) / L2))
            e = (ax + t * dx - sx) ** 2 + (ay + t * dy - sy) ** 2
            if best is None or e < best[0]:
                best = (e, i, t)
        _, i, t = best
        if snaps and (i, t) < snaps[-1][:2]:   # 뒤로 가지 않게
            i, t = snaps[-1][:2]
        pa, pb = path[i], path[i + 1]
        snaps.append((i, t, [pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1])]))
        seg0 = i
    out, idx, k = [], [], 0
    for i, p in enumerate(path):
        out.append(p)
        while k < len(snaps) and snaps[k][0] == i:
            if snaps[k][1] == 0.0:
                idx.append(len(out) - 1)
            else:
                out.append(snaps[k][2])
                idx.append(len(out) - 1)
            k += 1
    while k < len(snaps):                       # 마지막 점에 붙는 경우
        idx.append(len(out) - 1)
        k += 1
    return out, idx


def fetch_one(key, route_id):
    raw_path = call(key, "busRouteInfo/getRoutePath", route_id)
    raw_stops = call(key, "busRouteInfo/getStaionByRoute", route_id)
    path = [[round(float(p["gpsY"]), 6), round(float(p["gpsX"]), 6)]
            for p in sorted(raw_path, key=lambda p: int(p["no"])) if p.get("gpsX") and p.get("gpsY")]
    stops = sorted(raw_stops, key=lambda s: int(s["seq"]))
    if len(path) < 2 or not stops:
        return None
    sect = [int(float(s.get("fullSectDist") or 0)) for s in stops]
    path, raw_idx = snap_stops(path, [[float(s["gpsY"]), float(s["gpsX"])] for s in stops], sect)
    keep = simplify(path, SIMPLIFY_M, must=raw_idx)
    pos = {k: n for n, k in enumerate(keep)}
    idx = [pos[i] for i in raw_idx]
    path = [[round(path[i][0], 5), round(path[i][1], 5)] for i in keep]
    return {
        "route_id": route_id,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "path": path,
        "stops": [[int(s["seq"]), s["station"], i, int(float(s.get("fullSectDist") or 0))] for s, i in zip(stops, idx)],
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    key = load_key()
    OUT.mkdir(parents=True, exist_ok=True)
    routes = json.loads(ROUTES.read_text(encoding="utf-8"))
    routes = routes if isinstance(routes, list) else routes.get("records", routes)
    ids = [args.only] if args.only else [str(r["route_id"]) for r in routes]
    todo = [r for r in ids if args.force or not (OUT / f"{r}.json").exists()]
    print(f"노선 {len(ids)}개 중 받을 노선 {len(todo)}개")
    ok = fail = 0

    def work(rid):
        try:
            data = fetch_one(key, rid)
            if data:
                (OUT / f"{rid}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                return rid, True, ""
            return rid, False, "빈 응답"
        except Exception as e:  # noqa: BLE001
            return rid, False, str(e)

    with ThreadPoolExecutor(args.workers) as ex:
        for n, (rid, good, msg) in enumerate(ex.map(work, todo), 1):
            ok += good
            fail += not good
            if not good:
                print(f"  실패 {rid}: {msg}")
            if n % 50 == 0:
                print(f"  {n}/{len(todo)} (성공 {ok}, 실패 {fail})")
    print(f"완료: 성공 {ok}, 실패 {fail}")


if __name__ == "__main__":
    main()
