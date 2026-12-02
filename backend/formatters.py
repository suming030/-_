"""DB 행(dict) -> API 응답(JSON) 변환. mock / mysql 저장소가 같은 규칙을 공유한다.

원칙
- 컬럼명은 DB(엑셀) 그대로 내려준다.
- NULL은 null 그대로 내려주고, 화면에서 '미확인/정보 없음'으로 표시한다. (0이나 false로 바꾸지 않음)
- 운영시간이 전처리 과정에서 임의 보완된 값일 수 있으면 플래그로 표시한다.
"""
from datetime import time, timedelta

BUS_STOP_COLUMNS = ["stop_id", "ars_id", "stop_name", "latitude", "longitude"]

RESTROOM_COLUMNS = [
    "source_record_id", "restroom_name", "road_address", "lot_address", "district_name",
    "latitude", "longitude", "phone_number", "access_type", "location_type", "remarks",
]
HOURS_COLUMNS = ["schedule_type", "open_time", "close_time"]
FACILITY_COLUMNS = [
    "male_restroom_present", "female_restroom_present", "shared_restroom_present",
    "accessible_restroom_present", "diaper_changing_station_present",
    "emergency_bell_present", "entrance_cctv_present",
]
FIXTURE_COLUMNS = [
    "male_toilet_count", "male_urinal_count", "male_accessible_toilet_count",
    "male_accessible_urinal_count", "male_child_toilet_count", "male_child_urinal_count",
    "female_toilet_count", "female_accessible_toilet_count", "female_child_toilet_count",
]

# 프론트 필터 키 -> restroom_facility 컬럼 (화이트리스트: SQL 인젝션 방지 겸용)
FILTER_COLUMNS = {
    "accessible": "accessible_restroom_present",
    "diaper": "diaper_changing_station_present",
    "bell": "emergency_bell_present",
    "cctv": "entrance_cctv_present",
}

# ── 데이터 의존 규칙 (엑셀이 바뀌면 여기만 수정) ──────────────────────
SCHEDULE_ALWAYS = "상시"        # 상시 개방 (00:00~24:00)
SCHEDULE_UNKNOWN = "미기재"     # 원본 미기재 -> 전처리에서 임의 보완
SCHEDULE_WEEKDAY = "정시_평일"  # 평일만 운영
# 전처리 시 미기재 운영시간을 채운 값
IMPUTED_OPEN, IMPUTED_CLOSE = "09:00", "18:00"

DISTANCE_NOTE = "지구 곡률을 고려한 직선거리(ST_Distance_Sphere 기준)이며, 실제 도보 이동거리와 다릅니다."


def parse_filters(raw):
    """'accessible,diaper' -> ['accessible', 'diaper'] (모르는 키는 무시)"""
    if not raw:
        return []
    keys = [k.strip() for k in raw.split(",")]
    return [k for k in dict.fromkeys(keys) if k in FILTER_COLUMNS]


def _hhmm(value):
    """VARCHAR('09:00') / TIME(timedelta·time) 어느 쪽으로 저장돼도 'HH:MM'으로 통일."""
    if value is None:
        return None
    if isinstance(value, timedelta):  # pymysql은 TIME을 timedelta로 반환 (24:00 표현 가능)
        total = int(value.total_seconds())
        return f"{total // 3600:02d}:{(total % 3600) // 60:02d}"
    if isinstance(value, time):
        return value.strftime("%H:%M")
    s = str(value).strip()
    return s[:5] if len(s) >= 5 else s


def _bool(value):
    """TINYINT(1)·BOOLEAN·1/0·True/False -> True/False, NULL -> None"""
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray)):
        value = int.from_bytes(value, "big")
    return bool(int(value)) if not isinstance(value, bool) else value


def _int(value):
    return None if value is None else int(value)


def format_hours(row):
    if row is None or all(row.get(c) is None for c in HOURS_COLUMNS):
        return None
    schedule_type = row.get("schedule_type")
    open_t, close_t = _hhmm(row.get("open_time")), _hhmm(row.get("close_time"))
    is_24h = schedule_type == SCHEDULE_ALWAYS or (open_t == "00:00" and close_t == "24:00")

    # 자정 넘김 표기 통일
    #  - 엑셀: 05:00~01:00 (종료 < 시작)
    #  - 팀원 MySQL: 05:00~25:00 (종료에 24시간을 더해 저장)
    #  -> API에서는 둘 다 close_time='01:00', overnight=true 로 내려준다
    overnight = False
    if close_t and len(close_t) == 5 and close_t > "24:00":
        close_t = f"{int(close_t[:2]) - 24:02d}{close_t[2:]}"
        overnight = True
    elif open_t and close_t and close_t < open_t:
        overnight = True

    # '미기재'는 원본에 운영시간이 없어서 09:00~18:00으로 채운 값 -> 확인된 시간 아님
    is_imputed = schedule_type == SCHEDULE_UNKNOWN
    # 그 외 09:00~18:00도 전처리 보완값일 가능성이 있으므로 '확인 필요'로 표시
    may_be_imputed = (not is_imputed and not is_24h
                      and open_t == IMPUTED_OPEN and close_t == IMPUTED_CLOSE)

    if is_24h:
        label = "24시간 개방"
    elif is_imputed:
        label = "운영시간 미확인"
    else:
        label = f"{open_t}~{close_t}"
        if overnight:
            label += "(익일)"
        if schedule_type == SCHEDULE_WEEKDAY:
            label = "평일 " + label

    return {
        "schedule_type": schedule_type,
        "open_time": open_t,
        "close_time": close_t,
        "is_24h": is_24h,
        "overnight": overnight,
        "is_imputed": is_imputed,
        "may_be_imputed": may_be_imputed,
        "label": label,
    }


def format_fixture(row):
    """설비 개수 행이 없거나 전부 NULL이면 None (0개로 표시하지 않기 위해)"""
    if row is None or all(row.get(c) is None for c in FIXTURE_COLUMNS):
        return None
    return {c: _int(row.get(c)) for c in FIXTURE_COLUMNS}


def format_bus_stop(row):
    out = {c: row.get(c) for c in BUS_STOP_COLUMNS}
    out["stop_id"] = str(out["stop_id"])
    out["ars_id"] = None if out["ars_id"] is None else str(out["ars_id"])
    out["latitude"] = float(out["latitude"])
    out["longitude"] = float(out["longitude"])
    return out


def format_restroom_summary(base, hours_row, facility_row, distance_m=None):
    """목록/마커용 요약 (설비 개수 제외)"""
    out = {c: base.get(c) for c in RESTROOM_COLUMNS}
    out["latitude"] = float(out["latitude"])
    out["longitude"] = float(out["longitude"])
    if distance_m is not None:
        out["distance_m"] = round(float(distance_m), 1)
    out["hours"] = format_hours(hours_row)
    out["facility"] = None if facility_row is None else {c: _bool(facility_row.get(c)) for c in FACILITY_COLUMNS}
    return out


def format_restroom_detail(base, hours_row, facility_row, fixture_row, distance_m=None):
    out = format_restroom_summary(base, hours_row, facility_row, distance_m)
    out["fixture"] = format_fixture(fixture_row)
    return out
