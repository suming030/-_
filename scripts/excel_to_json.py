"""최종 전처리 엑셀(7개 시트)을 임시 데이터(JSON)로 변환한다.

※ 엑셀은 이후 수정될 수 있다. 엑셀이 바뀌면 이 스크립트를 다시 실행하고 서버를 재시작하면 된다.
  - 행 수/값은 하드코딩하지 않는다 (몇 건이든 그대로 변환).
  - 컬럼은 '이름'으로 읽는다 (순서가 바뀌어도 무관).
  - 예상 컬럼(EXPECTED)과 비교해 누락/추가 컬럼을 보고한다.
    * 누락 컬럼: 웹 기능이 깨질 수 있으므로 오류로 중단 (--force 로 강행 가능)
    * 추가 컬럼: 경고만 하고 그대로 JSON에 포함
- 컬럼명은 엑셀 그대로 유지하고, 데이터 전처리를 다시 수행하지 않는다.
  (시설 유무 1/0 -> true/false, 빈 칸 -> null 정도의 형식 정규화만 수행)

사용법:
    python scripts/excel_to_json.py                       # data/ 폴더의 기본 엑셀
    python scripts/excel_to_json.py "경로/새엑셀.xlsx"
    python scripts/excel_to_json.py "경로/새엑셀.xlsx" --force
"""
import json
import math
import sys
from datetime import datetime
from pathlib import Path

import openpyxl

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_XLSX = ROOT / "data" / "화장실_버스_DB_최종.xlsx"   # 팀 최종본 (이전: 엔지니어링 DB 기말 전처리 완.xlsx)
OUT_DIR = ROOT / "backend" / "mock_data"
ROUTE_PATHS = ROOT / "backend" / "route_paths"   # scripts/fetch_route_paths.py 로 받은 서울시 노선 경로

# 웹 서비스가 사용하는 컬럼 (요청서 3장 기준)
EXPECTED = {
    "bus_route": ["route_id", "route_name"],
    "bus_stop": ["stop_id", "ars_id", "stop_name", "latitude", "longitude"],
    "route_stop": ["route_id", "stop_sequence", "stop_id"],
    "restroom": ["source_record_id", "restroom_name", "road_address", "lot_address",
                 "district_name", "latitude", "longitude", "phone_number",
                 "access_type", "location_type", "remarks"],
    "restroom_hours": ["source_record_id", "schedule_type", "open_time", "close_time"],
    "restroom_facility": ["source_record_id", "male_restroom_present", "female_restroom_present",
                          "shared_restroom_present", "accessible_restroom_present",
                          "diaper_changing_station_present", "emergency_bell_present",
                          "entrance_cctv_present"],
    "restroom_fixture": ["source_record_id", "male_toilet_count", "male_urinal_count",
                         "male_accessible_toilet_count", "male_accessible_urinal_count",
                         "male_child_toilet_count", "male_child_urinal_count",
                         "female_toilet_count", "female_accessible_toilet_count",
                         "female_child_toilet_count"],
}

BOOL_COLUMNS = set(EXPECTED["restroom_facility"]) - {"source_record_id"}
# ID는 엑셀에서 숫자/문자 어느 쪽으로 저장돼도 같은 형태가 되도록 통일
STR_ID_COLUMNS = {"route_id", "stop_id", "ars_id"}


def normalize(col, value):
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
    if value is None:
        return None
    if col in BOOL_COLUMNS:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(int(value))
        s = str(value).upper()
        if s in ("TRUE", "1", "Y"):
            return True
        if s in ("FALSE", "0", "N"):
            return False
        return None
    if col in STR_ID_COLUMNS and isinstance(value, (int, float)):
        return str(int(value))
    if col in ("open_time", "close_time") and not isinstance(value, str):
        return value.strftime("%H:%M") if hasattr(value, "strftime") else str(value)
    return value


