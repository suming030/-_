"""최종 엑셀(7개 시트) -> MySQL 전체 설치 SQL (sql/restroom_bus_db_full.sql)

※ 엑셀이 바뀌면 이 스크립트를 다시 실행하면 된다. 행 수·값은 하드코딩하지 않는다.
  (엑셀 읽기·형식 정규화는 excel_to_json.py 의 load() 를 그대로 쓴다 -> 웹 Mock 데이터와 항상 같은 값)

만들어지는 파일 구성
  1) 데이터베이스 · 테이블 생성 : 기존 팀 스키마 그대로 (테이블 7개, 컬럼명·FK 변경 없음)
                                 + CHECK 제약조건 (값 범위·허용값 검사)
  2) 데이터 입력               : 엑셀 값 그대로 (1,000행씩 묶어서 INSERT)
                                 + route_stop.road_dist_m: 서울시 노선정보조회 API 의 정류장 간 실제 도로 거리
                                   (backend/route_paths -> excel_to_json.attach_road_dist)
  3) 뷰 3개                    : 화장실 상세 / 노선별 정류장 / 지금 운영 여부
  4) 입력 확인                 : 테이블별 행 수 = 엑셀 행 수

사용법:
    python scripts/excel_to_sql.py                         # data/ 폴더의 기본 엑셀
    python scripts/excel_to_sql.py "경로/새엑셀.xlsx"
    python scripts/excel_to_sql.py "경로/새엑셀.xlsx" --out 다른경로.sql
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from excel_to_json import DEFAULT_XLSX, EXPECTED, ROOT, load  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")

OUT = ROOT / "sql" / "restroom_bus_db_full.sql"
BATCH = 1000
# 입력 순서 = 부모 테이블 먼저 (FK)
TABLE_ORDER = ["bus_route", "bus_stop", "route_stop", "restroom",
               "restroom_hours", "restroom_facility", "restroom_fixture"]
TIME_COLUMNS = {"open_time", "close_time"}
BOOL_COLUMNS = set(EXPECTED["restroom_facility"]) - {"source_record_id"}

DDL = """
-- =========================================================
-- 1) 데이터베이스 · 테이블 생성 (MySQL 8.0.16 이상: CHECK 제약조건 적용)
-- =========================================================
CREATE DATABASE IF NOT EXISTS restroom_bus_db
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;
USE restroom_bus_db;

-- 다시 실행할 때를 위해 뷰와 자식 테이블부터 삭제
DROP VIEW IF EXISTS v_restroom_open_status;
DROP VIEW IF EXISTS v_restroom_detail;
DROP VIEW IF EXISTS v_route_stop_detail;
DROP TABLE IF EXISTS restroom_fixture;
DROP TABLE IF EXISTS restroom_facility;
DROP TABLE IF EXISTS restroom_hours;
DROP TABLE IF EXISTS restroom;
DROP TABLE IF EXISTS route_stop;
DROP TABLE IF EXISTS bus_stop;
DROP TABLE IF EXISTS bus_route;

-- ---------------------------------------------------------
-- 버스 노선
-- ---------------------------------------------------------
CREATE TABLE bus_route (
  route_id    VARCHAR(10) NOT NULL COMMENT '노선 ID',
  route_name  VARCHAR(20) NOT NULL COMMENT '노선명 (예: 147, N61)',
  PRIMARY KEY (route_id),
  CONSTRAINT chk_bus_route_name CHECK (route_name <> ''),
  CONSTRAINT uq_bus_route_name UNIQUE (route_name)   -- 대체키 (노선명)
) ENGINE=InnoDB COMMENT='버스 노선';

