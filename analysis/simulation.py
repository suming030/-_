"""
실용성 검증 시뮬레이션: 기존 방식 vs 추천 방식 (삽입 SQL 사용)

- 기존 방식: 화장실이 급해지면 '바로 다음 정류장'에서 내린 뒤 가장 가까운 화장실로 걸어감
- 추천 방식: 앞으로 지나갈 정류장 10개 중 (버스 이동시간 + 도보시간)이 가장 짧은 정류장에서 내림
  (웹 서비스 backend/recommend.py 와 같은 계산식·운영시간 판정 규칙)
- 버스 이동시간 = 정류장 간 실제 도로 거리(route_stop.road_dist_m, 서울시 노선정보조회 API) ÷ 실측 운행 속도
  (서울시 실시간 버스 위치로 잰 정차·신호 포함 속도, scripts/measure_bus_speed.py)
- 도보시간 = 직선거리 × 실측 우회 계수(T map 보행 경로 표본, scripts/measure_walk_detour.py) ÷ 4km/h
- --legacy: 이전 가정값(직선 × 1.25, 20km/h + 정차 20초, 도보 × 1.3)으로 계산 (보고서 이전 판 재현)

DB 조회는 모두 파이썬 코드 안의 SQL(삽입 SQL)로 수행한다.
  python simulation.py                     -> MySQL restroom_bus_db 접속 (PyMySQL)
  python simulation.py --sqlite db.sqlite  -> 같은 데이터를 담은 SQLite 파일로 실행 (MySQL 없을 때)

출력(out/ 폴더): simulation_results.xlsx, fig1~fig5 그래프 PNG
필요 패키지: pymysql(MySQL 사용 시), pandas, matplotlib, scikit-learn, openpyxl
"""
import argparse
import math
import random
from datetime import datetime
from pathlib import Path

import pandas as pd

# ── 계산 상수: backend/recommend.py 와 동일 (버스 속도·도보 우회 계수는 실측값) ──────
BUS_SPEED_KMH = 13.5        # 서울시 실시간 버스 위치로 잰 운행 속도(정차·신호 포함), 노선 44개 1,178회 관측, 2026-12-07 19:21~19:38 (data/bus_speed)
BUS_DWELL_SEC = 0           # 정차 시간은 실측 속도에 이미 포함
BUS_ROAD_FACTOR = 1.25      # 도로 거리(route_stop.road_dist_m)가 없는 구간만: 직선거리 -> 도로거리 보정
WALK_SPEED_KMH = 4.0        # 보행 속도
WALK_DETOUR_FACTOR = 1.44   # T map 보행 경로 ÷ 직선거리, 정류장-화장실 300쌍 실측 (data/walk_detour)
CIRCULAR_GAP_M = 300        # 첫/마지막 정류장이 이 거리 이내면 순환 노선
EARTH_RADIUS_M = 6370986    # MySQL ST_Distance_Sphere 기본 반지름과 동일

MAX_STOPS = 10              # 추천 방식이 살펴보는 정류장 수
RADIUS_M = 500              # 정류장-화장실 탐색 반경 (서비스 기본값)
BASELINE_MAX_M = 2000       # 기존 방식: 다음 정류장 500m 안에 없으면 2km까지 넓혀 가장 가까운 곳으로 감
SAMPLES_PER_ROUTE = 4       # 노선마다 무작위로 고르는 '현재 정류장' 수
SEED = 2026

# 시뮬레이션 시각 (수요일 기준, 운영시간 판정에 사용)
TIME_SLOTS = {"08:00 출근": (8, 0), "14:00 낮": (14, 0), "23:30 심야": (23, 30)}
WEEKDAY = 2  # 0=월 ... 2=수

BUS_M_PER_MIN = BUS_SPEED_KMH * 1000 / 60
WALK_M_PER_MIN = WALK_SPEED_KMH * 1000 / 60

# 시간 계산 매개변수 (민감도 분석에서 하나씩 바꿔 다시 계산)
#   road: "db" = route_stop.road_dist_m(실제 도로 거리) 사용, 없으면 직선 × road_factor / "straight" = 모두 직선 × road_factor
BASE_PARAMS = {"bus_kmh": BUS_SPEED_KMH, "dwell_sec": BUS_DWELL_SEC, "road": "db",
               "road_factor": BUS_ROAD_FACTOR, "walk_factor": WALK_DETOUR_FACTOR, "walk_kmh": WALK_SPEED_KMH}
# 이전 가정값 (직선거리 × 1.25, 20km/h + 정차 20초, 도보 × 1.3) — --legacy 로 실행하면 이 값으로 계산
LEGACY_PARAMS = {"bus_kmh": 20.0, "dwell_sec": 20, "road": "straight",
                 "road_factor": 1.25, "walk_factor": 1.3, "walk_kmh": 4.0}
