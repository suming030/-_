"""도보 우회 계수(실제 걷는 거리 ÷ 직선거리)를 T map 보행자 경로로 잰다.

- 노선 정류장과 그 반경 500m 안 화장실을 무작위로 짝지어(seed 고정) T map 보행자 경로 거리를 받는다.
- 결과: data/walk_detour/pairs.csv (원자료), data/walk_detour/summary.json (집계)
- 시뮬레이션·SQL 의 도보시간 = 직선거리 × (여기서 잰 우회 계수) ÷ 보행 속도

사용법:
    python scripts/measure_walk_detour.py              # 300쌍 (T map 호출 300회)
    python scripts/measure_walk_detour.py --pairs 300 --summarize
"""
import argparse
import csv
import json
import math
import os
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend.walk_route import TmapWalker  # noqa: E402

DATA = ROOT / "backend" / "mock_data"
OUT_DIR = ROOT / "data" / "walk_detour"
RADIUS_M = 500
MIN_STRAIGHT_M = 30     # 너무 가까운 쌍은 비율이 불안정해서 표본에서 뺀다
R = 6370986


def dist_m(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def tmap_key():
    key = os.getenv("TMAP_APP_KEY", "").strip()
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("TMAP_APP_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        sys.exit("TMAP_APP_KEY 가 없습니다 (.env 확인)")
    return key


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def sample_pairs(n, seed):
    used = {str(r["stop_id"]) for r in load("route_stop")}
    stops = [s for s in load("bus_stop") if str(s["stop_id"]) in used and s.get("latitude")]
    rooms = [r for r in load("restroom") if r.get("latitude")]
    grid = {}
    for r in rooms:
        grid.setdefault((round(r["latitude"], 2), round(r["longitude"], 2)), []).append(r)
    rnd = random.Random(seed)
    rnd.shuffle(stops)
    pairs = []
    for s in stops:
        p = (float(s["latitude"]), float(s["longitude"]))
        near = []
        for dy in (-0.01, 0, 0.01):
            for dx in (-0.01, 0, 0.01):
                for r in grid.get((round(p[0] + dy, 2), round(p[1] + dx, 2)), []):
                    d = dist_m(p, (float(r["latitude"]), float(r["longitude"])))
                    if MIN_STRAIGHT_M <= d <= RADIUS_M:
                        near.append((r, d))
        if near:
            r, d = rnd.choice(near)
            pairs.append((s, r, d))
        if len(pairs) >= n:
            break
    return pairs


def collect(n, seed):
    walker = TmapWalker(tmap_key())
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "pairs.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["stop_id", "stop_name", "source_record_id", "restroom_name", "straight_m", "route_m", "route_s"])
        ok = 0
        for i, (s, r, d) in enumerate(sample_pairs(n, seed), 1):
            a = {"latitude": float(s["latitude"]), "longitude": float(s["longitude"])}
            b = {"latitude": float(r["latitude"]), "longitude": float(r["longitude"])}
            res = walker.route(a, b)
            if res is None:     # 한도·오류: 한 번 더 시도
                time.sleep(1)
                res = walker.route(a, b)
            if res and res.get("distance_m"):
                w.writerow([s["stop_id"], s["stop_name"], r["source_record_id"], r["restroom_name"],
                            round(d, 1), res["distance_m"], res["duration_s"]])
                ok += 1
            if i % 50 == 0:
                print(f"  {i}/{n} 성공 {ok}", flush=True)
            time.sleep(0.15)
    print(f"T map 경로 {ok}쌍 -> {out}")


def summarize():
    with (OUT_DIR / "pairs.csv").open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f)]
    st = [float(r["straight_m"]) for r in rows]
    rt = [float(r["route_m"]) for r in rows]
    sec = [float(r["route_s"]) for r in rows]
    ratio = sorted(b / a for a, b in zip(st, rt))
    q = lambda p: round(ratio[min(len(ratio) - 1, int(p * len(ratio)))], 3)
    summary = {
        "pairs": len(rows),
        "detour_factor": round(sum(rt) / sum(st), 3),             # 거리 가중 = 총 경로거리 ÷ 총 직선거리
        "detour_median": round(statistics.median(ratio), 3),
        "detour_p10_p90": [q(0.1), q(0.9)],
        "mean_straight_m": round(statistics.mean(st)),
        "mean_route_m": round(statistics.mean(rt)),
        "tmap_walk_kmh": round(sum(rt) / sum(sec) * 3.6, 2),       # T map 이 쓰는 보행 속도 (참고)
        "note": "정류장-반경 500m 화장실 무작위 쌍의 T map 보행자 경로 거리 ÷ 직선거리",
    }
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args()
    if not a.summarize:
        collect(a.pairs, a.seed)
    summarize()


if __name__ == "__main__":
    main()