-- ---------------------------------------------------------
-- 버스 정류장
-- ---------------------------------------------------------
CREATE TABLE bus_stop (
  stop_id    VARCHAR(10)   NOT NULL COMMENT '정류장 ID (NODE_ID)',
  ars_id     VARCHAR(10)   NULL     COMMENT '정류장 번호 (ARS_ID, 앞자리 0 보존을 위해 문자열)',
  stop_name  VARCHAR(50)   NOT NULL COMMENT '정류장명',
  latitude   DECIMAL(11,8) NOT NULL COMMENT '위도',
  longitude  DECIMAL(11,8) NOT NULL COMMENT '경도',
  PRIMARY KEY (stop_id),
  INDEX idx_bus_stop_ars (ars_id),
  INDEX idx_bus_stop_location (latitude, longitude),
  -- 대한민국 영역 밖 좌표(0, 위경도 뒤바뀜 등) 입력 방지
  CONSTRAINT chk_bus_stop_lat CHECK (latitude  BETWEEN 33 AND 39),
  CONSTRAINT chk_bus_stop_lng CHECK (longitude BETWEEN 124 AND 132)
) ENGINE=InnoDB COMMENT='버스 정류장';

-- ---------------------------------------------------------
-- 노선-정류장 연결 (다대다 해소, 경유 순서)
-- ---------------------------------------------------------
CREATE TABLE route_stop (
  route_id       VARCHAR(10)       NOT NULL COMMENT '노선 ID',
  stop_sequence  SMALLINT UNSIGNED NOT NULL COMMENT '경유 순번',
  stop_id        VARCHAR(10)       NOT NULL COMMENT '정류장 ID',
  road_dist_m    SMALLINT UNSIGNED NULL     COMMENT '직전 순번 정류장부터 실제 도로 거리(m), 서울시 노선정보조회 API. 첫 정류장·확인 안 된 구간은 NULL',
  PRIMARY KEY (route_id, stop_sequence),
  INDEX idx_route_stop_stop (stop_id),
  CONSTRAINT fk_route_stop_route FOREIGN KEY (route_id) REFERENCES bus_route (route_id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT fk_route_stop_stop  FOREIGN KEY (stop_id)  REFERENCES bus_stop (stop_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_route_stop_seq CHECK (stop_sequence >= 1),
  CONSTRAINT chk_route_stop_road CHECK (road_dist_m > 0)
) ENGINE=InnoDB COMMENT='노선별 경유 정류장';

-- ---------------------------------------------------------
-- 화장실 기본정보
-- ---------------------------------------------------------
CREATE TABLE restroom (
  source_record_id  BIGINT        NOT NULL COMMENT '원본 연번 (PK)',
  restroom_name     VARCHAR(150)  NOT NULL COMMENT '화장실명',
  road_address      VARCHAR(300)  NULL     COMMENT '도로명주소',
  lot_address       VARCHAR(300)  NOT NULL COMMENT '지번주소',
  district_name     VARCHAR(30)   NULL     COMMENT '자치구',
  latitude          DECIMAL(11,8) NOT NULL COMMENT '위도',
  longitude         DECIMAL(11,8) NOT NULL COMMENT '경도',
  phone_number      VARCHAR(100)  NULL     COMMENT '전화번호 (문자열 보관)',
  access_type       VARCHAR(30)   NULL     COMMENT '개방 유형 (공공개방/민간개방)',
  location_type     VARCHAR(150)  NULL     COMMENT '소재지 유형',
  remarks           TEXT          NULL     COMMENT '비고',
  PRIMARY KEY (source_record_id),
  INDEX idx_restroom_district (district_name),
  INDEX idx_restroom_location (latitude, longitude),
  CONSTRAINT chk_restroom_name   CHECK (restroom_name <> ''),
  CONSTRAINT chk_restroom_lat    CHECK (latitude  BETWEEN 33 AND 39),
  CONSTRAINT chk_restroom_lng    CHECK (longitude BETWEEN 124 AND 132),
  CONSTRAINT chk_restroom_access CHECK (access_type IN ('공공개방', '민간개방'))
) ENGINE=InnoDB COMMENT='화장실 기본정보';

-- ---------------------------------------------------------
-- 화장실 운영시간 (restroom 1 : 1)
--   자정을 넘기면 종료시간에 24시간을 더해 저장 (새벽 1시 -> 25:00) -> 항상 open_time < close_time
--   '미기재' = 원본에 운영시간이 없어 09:00~18:00 으로 채운 값 (확인된 시간 아님)
-- ---------------------------------------------------------
CREATE TABLE restroom_hours (
  source_record_id  BIGINT      NOT NULL COMMENT '화장실 연번',
  schedule_type     VARCHAR(30) NULL     COMMENT '상시/정시/정시_평일/기타/미기재',
  open_time         TIME        NULL     COMMENT '개방 시작',
  close_time        TIME        NULL     COMMENT '개방 종료 (자정을 넘기면 24시간을 더해 저장: 새벽 1시 → 25:00)',
  PRIMARY KEY (source_record_id),
  CONSTRAINT fk_hours_restroom FOREIGN KEY (source_record_id) REFERENCES restroom (source_record_id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT chk_hours_type  CHECK (schedule_type IN ('상시', '정시', '정시_평일', '기타', '미기재')),
  CONSTRAINT chk_hours_open  CHECK (open_time  BETWEEN '00:00:00' AND '24:00:00'),
  CONSTRAINT chk_hours_close CHECK (close_time BETWEEN '00:00:00' AND '48:00:00'),
  CONSTRAINT chk_hours_order CHECK (open_time < close_time)
) ENGINE=InnoDB COMMENT='화장실 운영시간';

-- ---------------------------------------------------------
-- 화장실 편의·안전시설 (restroom 1 : 0..1)
--   TRUE(1) = 있음, FALSE(0) = 없음, NULL = 정보 없음
-- ---------------------------------------------------------
CREATE TABLE restroom_facility (
  source_record_id                 BIGINT     NOT NULL COMMENT '화장실 연번',
  male_restroom_present            TINYINT(1) NULL COMMENT '남자화장실',
  female_restroom_present          TINYINT(1) NULL COMMENT '여자화장실',
  shared_restroom_present          TINYINT(1) NULL COMMENT '남녀공용화장실',
  accessible_restroom_present      TINYINT(1) NULL COMMENT '장애인화장실',
  diaper_changing_station_present  TINYINT(1) NULL COMMENT '기저귀교환대',
  emergency_bell_present           TINYINT(1) NULL COMMENT '비상벨',
  entrance_cctv_present            TINYINT(1) NULL COMMENT '입구 CCTV',
  PRIMARY KEY (source_record_id),
  CONSTRAINT fk_facility_restroom FOREIGN KEY (source_record_id) REFERENCES restroom (source_record_id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  -- TINYINT 는 2, -1 같은 값도 들어가므로 0/1(또는 NULL)만 허용
  CONSTRAINT chk_fac_male       CHECK (male_restroom_present           IN (0, 1)),
  CONSTRAINT chk_fac_female     CHECK (female_restroom_present         IN (0, 1)),
  CONSTRAINT chk_fac_shared     CHECK (shared_restroom_present         IN (0, 1)),
  CONSTRAINT chk_fac_accessible CHECK (accessible_restroom_present     IN (0, 1)),
  CONSTRAINT chk_fac_diaper     CHECK (diaper_changing_station_present IN (0, 1)),
  CONSTRAINT chk_fac_bell       CHECK (emergency_bell_present          IN (0, 1)),
  CONSTRAINT chk_fac_cctv       CHECK (entrance_cctv_present           IN (0, 1))
) ENGINE=InnoDB COMMENT='화장실 편의·안전시설';

-- ---------------------------------------------------------
-- 화장실 변기 현황 (restroom 1 : 0..1)
--   개수는 SMALLINT UNSIGNED 라서 음수가 들어갈 수 없음
-- ---------------------------------------------------------
CREATE TABLE restroom_fixture (
  source_record_id                BIGINT            NOT NULL COMMENT '화장실 연번',
  male_toilet_count               SMALLINT UNSIGNED NULL COMMENT '남성 대변기',
  male_urinal_count               SMALLINT UNSIGNED NULL COMMENT '남성 소변기',
  male_accessible_toilet_count    SMALLINT UNSIGNED NULL COMMENT '남성 장애인 대변기',
  male_accessible_urinal_count    SMALLINT UNSIGNED NULL COMMENT '남성 장애인 소변기',
  male_child_toilet_count         SMALLINT UNSIGNED NULL COMMENT '남성 어린이 대변기',
  male_child_urinal_count         SMALLINT UNSIGNED NULL COMMENT '남성 어린이 소변기',
  female_toilet_count             SMALLINT UNSIGNED NULL COMMENT '여성 대변기',
  female_accessible_toilet_count  SMALLINT UNSIGNED NULL COMMENT '여성 장애인 대변기',
  female_child_toilet_count       SMALLINT UNSIGNED NULL COMMENT '여성 어린이 대변기',
  PRIMARY KEY (source_record_id),
  CONSTRAINT fk_fixture_restroom FOREIGN KEY (source_record_id) REFERENCES restroom (source_record_id)
    ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='화장실 변기 현황';
"""

VIEWS = """
-- =========================================================
-- 3) 뷰 (자주 쓰는 조인을 미리 묶어 둔 가상 테이블)
-- =========================================================

-- 화장실 상세: 기본정보 + 운영시간 + 편의시설 + 변기 수 (상세 화면 1건 조회용)
--   운영시간/시설/변기 정보가 없는 화장실도 빠지지 않도록 LEFT JOIN
CREATE VIEW v_restroom_detail AS
SELECT r.source_record_id, r.restroom_name, r.road_address, r.lot_address, r.district_name,
       r.latitude, r.longitude, r.phone_number, r.access_type, r.location_type, r.remarks,
       h.schedule_type, h.open_time, h.close_time,
       (h.close_time > '24:00:00')       AS is_overnight,   -- 자정 넘겨 운영
       (h.schedule_type = '미기재')       AS is_hours_imputed, -- 09:00~18:00 보완값 (확인 안 됨)
       f.male_restroom_present, f.female_restroom_present, f.shared_restroom_present,
       f.accessible_restroom_present, f.diaper_changing_station_present,
       f.emergency_bell_present, f.entrance_cctv_present,
       x.male_toilet_count, x.male_urinal_count, x.male_accessible_toilet_count,
       x.male_accessible_urinal_count, x.male_child_toilet_count, x.male_child_urinal_count,
       x.female_toilet_count, x.female_accessible_toilet_count, x.female_child_toilet_count
FROM restroom r
LEFT JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
LEFT JOIN restroom_facility f ON f.source_record_id = r.source_record_id
LEFT JOIN restroom_fixture  x ON x.source_record_id = r.source_record_id;

-- 노선별 경유 정류장 (노선명·정류장명·좌표를 한 번에) - 노선 선택 화면용
--   사용 예: SELECT * FROM v_route_stop_detail WHERE route_id = '100100118' ORDER BY stop_sequence;
CREATE VIEW v_route_stop_detail AS
SELECT rs.route_id, br.route_name, rs.stop_sequence,
       s.stop_id, s.ars_id, s.stop_name, s.latitude, s.longitude, rs.road_dist_m
FROM route_stop rs
JOIN bus_route br ON br.route_id = rs.route_id
JOIN bus_stop  s  ON s.stop_id   = rs.stop_id;

-- 지금(조회 시각) 운영 여부 - 추천에서 '운영 종료'인 곳을 거르는 기준과 같음
--   운영 중   : 상시(24시간) 또는 지금 시각이 운영시간 안
--   운영 종료 : 확인된 운영시간 밖, 또는 평일만 여는 곳의 주말
--   미확인    : 운영시간 정보가 없거나 '미기재'(보완값)
--   ※ 자정을 넘긴 곳(예: 10:00~26:00)은 '지금+24시간'도 함께 비교한다.
--   ※ 시각 기준은 MySQL 서버 시간대 (한국 시간이 아니면 SET time_zone = '+09:00'; 후 조회)
CREATE VIEW v_restroom_open_status AS
SELECT r.source_record_id, r.restroom_name, r.latitude, r.longitude,
       h.schedule_type, h.open_time, h.close_time,
       CASE
         WHEN h.source_record_id IS NULL OR h.schedule_type = '미기재' THEN '미확인'
         WHEN h.schedule_type = '상시'
              OR (h.open_time = '00:00:00' AND h.close_time >= '24:00:00') THEN '운영 중'
         WHEN h.open_time IS NULL OR h.close_time IS NULL THEN '미확인'
         WHEN h.schedule_type = '정시_평일' AND WEEKDAY(NOW()) >= 5 THEN '운영 종료'
         WHEN (CURTIME() >= h.open_time AND CURTIME() < h.close_time)
              OR ADDTIME(CURTIME(), '24:00:00') < h.close_time THEN '운영 중'
         ELSE '운영 종료'
       END AS open_status
FROM restroom r
LEFT JOIN restroom_hours h ON h.source_record_id = r.source_record_id;
"""


def sql_value(col, v):
    if v is None:
        return "NULL"
    if col in BOOL_COLUMNS:
        return "1" if v else "0"
    if isinstance(v, bool):
        return "1" if v else "0"
    if col in ("latitude", "longitude"):          # DECIMAL(11,8) 에 맞춰 소수 8자리
        return repr(round(float(v), 8))
    if isinstance(v, (int, float)):
        return repr(v)
    s = str(v)
    if col in TIME_COLUMNS and len(s) == 5:      # 'HH:MM' -> 'HH:MM:00' (25:00 같은 자정 넘김 값 그대로)
        s += ":00"
    return "'" + s.replace("\\", "\\\\").replace("'", "''") + "'"


def main():
    args = sys.argv[1:]
    out = OUT
    if "--out" in args:
        i = args.index("--out")
        out = Path(args[i + 1])
        del args[i: i + 2]
    pos = [a for a in args if not a.startswith("--")]
    xlsx = Path(pos[0]) if pos else DEFAULT_XLSX
    data = load(xlsx, "--force" in args)

    lines = [
        "-- =========================================================",
        "-- 화장실 통합정보 DB 및 버스 하차 정류장 추천 시스템 (전체 설치 파일)",
        f"-- 원본 엑셀: {xlsx.name}  /  생성: {datetime.now():%Y-%m-%d %H:%M}  (scripts/excel_to_sql.py 로 자동 생성)",
        "-- 실행 방법: MySQL Workbench > File > Run SQL Script... 에서 이 파일 선택 > Run",
        "-- 실행하면 restroom_bus_db 를 만들고 테이블 7개(+CHECK 제약조건) 생성, 데이터 입력, 뷰 3개 생성까지 한 번에 진행",
        "-- ※ 이미 restroom_bus_db 가 있으면 뷰·테이블을 지우고 새로 만듦",
        "-- =========================================================",
        DDL,
        "-- =========================================================",
        "-- 2) 데이터 입력 (엑셀 값 그대로)",
        "-- =========================================================",
        "SET NAMES utf8mb4;",
        "START TRANSACTION;",
        "",
    ]
    for table in TABLE_ORDER:
        rows = data[table]
        cols = list(EXPECTED[table]) + [c for c in (rows[0].keys() if rows else []) if c not in EXPECTED[table]]
        lines.append(f"\n-- {table}: {len(rows)}행")
        for i in range(0, len(rows), BATCH):
            chunk = rows[i: i + BATCH]
            lines.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES")
            lines.append(",\n".join("(" + ", ".join(sql_value(c, r.get(c)) for c in cols) + ")" for r in chunk) + ";")
    lines += ["", "COMMIT;", VIEWS,
              "-- =========================================================",
              "-- 4) 입력 확인: row_count 가 expected(엑셀 행 수)와 같아야 함",
              "-- ========================================================="]
    lines.append(" UNION ALL\n".join(
        f"SELECT '{t}' AS table_name, COUNT(*) AS row_count, {len(data[t])} AS expected FROM {t}"
        for t in TABLE_ORDER) + ";")
    lines.append("")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(f"  {t:20s} {len(data[t]):>7,d}행" for t in TABLE_ORDER))
    print(f"\n완료 -> {out}")


if __name__ == "__main__":
    main()
