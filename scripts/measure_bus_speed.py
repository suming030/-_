"""서울시 실시간 버스 위치로 '실제 운행 속도(정차 포함)'를 잰다.

- 서울시 버스위치정보조회(getBusPosByRtid)를 몇 분 간격으로 여러 번 불러
  같은 버스가 그 사이 도로를 몇 m 갔는지(구간 순번 sectOrd + 구간 안 이동거리 sectDist)를 본다.
- 정류장 간 도로 거리는 scripts/fetch_route_paths.py 로 받아 둔 backend/route_paths/*.json 을 쓴다.
- 결과: data/bus_speed/observations_<시각>.csv (원자료), data/bus_speed/summary.json (집계)

사용법:
    python scripts/measure_bus_speed.py                   # 노선 50개 무작위, 3분 간격, 30분
    python scripts/measure_bus_speed.py --routes 50 --interval 180 --minutes 30
    python scripts/measure_bus_speed.py --summarize       # 모은 원자료로 집계만 다시
API 호출 수 = 노선 수 × (분 ÷ 간격 + 1). 개발계정 하루 한도를 넘지 않게 조절한다.
"""
import argparse
import csv
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH_DIR = ROOT / "backend" / "route_paths"
OUT_DIR = ROOT / "data" / "bus_speed"
URL = "http://ws.bus.go.kr/api/rest/buspos/getBusPosByRtid"
FIELDS = ["poll_at", "route_id", "veh_id", "data_tm", "sect_ord", "sect_dist_m", "full_sect_m", "stop_flag", "pos_m"]

MIN_DT, MAX_DT = 60, 900          # 같은 버스 두 관측 사이 간격(초) 이 범위만 사용
MAX_KMH = 70                      # 이보다 빠르면 위치 오류로 보고 버림


def api_key():
    key = os.getenv("SEOUL_BUS_API_KEY", "").strip()
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("SEOUL_BUS_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key or key == "demo":
        sys.exit("SEOUL_BUS_API_KEY 가 없습니다 (.env 확인)")
    return key


def cumulative(route_id):
    """노선 순번 -> 출발점부터 그 정류장까지 도로 거리(m)"""
    d = json.loads((PATH_DIR / f"{route_id}.json").read_text(encoding="utf-8"))
    cum, total = {}, 0
    for seq, _sid, _idx, sect in sorted(d["stops"]):
        total += sect or 0
        cum[seq] = total
    return cum


def poll(key, route_id):
    qs = urllib.parse.urlencode({"serviceKey": key, "busRouteId": route_id, "resultType": "json"}, safe="%")
    with urllib.request.urlopen(f"{URL}?{qs}", timeout=20) as r:
        d = json.load(r)
    head = d.get("msgHeader", {})
    if str(head.get("headerCd")) not in ("0", "4"):     # 4 = 결과 없음(운행 버스 없음)
        raise RuntimeError(f"API 오류 {head.get('headerCd')}: {head.get('headerMsg')}")
    return (d.get("msgBody") or {}).get("itemList") or []


def collect(a):
    key = api_key()
    ids = sorted(p.stem for p in PATH_DIR.glob("*.json"))
    random.seed(a.seed)
    routes = random.sample(ids, min(a.routes, len(ids)))
    cums = {r: cumulative(r) for r in routes}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"observations_{datetime.now():%Y%m%d_%H%M}.csv"
    rounds = a.minutes * 60 // a.interval + 1
    print(f"노선 {len(routes)}개 × {rounds}회 = API {len(routes) * rounds}회 -> {out.name}", flush=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for k in range(rounds):
            t0 = time.time()
            stamp = datetime.now().strftime("%Y%m%d%H%M%S")
            n = 0
            for rid in routes:
                try:
                    items = poll(key, rid)
                except RuntimeError as e:
                    sys.exit(f"중단: {e}")
                except Exception as e:  # 네트워크 일시 오류는 건너뜀
                    print("  skip", rid, e, flush=True)
                    continue
                for it in items:
                    if it.get("isrunyn") != "1":
                        continue
                    so = int(it["sectOrd"])
                    if so not in cums[rid]:
                        continue
                    sd = float(it.get("sectDist") or 0) * 1000
                    w.writerow([stamp, rid, it["vehId"], it["dataTm"], so, round(sd), round(float(it.get("fullSectDist") or 0) * 1000),
                                it.get("stopFlag"), round(cums[rid][so] + sd)])
                    n += 1
            f.flush()
            print(f"  {k + 1}/{rounds} {datetime.now():%H:%M:%S} 버스 {n}대", flush=True)
            if k + 1 < rounds:
                time.sleep(max(0, a.interval - (time.time() - t0)))
    return out


def summarize():
    rows = []
    for f in sorted(OUT_DIR.glob("observations_*.csv")):
        with f.open(encoding="utf-8") as fh:
            rows += list(csv.DictReader(fh))
    by_veh = {}
    for r in rows:
        by_veh.setdefault((r["route_id"], r["veh_id"]), {})[r["data_tm"]] = r   # 같은 시각 중복 제거
    samples = []   # (route_id, dt_s, dd_m, hour)
    for (rid, _v), obs in by_veh.items():
        seq = sorted(obs.values(), key=lambda r: r["data_tm"])
        for a, b in zip(seq, seq[1:]):
            ta = datetime.strptime(a["data_tm"], "%Y%m%d%H%M%S")
            tb = datetime.strptime(b["data_tm"], "%Y%m%d%H%M%S")
            dt, dd = (tb - ta).total_seconds(), int(b["pos_m"]) - int(a["pos_m"])
            if not (MIN_DT <= dt <= MAX_DT) or dd < 0:       # 회차(순번이 처음으로 돌아감) 등 제외
                continue
            if dd / dt * 3.6 > MAX_KMH:
                continue
            samples.append((rid, dt, dd, ta.hour))
    if not samples:
        sys.exit("집계할 관측이 없습니다.")
    tot_d, tot_t = sum(s[2] for s in samples), sum(s[1] for s in samples)
    speeds = sorted(s[2] / s[1] * 3.6 for s in samples)
    q = lambda p: round(speeds[min(len(speeds) - 1, int(p * len(speeds)))], 1)
    per_route = {}
    for rid, dt, dd, _h in samples:
        d = per_route.setdefault(rid, [0, 0])
        d[0] += dd; d[1] += dt
    stamps = sorted(r["data_tm"] for r in rows)
    summary = {
        "measured_from": stamps[0], "measured_to": stamps[-1],
        "routes": len(per_route), "vehicles": len(by_veh),
        "samples": len(samples), "total_km": round(tot_d / 1000, 1), "total_hours": round(tot_t / 3600, 2),
        "speed_kmh": round(tot_d / tot_t * 3.6, 2),      # 거리 가중 평균 = 총 이동거리 ÷ 총 시간 (정차 포함)
        "speed_p10_p50_p90": [q(0.1), q(0.5), q(0.9)],
        "route_speed_kmh": {k: round(v[0] / v[1] * 3.6, 1) for k, v in sorted(per_route.items())},
        "note": "정차·신호 대기를 포함한 실제 운행 속도 (같은 버스의 두 위치 사이 도로 거리 ÷ 걸린 시간)",
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "route_speed_kmh"}, ensure_ascii=False, indent=2))
    return summary


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--routes", type=int, default=50)
    ap.add_argument("--interval", type=int, default=180)
    ap.add_argument("--minutes", type=int, default=30)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--summarize", action="store_true")
    a = ap.parse_args()
    if not a.summarize:
        collect(a)
    summarize()


if __name__ == "__main__":
    main()