def load(xlsx, force=False):
    """엑셀 7개 시트를 읽어 {테이블: [행 dict]} 로 돌려준다 (excel_to_sql.py 도 이 함수를 쓴다)."""
    if not xlsx.exists():
        sys.exit(f"[오류] 엑셀 파일을 찾을 수 없습니다: {xlsx}")

    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    print(f"원본: {xlsx}\n시트: {wb.sheetnames}\n")

    results, problems = {}, []
    for table, expected_cols in EXPECTED.items():
        if table not in wb.sheetnames:
            problems.append(f"시트 '{table}' 없음")
            continue
        rows = wb[table].iter_rows(values_only=True)
        header = [None if h is None else str(h).strip() for h in next(rows)]
        cols = [h for h in header if h]
        missing = [c for c in expected_cols if c not in cols]
        extra = [c for c in cols if c not in expected_cols]
        if missing:
            problems.append(f"[{table}] 누락 컬럼: {missing}")
        if extra:
            print(f"  [경고] {table}: 예상에 없던 컬럼 {extra} (그대로 포함)")

        records = []
        for row in rows:
            if row is None or all(v is None for v in row):
                continue
            records.append({h: normalize(h, v) for h, v in zip(header, row) if h})
        results[table] = records

    for t in wb.sheetnames:
        if t not in EXPECTED:
            print(f"  [참고] 사용하지 않는 시트: '{t}'")

    if problems:
        print("\n".join("  [오류] " + p for p in problems))
        if not force:
            sys.exit("\n변환 중단: 위 문제를 확인하세요. 그래도 진행하려면 --force")
    if "route_stop" in results and "bus_stop" in results:
        attach_road_dist(results)
    return results


def _sphere_m(a, b):
    p1, p2 = math.radians(float(a["latitude"])), math.radians(float(b["latitude"]))
    dl = math.radians(float(b["longitude"]) - float(a["longitude"]))
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6370986 * math.asin(math.sqrt(h))


def attach_road_dist(results):
    """route_stop 에 road_dist_m (직전 순번 정류장 -> 이 정류장 실제 도로 거리, m) 을 붙인다.

    값의 출처: 서울시 노선정보조회 API getStaionByRoute 의 fullSectDist (backend/route_paths/*.json).
    엑셀이 바뀌어도 (노선ID, 순번, 정류장ID) 가 API 와 같고 직전 순번도 같을 때만 넣고, 아니면 NULL.
    NULL 인 구간은 웹·SQL·분석에서 직선거리 × 1.25 로 대신한다.
    """
    stops = {str(s["stop_id"]): s for s in results["bus_stop"] if s.get("latitude") is not None}
    by_route = {}
    for rs in results["route_stop"]:
        by_route.setdefault(str(rs["route_id"]), {})[rs["stop_sequence"]] = rs
    filled = 0
    for rid, seqs in by_route.items():
        f = ROUTE_PATHS / f"{rid}.json"
        api = {}
        if f.exists():
            api = {s[0]: (str(s[1]), s[3]) for s in json.loads(f.read_text(encoding="utf-8")).get("stops", [])}
        for seq, rs in seqs.items():
            rs["road_dist_m"] = None
            prev = seqs.get(seq - 1)
            hit, hit_prev = api.get(seq), api.get(seq - 1)
            if not (prev and hit and hit_prev and hit[0] == str(rs["stop_id"]) and hit_prev[0] == str(prev["stop_id"])):
                continue
            d = hit[1]
            a, b = stops.get(str(prev["stop_id"])), stops.get(str(rs["stop_id"]))
            # 좌표 직선거리보다 지나치게 긴 값(API 경로 일부 누락 노선)은 쓰지 않음
            if d and d > 0 and a and b and d <= _sphere_m(a, b) * 5 + 200:
                rs["road_dist_m"] = int(round(d))
                filled += 1
    total = sum(1 for rs in results["route_stop"] if rs["stop_sequence"] > 1)
    print(f"  route_stop.road_dist_m: 실제 도로 거리 {filled:,} / {total:,}구간 ({100 * filled / max(1, total):.1f}%)"
          + ("" if ROUTE_PATHS.exists() else "  [참고] backend/route_paths 없음 -> 모두 NULL"))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    xlsx = Path(args[0]) if args else DEFAULT_XLSX
    results = load(xlsx, "--force" in sys.argv)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    meta = {"source_file": xlsx.name, "converted_at": datetime.now().isoformat(timespec="seconds"),
            "row_counts": {}}
    for table, records in results.items():
        (OUT_DIR / f"{table}.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        meta["row_counts"][table] = len(records)
        print(f"  {table:20s} {len(records):>7,d}건")
    (OUT_DIR / "_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n완료 -> {OUT_DIR.relative_to(ROOT)}  (서버를 재시작하면 반영됩니다)")


if __name__ == "__main__":
    main()