LEGACY_SENSITIVITY = [("버스 15km/h (느림)", {"bus_kmh": 15.0}), ("버스 25km/h (빠름)", {"bus_kmh": 25.0}),
                      ("도로 보정 1.1", {"road_factor": 1.1}), ("도로 보정 1.4", {"road_factor": 1.4}),
                      ("도보 보정 1.2", {"walk_factor": 1.2}), ("도보 보정 1.4", {"walk_factor": 1.4})]
# 기본 계산의 민감도: 실측 자료의 범위로 값을 바꿔 본다
SENSITIVITY = [("버스 9.7km/h (실측 노선 하위 10%)", {"bus_kmh": 9.7}),
               ("버스 16.1km/h (실측 노선 상위 10%)", {"bus_kmh": 16.1}),
               ("버스 거리: 도로 거리 대신 직선 × 1.25", {"road": "straight"}),
               ("도보 우회 1.35 (T map 실측 중앙값)", {"walk_factor": 1.35}),
               ("이전 가정값 전체 (직선 × 1.25, 20km/h + 정차 20초, 도보 × 1.3)", LEGACY_PARAMS)]


# ── DB 접속 (삽입 SQL) ─────────────────────────────────────────────
class DB:
    """MySQL(PyMySQL) 또는 SQLite 에 같은 SQL 을 실행한다. SQL 의 %s 는 매개변수 자리."""

    def __init__(self, sqlite_path=None, **mysql_conf):
        if sqlite_path:
            import sqlite3
            self.conn = sqlite3.connect(sqlite_path)
            self.conn.row_factory = sqlite3.Row
            self.mark = "?"
        else:
            import pymysql
            self.conn = pymysql.connect(charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, **mysql_conf)
            self.mark = "%s"

    def query(self, sql, params=()):
        cur = self.conn.cursor()
        cur.execute(sql.replace("%s", self.mark), params)
        return [dict(r) for r in cur.fetchall()]


SQL_ROUTES = """
    SELECT br.route_id, br.route_name, COUNT(*) AS stop_count
    FROM bus_route br
    JOIN route_stop rs ON rs.route_id = br.route_id
    GROUP BY br.route_id, br.route_name
    ORDER BY br.route_id"""

SQL_ROUTE_STOPS = """
    SELECT rs.stop_sequence, s.stop_id, s.stop_name, s.latitude, s.longitude, rs.road_dist_m
    FROM route_stop rs
    JOIN bus_stop s ON s.stop_id = rs.stop_id
    WHERE rs.route_id = %s
    ORDER BY rs.stop_sequence"""

# 정류장 주변 화장실: 위도·경도 사각형으로 먼저 거른다 (idx_restroom_location 인덱스 사용)
SQL_RESTROOMS_IN_BOX = """
    SELECT r.source_record_id, r.restroom_name, r.district_name, r.latitude, r.longitude,
           h.schedule_type, h.open_time, h.close_time
    FROM restroom r
    JOIN restroom_hours h ON h.source_record_id = r.source_record_id
    WHERE r.latitude  BETWEEN %s AND %s
      AND r.longitude BETWEEN %s AND %s"""


# ── 계산 함수: backend/recommend.py 와 동일 ─────────────────────────
def dist_m(a_lat, a_lng, b_lat, b_lng):
    """두 좌표 사이 직선거리(m). MySQL ST_Distance_Sphere 와 같은 하버사인 공식."""
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def to_min(t):
    h, m = str(t)[:5].split(":")
    return int(h) * 60 + int(m)


def open_status(row, at_min, weekday):
    """open / closed / unknown (recommend.open_status 와 같은 규칙, 25:00 방식 자정 넘김 포함)"""
    st = row["schedule_type"]
    if st == "미기재" or row["open_time"] is None:
        return "unknown"          # 보완값 -> 추천은 하되 '미확인'
    if st == "상시":
        return "open"
    if st == "정시_평일" and weekday >= 5:
        return "closed"
    start, end = to_min(row["open_time"]), to_min(row["close_time"])
    inside = start <= at_min < end or start <= at_min + 24 * 60 < end
    return "open" if inside else "closed"


class Finder:
    """정류장 주변 화장실 조회 (정류장별 결과를 캐시해 같은 SQL 을 반복하지 않음)"""

    def __init__(self, db):
        self.db, self.cache, self.sql_calls = db, {}, 0

    def around(self, stop, radius_m):
        key = (stop["stop_id"], radius_m)
        if key not in self.cache:
            lat, lng = stop["latitude"], stop["longitude"]
            dlat = radius_m / 111_000
            dlng = radius_m / (111_000 * math.cos(math.radians(lat)))
            rows = self.db.query(SQL_RESTROOMS_IN_BOX, (lat - dlat, lat + dlat, lng - dlng, lng + dlng))
            self.sql_calls += 1
            out = []
            for r in rows:
                d = dist_m(lat, lng, float(r["latitude"]), float(r["longitude"]))
                if d <= radius_m:
                    out.append({**r, "distance_m": d})
            out.sort(key=lambda r: r["distance_m"])
            self.cache[key] = out
        return self.cache[key]

    def best(self, stop, radius_m, at_min, weekday):
        """반경 안에서 이용 가능한(운영 중 또는 미확인) 가장 가까운 화장실"""
        for r in self.around(stop, radius_m):
            if open_status(r, at_min, weekday) != "closed":
                return r
        return None


def upcoming_stops(stops, idx, max_stops):
    """현재 정류장 이후 정류장 (순환 노선은 처음 정류장들을 이어 붙임)"""
    ahead = stops[idx + 1: idx + 1 + max_stops]
    first, last = stops[0], stops[-1]
    if len(ahead) < max_stops and len(stops) > 2 and \
            dist_m(first["latitude"], first["longitude"], last["latitude"], last["longitude"]) <= CIRCULAR_GAP_M:
        ahead = ahead + stops[1: idx][: max_stops - len(ahead)]
    return ahead


def seg_road_m(prev, stop, p):
    """직전 정류장 -> 이 정류장 버스 이동거리: DB 의 실제 도로 거리, 없으면 직선거리 × 도로 보정"""
    if p["road"] == "db" and stop.get("road_dist_m"):
        return float(stop["road_dist_m"]), True
    return dist_m(prev["latitude"], prev["longitude"], stop["latitude"], stop["longitude"]) * p["road_factor"], False


def simulate_trip(finder, stops, idx, at_min, weekday, p=BASE_PARAMS):
    bus_mpm, walk_mpm = p["bus_kmh"] * 1000 / 60, p["walk_kmh"] * 1000 / 60
    current = stops[idx]
    ahead = upcoming_stops(stops, idx, MAX_STOPS)
    if not ahead:
        return None

    # 정류장별 버스 이동시간 (누적 도로거리 / 속도 + 중간 정차)
    candidates, ride_m, prev, road_segs = [], 0.0, current, 0
    for k, stop in enumerate(ahead, start=1):
        seg, is_road = seg_road_m(prev, stop, p)
        ride_m += seg
        road_segs += is_road
        prev = stop
        ride_min = ride_m / bus_mpm + max(0, k - 1) * p["dwell_sec"] / 60
        r = finder.best(stop, RADIUS_M, at_min, weekday)
        walk_min = r["distance_m"] * p["walk_factor"] / walk_mpm if r else None
        candidates.append({"k": k, "stop": stop, "ride_min": ride_min, "restroom": r, "walk_min": walk_min,
                           "total_min": ride_min + walk_min if r else None})

    nxt = candidates[0]
    # 기존 방식: 다음 정류장 하차 후 가장 가까운 이용 가능 화장실 (500m 안에 없으면 2km까지)
    base_r = nxt["restroom"] or finder.best(nxt["stop"], BASELINE_MAX_M, at_min, weekday)
    if base_r is None:
        return None  # 2km 안에도 없음 -> 비교 불가
    base_walk = base_r["distance_m"] * p["walk_factor"] / walk_mpm
    base_total = nxt["ride_min"] + base_walk

    # 추천 방식: 총 예상시간 최소 (동점이면 가까운 정류장)
    pool = [c for c in candidates if c["total_min"] is not None]
    if pool:
        best = min(pool, key=lambda c: (c["total_min"], c["k"]))
        prop_total, prop_k, prop_stop, prop_r = best["total_min"], best["k"], best["stop"], best["restroom"]
    else:  # 10정류장 안 500m 화장실 없음 -> 기존 방식과 동일하게 행동
        prop_total, prop_k, prop_stop, prop_r = base_total, 1, nxt["stop"], base_r

    # 결정트리 특징값
    cnt_next = sum(1 for r in finder.around(nxt["stop"], RADIUS_M) if open_status(r, at_min, weekday) != "closed")
    later = [c for c in candidates[1:]]
    cnt_later = sum(1 for c in later for r in finder.around(c["stop"], RADIUS_M)
                    if open_status(r, at_min, weekday) != "closed")
    gaps = [dist_m(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
            for a, b in zip([current] + ahead[:-1], ahead)]

    return {
        "current_stop": current["stop_name"],
        "next_stop": nxt["stop"]["stop_name"],
        "base_restroom": base_r["restroom_name"],
        "base_walk_m": round(base_r["distance_m"] * p["walk_factor"]),
        "base_total_min": round(base_total, 2),
        "prop_stop": prop_stop["stop_name"],
        "prop_stops_ahead": prop_k,
        "prop_restroom": prop_r["restroom_name"],
        "prop_restroom_id": prop_r["source_record_id"],
        "prop_total_min": round(prop_total, 2),
        "saving_min": round(base_total - prop_total, 2),
        # 개선안: 기존 방식 후보(다음 정류장의 최근접 화장실)도 추천 후보에 넣음 -> 기존보다 늦어질 수 없음
        "improved_total_min": round(min(prop_total, base_total), 2),
        "road_segments": road_segs, "segments": len(ahead),
        "next_nearest_m": round(base_r["distance_m"]),
        "next_open_count_500m": cnt_next,
        "later_open_count_500m": cnt_later,
        "avg_stop_gap_m": round(sum(gaps) / len(gaps)),
        "district": base_r["district_name"],
    }


def load_routes(db):
    routes = db.query(SQL_ROUTES)
    for rt in routes:
        rt["stops"] = db.query(SQL_ROUTE_STOPS, (rt["route_id"],))
        for s in rt["stops"]:
            s["latitude"], s["longitude"] = float(s["latitude"]), float(s["longitude"])
    return routes


def run(db, p=BASE_PARAMS, finder=None, routes=None):
    random.seed(SEED)
    finder = finder or Finder(db)
    routes = routes or load_routes(db)
    rows = []
    for rt in routes:
        stops = rt["stops"]
        if len(stops) < 3:
            continue
        idxs = random.sample(range(len(stops) - 1), min(SAMPLES_PER_ROUTE, len(stops) - 1))
        for idx in idxs:
            for slot, (hh, mm) in TIME_SLOTS.items():
                res = simulate_trip(finder, stops, idx, hh * 60 + mm, WEEKDAY, p)
                if res:
                    rows.append({"time_slot": slot, "route_name": rt["route_name"],
                                 "from_seq": stops[idx]["stop_sequence"], **res})
    df = pd.DataFrame(rows)
    print(f"노선 {len(routes)}개, 시뮬레이션 {len(df)}건, 화장실 조회 SQL {finder.sql_calls}회")
    return df, finder, routes


def coverage(db, finder):
    """정류장 화장실 사각지대: 반경 500m 안에 이용 가능한 화장실이 없는 정류장 비율 (시각별)"""
    stops = db.query("SELECT stop_id, stop_name, latitude, longitude FROM bus_stop "
                     "WHERE stop_id IN (SELECT DISTINCT stop_id FROM route_stop)")
    out = []
    for s in stops:
        s["latitude"], s["longitude"] = float(s["latitude"]), float(s["longitude"])
        rec = {"stop_id": s["stop_id"], "stop_name": s["stop_name"],
               "latitude": s["latitude"], "longitude": s["longitude"]}
        for slot, (hh, mm) in TIME_SLOTS.items():
            rec[slot] = finder.best(s, RADIUS_M, hh * 60 + mm, WEEKDAY) is not None
        out.append(rec)
    return pd.DataFrame(out)


def analyze(df, cov, outdir, params=BASE_PARAMS):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.model_selection import train_test_split
    from sklearn.tree import DecisionTreeClassifier, export_text, plot_tree

    from matplotlib import font_manager
    have = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams["font.family"] = next((f for f in ["Malgun Gothic", "AppleGothic", "Noto Sans CJK KR", "NanumGothic"] if f in have), "sans-serif")
    plt.rcParams["axes.unicode_minus"] = False
    BLUE, ORANGE, GRAY = "#2F5597", "#E07B39", "#9E9E9E"
    slots = list(TIME_SLOTS)

    df["improved"] = df["saving_min"] >= 0.5
    df["worse"] = df["saving_min"] < -0.05
    df["situation"] = pd.cut(df["next_nearest_m"], [-1, 500, 1000, BASELINE_MAX_M],
                             labels=["500m 이내", "500m~1km", "1km~2km"])

    # 요약표
    g = df.groupby("time_slot", sort=False)
    summary = pd.DataFrame({
        "시뮬레이션 건수": g.size(),
        "기존 방식 평균(분)": g["base_total_min"].mean().round(1),
        "추천 방식 평균(분)": g["prop_total_min"].mean().round(1),
        "평균 단축(분)": g["saving_min"].mean().round(2),
        "단축 발생 비율(%)": (100 * g["improved"].mean()).round(1),
        "오히려 늦어진 비율(%)": (100 * g["worse"].mean()).round(1),
        "단축 발생 시 평균 단축(분)": g.apply(lambda x: x.loc[x["improved"], "saving_min"].mean(), include_groups=False).round(1),
        "최대 단축(분)": g["saving_min"].max().round(1),
    }).reindex(slots)
    total = {"시뮬레이션 건수": len(df), "기존 방식 평균(분)": round(df["base_total_min"].mean(), 1),
             "추천 방식 평균(분)": round(df["prop_total_min"].mean(), 1),
             "평균 단축(분)": round(df["saving_min"].mean(), 2),
             "단축 발생 비율(%)": round(100 * df["improved"].mean(), 1),
             "오히려 늦어진 비율(%)": round(100 * df["worse"].mean(), 1),
             "단축 발생 시 평균 단축(분)": round(df.loc[df["improved"], "saving_min"].mean(), 1),
             "최대 단축(분)": round(df["saving_min"].max(), 1)}
    summary.loc["전체"] = total

    by_sit = df.groupby("situation", observed=False).agg(
        건수=("saving_min", "size"), 평균단축_분=("saving_min", "mean"),
        단축비율_pct=("improved", "mean"),
        늦어진비율_pct=("saving_min", lambda v: (v < -0.05).mean())).round(3)
    by_sit["늦어진비율_pct"] = (by_sit["늦어진비율_pct"] * 100).round(1)
    by_sit["단축비율_pct"] = (by_sit["단축비율_pct"] * 100).round(1)

    # 그림 1: 시각별 평균 소요시간
    fig, ax = plt.subplots(figsize=(8, 4.8))
    x = range(len(slots))
    b = summary.loc[slots, "기존 방식 평균(분)"]
    p = summary.loc[slots, "추천 방식 평균(분)"]
    ax.bar([i - 0.2 for i in x], b, 0.4, label="기존 방식 (다음 정류장 하차)", color=GRAY)
    ax.bar([i + 0.2 for i in x], p, 0.4, label="추천 방식", color=BLUE)
    for i in x:
        ax.text(i - 0.2, b.iloc[i] + 0.1, f"{b.iloc[i]:.1f}", ha="center", fontsize=10)
        ax.text(i + 0.2, p.iloc[i] + 0.1, f"{p.iloc[i]:.1f}", ha="center", fontsize=10, color=BLUE)
    ax.set_xticks(list(x), slots)
    ax.set_ylabel("화장실까지 총 예상 소요시간 (분)")
    ax.set_title("시각별 평균 소요시간: 기존 방식 vs 추천 방식")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(outdir / "fig1_평균소요시간_비교.png", dpi=200); plt.close(fig)

    # 그림 2: 단축 시간 분포 (단축이 생긴 경우)
    fig, ax = plt.subplots(figsize=(8, 4.8))
    imp = df.loc[df["improved"], "saving_min"]
    ax.hist(imp, bins=range(0, int(imp.max()) + 2), color=BLUE, edgecolor="white")
    ax.axvline(imp.median(), color=ORANGE, ls="--", lw=2, label=f"중앙값 {imp.median():.1f}분")
    ax.set_xlabel("단축 시간 (분)"); ax.set_ylabel("건수")
    ax.set_title(f"추천으로 시간이 줄어든 {len(imp):,}건의 단축 시간 분포")
    ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(outdir / "fig2_단축시간_분포.png", dpi=200); plt.close(fig)

    # 그림 3: 다음 정류장 주변 화장실 거리별 단축 효과
    fig, ax = plt.subplots(figsize=(8, 4.8))
    labels = list(by_sit.index.astype(str))
    vals = [df.loc[df["situation"] == s, "saving_min"].values for s in by_sit.index]
    bp = ax.boxplot(vals, tick_labels=labels, patch_artist=True, showfliers=False, widths=0.5)
    for patch in bp["boxes"]:
        patch.set_facecolor("#DCE6F2"); patch.set_edgecolor(BLUE)
    lo, hi = ax.get_ylim()
    ax.set_ylim(lo, hi + (hi - lo) * 0.35)
    for i, s in enumerate(by_sit.index, start=1):
        ax.text(i, hi + (hi - lo) * 0.32, f"평균 {by_sit.loc[s, '평균단축_분']:.1f}분 · 단축 {by_sit.loc[s, '단축비율_pct']:.0f}%\n늦어짐 {by_sit.loc[s, '늦어진비율_pct']:.0f}% (n={by_sit.loc[s, '건수']:,})",
                ha="center", va="top", fontsize=9.5)
    ax.axhline(0, color="#999", lw=0.8)
    ax.set_xlabel("다음 정류장에서 가장 가까운 이용 가능 화장실까지 거리")
    ax.set_ylabel("단축 시간 (분)")
    ax.set_title("다음 정류장 주변에 화장실이 멀수록 추천 효과가 커진다")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(outdir / "fig3_상황별_단축효과.png", dpi=200); plt.close(fig)

    # 결정트리: 어떤 조건에서 추천이 1분 이상 시간을 줄이는가
    feats = {"next_nearest_m": "다음 정류장 최근접 화장실 거리(m)",
             "next_open_count_500m": "다음 정류장 500m 내 화장실 수",
             "later_open_count_500m": "이후 정류장들 500m 내 화장실 수",
             "avg_stop_gap_m": "평균 정류장 간격(m)",
             "hour": "시각"}
    df["hour"] = df["time_slot"].map({k: v[0] + v[1] / 60 for k, v in TIME_SLOTS.items()})
    X, y = df[list(feats)], df["saving_min"] >= 1.0
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.3, random_state=SEED, stratify=y)
    tree = DecisionTreeClassifier(max_depth=2, min_samples_leaf=50, random_state=SEED).fit(Xtr, ytr)
    acc_tr, acc_te = tree.score(Xtr, ytr), tree.score(Xte, yte)
    base_acc = max(yte.mean(), 1 - yte.mean())
    importance = pd.Series(tree.feature_importances_, index=list(feats.values())).sort_values(ascending=False).round(3)
    rules = export_text(tree, feature_names=list(feats.values()), decimals=0)

    fig, ax = plt.subplots(figsize=(13, 6.5))
    plot_tree(tree, feature_names=list(feats.values()), class_names=["1분 미만", "1분 이상 단축"],
              filled=True, rounded=True, impurity=False, proportion=True, fontsize=11, ax=ax)
    ax.set_title(f"결정트리: 추천이 1분 이상 시간을 줄이는 조건 (테스트 정확도 {acc_te:.1%}, 단순 다수결 {base_acc:.1%})", fontsize=13)
    fig.tight_layout(); fig.savefig(outdir / "fig4_결정트리.png", dpi=200); plt.close(fig)

    # 그림 5: 정류장 화장실 사각지대 지도 (14:00 vs 23:30)
    fig, axes = plt.subplots(1, 2, figsize=(14, 6.5), sharex=True, sharey=True)
    seoul = cov[(cov.latitude.between(37.42, 37.71)) & (cov.longitude.between(126.76, 127.19))]
    for ax, slot in zip(axes, ["14:00 낮", "23:30 심야"]):
        ok, no = seoul[seoul[slot]], seoul[~seoul[slot]]
        ax.scatter(ok.longitude, ok.latitude, s=2, c="#9DB7DE", label=f"500m 내 화장실 있음 ({len(ok):,})")
        ax.scatter(no.longitude, no.latitude, s=4, c="#C00000", label=f"사각지대 ({len(no):,}, {len(no) / len(seoul):.0%})")
        ax.set_title(f"{slot} 기준 정류장 화장실 사각지대"); ax.legend(loc="lower left", markerscale=4, frameon=True)
        ax.set_xlabel("경도"); ax.set_aspect(1 / math.cos(math.radians(37.55)))
    axes[0].set_ylabel("위도")
    fig.tight_layout(); fig.savefig(outdir / "fig5_사각지대_지도.png", dpi=200); plt.close(fig)

    cov_sum = pd.DataFrame({slot: {"정류장 수": len(seoul), "사각지대 정류장 수": int((~seoul[slot]).sum()),
                                   "사각지대 비율(%)": round(100 * (~seoul[slot]).mean(), 1)} for slot in slots}).T

    model = pd.DataFrame({"항목": ["목표", "특징값", "학습/테스트", "학습 정확도", "테스트 정확도", "비교: 단순 다수결 정확도"],
                          "값": ["단축 1분 이상 여부 분류", ", ".join(feats.values()), f"{len(Xtr)} / {len(Xte)} (7:3)",
                                f"{acc_tr:.3f}", f"{acc_te:.3f}", f"{base_acc:.3f}"]})
    assumptions = pd.DataFrame({"항목": ["버스 이동시간", "도보시간", "탐색 반경", "기존 방식", "추천 방식", "운영시간",
                                       "표본", "데이터"],
                                "내용": [(f"정류장 간 직선거리 × {params['road_factor']} ÷ {params['bus_kmh']:.0f}km/h + 중간 정류장당 {params['dwell_sec']}초 (이전 가정값)" if params["road"] == "straight" else
                                        f"정류장 간 실제 도로 거리(route_stop.road_dist_m, 서울시 노선정보조회 API, 없으면 직선 × {params['road_factor']}) ÷ 실측 운행 속도 {params['bus_kmh']}km/h(서울시 실시간 버스 위치, 정차·신호 포함) (웹 서비스와 동일)"),
                                       f"직선거리 × {params['walk_factor']}" + (" (T map 보행 경로 300쌍 실측 우회 계수)" if params["road"] != "straight" else "") + f" ÷ {params['walk_kmh']:.0f}km/h",
                                       f"정류장에서 {RADIUS_M}m",
                                       f"다음 정류장 하차 → 가장 가까운 이용 가능 화장실 ({RADIUS_M}m 안에 없으면 {BASELINE_MAX_M}m까지). 화장실 검색 시간은 0분으로 가정(보수적)",
                                       f"앞으로 {MAX_STOPS}개 정류장 중 총 예상시간 최소(반경 {RADIUS_M}m 안 화장실만). 없으면 기존 방식과 동일",
                                       "운영 종료 화장실 제외, '미기재'는 이용 가능(미확인)으로 처리, 수요일 기준",
                                       f"노선마다 현재 정류장 {SAMPLES_PER_ROUTE}곳 무작위(seed={SEED}) × 시각 {len(TIME_SLOTS)}개",
                                       "restroom_bus_db (MySQL) — 삽입 SQL로 조회"]})

    with pd.ExcelWriter(outdir / "simulation_results.xlsx") as w:
        summary.to_excel(w, sheet_name="요약")
        by_sit.to_excel(w, sheet_name="상황별_효과")
        cov_sum.to_excel(w, sheet_name="사각지대")
        model.to_excel(w, sheet_name="결정트리", index=False)
        importance.rename("중요도").to_excel(w, sheet_name="결정트리", startrow=len(model) + 2)
        pd.DataFrame({"규칙": rules.splitlines()}).to_excel(w, sheet_name="결정트리", startrow=len(model) + len(importance) + 5, index=False)
        assumptions.to_excel(w, sheet_name="가정", index=False)
        df.drop(columns=["improved", "worse", "hour"]).to_excel(w, sheet_name="시뮬레이션_전체", index=False)
    return summary, by_sit, cov_sum, importance, rules, acc_tr, acc_te, base_acc


def extras(db, df, finder, routes, outdir, p):
    """보고서 7.3 개선안 · 7.4 결정트리 평가(무작위/노선 단위 분할) · 7.6 민감도 분석"""
    from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
    from sklearn.model_selection import GroupShuffleSplit, train_test_split
    from sklearn.tree import DecisionTreeClassifier

    # 개선안 (기존 방식 후보 포함)
    df["improved_saving"] = df["base_total_min"] - df["improved_total_min"]
    def block(total, saving):
        return {"평균 소요(분)": round(df[total].mean(), 2), "평균 단축(분)": round(df[saving].mean(), 2),
                "500m~1km 평균 단축(분)": round(df.loc[df.situation == "500m~1km", saving].mean(), 2),
                "1km~2km 평균 단축(분)": round(df.loc[df.situation == "1km~2km", saving].mean(), 2),
                "오히려 늦어진 비율(%)": round(100 * (df[saving] < -0.05).mean(), 1)}
    improve = pd.DataFrame({"현재 추천 (반경 500m)": block("prop_total_min", "saving_min"),
                            "개선안": block("improved_total_min", "improved_saving")}).T

    # 결정트리 평가: 무작위(층화) 분할 vs 노선 단위 분할
    feats = ["next_nearest_m", "next_open_count_500m", "later_open_count_500m", "avg_stop_gap_m", "hour"]
    X, y = df[feats], df["saving_min"] >= 1.0
    def evaluate(tr, te):
        t = DecisionTreeClassifier(max_depth=2, min_samples_leaf=50, random_state=SEED).fit(X.iloc[tr], y.iloc[tr])
        pr = t.predict(X.iloc[te]); yt = y.iloc[te]
        cm = confusion_matrix(yt, pr, labels=[False, True])
        return {"학습/테스트": f"{len(tr):,} / {len(te):,}", "테스트 노선 수": df.iloc[te]["route_name"].nunique(),
                "정확도": round((pr == yt).mean(), 3), "다수결 정확도": round(max(yt.mean(), 1 - yt.mean()), 3),
                "정밀도": round(precision_score(yt, pr), 3), "재현율": round(recall_score(yt, pr), 3),
                "F1": round(f1_score(yt, pr), 3),
                "혼동행렬[TN,FP/FN,TP]": f"[{cm[0,0]:,} · {cm[0,1]:,} / {cm[1,0]:,} · {cm[1,1]:,}]",
                "중요 특징": ", ".join(f"{feats[i]}={v:.3f}" for i, v in enumerate(t.feature_importances_) if v > 0)}
    idx = list(range(len(df)))
    tr, te = train_test_split(idx, test_size=0.3, random_state=SEED, stratify=y)
    gtr, gte = next(GroupShuffleSplit(n_splits=1, test_size=0.3, random_state=SEED).split(X, y, groups=df["route_name"]))
    tree_eval = pd.DataFrame({"무작위 분할 (기본)": evaluate(tr, te), "노선 단위 분할 (검증)": evaluate(list(gtr), list(gte))})
    tree_eval.loc["양성 비율(%)"] = round(100 * y.mean(), 1)

    # 민감도: 가정값을 하나씩 바꿔 같은 표본을 다시 계산
    key = ["time_slot", "route_name", "from_seq"]
    base = df.set_index(key)[["prop_stops_ahead", "prop_restroom_id"]]
    sens = [{"바꾼 가정": "기본", "추천 일치율(%)": 100.0, "평균 단축(분)": round(df["saving_min"].mean(), 2),
             "단축 발생 비율(%)": round(100 * (df["saving_min"] >= 0.5).mean(), 1)}]
    for label, change in SENSITIVITY:
        d, _, _ = run(db, {**p, **change}, finder, routes)
        m = d.set_index(key)[["prop_stops_ahead", "prop_restroom_id", "saving_min"]].join(base.add_suffix("_base"), how="inner")
        same = (m.prop_stops_ahead == m.prop_stops_ahead_base) & (m.prop_restroom_id == m.prop_restroom_id_base)
        sens.append({"바꾼 가정": label, "추천 일치율(%)": round(100 * same.mean(), 1),
                     "평균 단축(분)": round(d["saving_min"].mean(), 2),
                     "단축 발생 비율(%)": round(100 * (d["saving_min"] >= 0.5).mean(), 1)})
    sens = pd.DataFrame(sens)

    road = {"버스 구간 수": int(df["segments"].sum()), "실제 도로 거리 구간": int(df["road_segments"].sum())}
    road["실제 도로 거리 비율(%)"] = round(100 * road["실제 도로 거리 구간"] / max(1, road["버스 구간 수"]), 1)
    road = pd.Series(road)

    with pd.ExcelWriter(outdir / "simulation_results.xlsx", mode="a", engine="openpyxl") as w:
        improve.to_excel(w, sheet_name="개선안")
        tree_eval.to_excel(w, sheet_name="결정트리_평가")
        sens.to_excel(w, sheet_name="민감도", index=False)
        road.rename("값").to_excel(w, sheet_name="버스거리_근거")
    return improve, tree_eval, sens, road


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", help="MySQL 대신 사용할 SQLite 파일")
    ap.add_argument("--host", default="127.0.0.1"); ap.add_argument("--port", type=int, default=3306)
    ap.add_argument("--user", default="root"); ap.add_argument("--password", default="")
    ap.add_argument("--database", default="restroom_bus_db")
    ap.add_argument("--out", default="out")
    ap.add_argument("--legacy", action="store_true", help="이전 가정값(직선거리 × 1.25 등)으로 계산")
    a = ap.parse_args()
    global SENSITIVITY
    p = LEGACY_PARAMS if a.legacy else BASE_PARAMS
    if a.legacy:
        SENSITIVITY = LEGACY_SENSITIVITY
    db = DB(a.sqlite) if a.sqlite else DB(host=a.host, port=a.port, user=a.user, password=a.password, database=a.database)
    outdir = Path(a.out); outdir.mkdir(exist_ok=True)
    t0 = datetime.now()
    df, finder, routes = run(db, p)
    cov = coverage(db, finder)
    summary, by_sit, cov_sum, imp, rules, acc_tr, acc_te, base_acc = analyze(df, cov, outdir, p)
    improve, tree_eval, sens, road = extras(db, df, finder, routes, outdir, p)
    pd.set_option("display.width", 200)
    print(summary.to_string()); print(by_sit.to_string()); print(cov_sum.to_string())
    print(imp.to_string()); print(rules)
    print(f"결정트리 정확도 학습 {acc_tr:.3f} / 테스트 {acc_te:.3f} (다수결 {base_acc:.3f})")
    print(improve.to_string()); print(tree_eval.to_string()); print(sens.to_string()); print(road.to_string())
    print(f"완료 ({(datetime.now() - t0).seconds}초) -> {outdir.resolve()}")


if __name__ == "__main__":
    main()
