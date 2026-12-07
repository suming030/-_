-- =========================================================
-- 화장실 통합정보 DB 및 버스 하차 정류장 추천 시스템
-- 3) 조회 쿼리 모음 (MySQL 8.0.16 이상)
--    restroom_bus_db_full.sql (팀 최종본: 테이블·CHECK 제약조건·데이터·뷰 3개 포함) 실행 후 사용
--    [ ] 안은 관련 강의 장 · 필요한 쿼리만 드래그해서 실행
--    (대체키 uq_bus_route_name 은 restroom_bus_db_full.sql 에 포함됨)
-- =========================================================
USE restroom_bus_db;

-- ---------------------------------------------------------
-- 조회 쿼리 [6장 관계 대수 · 7장 SQL]
-- ---------------------------------------------------------

-- Q1. 선택(σ) + 추출(π): 강남구의 24시간 화장실 이름·주소
--     π 화장실명,도로명주소 ( σ 자치구='강남구' ∧ 운영유형='상시' (restroom ⋈ restroom_hours) )
SELECT r.restroom_name, r.road_address
FROM restroom r
JOIN restroom_hours h ON h.source_record_id = r.source_record_id
WHERE r.district_name = '강남구' AND h.schedule_type = '상시'
ORDER BY r.restroom_name;

-- Q2. 뷰 활용 [7장 뷰]: 비상벨과 입구 CCTV가 모두 있는 안심 화장실
SELECT restroom_name, COALESCE(road_address, lot_address) AS address, district_name
FROM v_restroom_detail
WHERE emergency_bell_present = 1 AND entrance_cctv_present = 1
ORDER BY district_name, restroom_name;

-- Q3. 세미 조인(⋉) = EXISTS 서브쿼리: 장애인 대변기가 1개 이상 있는 화장실
SELECT r.restroom_name, r.district_name
FROM restroom r
WHERE EXISTS (SELECT 1
              FROM restroom_fixture x
              WHERE x.source_record_id = r.source_record_id
                AND COALESCE(x.male_accessible_toilet_count, 0) + COALESCE(x.female_accessible_toilet_count, 0) >= 1);   -- NULL 이 있어도 누락되지 않게

-- Q4. 외부 조인: 변기현황 정보가 없는 화장실 수 (선택 참여 0..1 확인)
SELECT COUNT(*) AS no_fixture_info
FROM restroom r
LEFT JOIN restroom_fixture x ON x.source_record_id = r.source_record_id
WHERE x.source_record_id IS NULL;

-- Q5. 그룹 함수 + GROUP BY + HAVING: 자치구별 화장실 수와 24시간·기저귀교환대 비율 (150곳 이상인 구만)
SELECT r.district_name,
       COUNT(*)                                                   AS restroom_count,
       ROUND(100 * AVG(h.schedule_type = '상시'), 1)              AS pct_24_hours,
       ROUND(100 * AVG(COALESCE(f.diaper_changing_station_present, 0)), 1) AS pct_diaper
FROM restroom r
JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
JOIN restroom_facility f ON f.source_record_id = r.source_record_id
GROUP BY r.district_name
HAVING COUNT(*) >= 150
ORDER BY restroom_count DESC;

-- Q6. 중첩 서브쿼리 + 집계: 경유 정류장 수가 가장 많은 노선
SELECT br.route_name, COUNT(*) AS stop_count
FROM route_stop rs
JOIN bus_route br ON br.route_id = rs.route_id
GROUP BY br.route_name
HAVING COUNT(*) = (SELECT MAX(cnt)
                   FROM (SELECT COUNT(*) AS cnt FROM route_stop GROUP BY route_id) t);

-- Q7. [기능 ①] 현재 위치 주변 화장실: 반경 500m 안, 지금 운영 중(또는 미확인), 가까운 순
--     ST_Distance_Sphere = 두 좌표 사이 직선거리(m)
--     위도·경도 범위로 먼저 거른 뒤 거리 계산 → idx_restroom_location 인덱스 활용 [8장 물리적 설계]
--     운영 여부는 뷰 v_restroom_open_status 사용 (25:00 방식 자정 넘김 처리 포함)
SET @my_lat = 37.5665, @my_lng = 126.9780;   -- 예: 서울시청
SET @radius_m = 500;

SELECT d.restroom_name, COALESCE(d.road_address, d.lot_address) AS address,
       o.open_status, d.open_time, d.close_time,
       ROUND(ST_Distance_Sphere(POINT(d.longitude, d.latitude), POINT(@my_lng, @my_lat))) AS dist_m,
       d.diaper_changing_station_present, d.emergency_bell_present
FROM v_restroom_detail d
JOIN v_restroom_open_status o ON o.source_record_id = d.source_record_id
WHERE d.latitude  BETWEEN @my_lat - 0.0050 AND @my_lat + 0.0050
  AND d.longitude BETWEEN @my_lng - 0.0063 AND @my_lng + 0.0063
  AND ST_Distance_Sphere(POINT(d.longitude, d.latitude), POINT(@my_lng, @my_lat)) <= @radius_m
  AND o.open_status <> '운영 종료'
ORDER BY dist_m
LIMIT 10;

-- Q8. [기능 ②] 버스 하차 정류장 추천 (웹 서비스 backend/recommend.py 와 같은 계산식)
--     입력: 노선번호, 현재 정류장 순번
--     총 예상시간 = 버스 이동시간 + 도보시간 이 가장 짧은 (하차 정류장, 화장실) 조합
--       버스 = 현재~하차 정류장 누적 실제 도로 거리(route_stop.road_dist_m, 서울시 노선정보조회 API)
--              ÷ 실측 운행 속도(서울시 실시간 버스 위치로 잰 정차·신호 포함 속도)
--              (도로 거리가 NULL 인 구간만 직선거리 × 1.25)
--       도보 = 정류장~화장실 직선거리 × 실측 우회 계수(T map 보행 경로 표본) ÷ 4km/h
--     윈도 함수: LAG(직전 정류장 좌표)로 대체용 직선 구간거리, SUM() OVER 로 누적거리 계산
--     운영시간: 운영 종료 화장실 제외, '미기재'는 미확인으로 포함, '정시_평일'은 주말 제외 (25:00 방식 자정 넘김 처리)
SET @route_name = '147';
SET @cur_seq    = 10;      -- 현재 정류장 순번 (147번 10번 = 장위동원천주유소)
SET @max_ahead  = 10;      -- 앞으로 몇 정류장까지 볼지
SET @radius_m   = 500;     -- 정류장에서 화장실까지 최대 거리
SET @bus_kmh     = 13.5;  -- 실측 버스 운행 속도 (data/bus_speed/summary.json, 정차·신호 대기 포함)
SET @road_factor = 1.25;   -- 도로 거리가 없는 구간(NULL)만: 직선거리 -> 도로거리 보정
SET @walk_factor = 1.44;   -- 실측 도보 우회 계수 (data/walk_detour/summary.json, T map 보행 경로 ÷ 직선거리)
SET @walk_kmh    = 4;      -- 보행 속도
-- 기준 시각: 보고서 결과를 그대로 재현하려면 고정 시각(2026-12-07 월 17:10)을 사용
SET @now_min    = 17 * 60 + 10;   -- 재현용 고정 시각 17:10
SET @is_weekend = 0;              -- 월요일 (평일)
-- 지금 시각 기준으로 보려면 위 두 줄 대신 아래 두 줄을 사용
-- SET @now_min    = HOUR(NOW()) * 60 + MINUTE(NOW());
-- SET @is_weekend = WEEKDAY(NOW()) >= 5;

WITH path AS (               -- 현재 정류장 + 앞으로 지나갈 정류장, 직전 정류장과의 구간 도로 거리
  SELECT v.stop_sequence, v.stop_name, v.latitude, v.longitude,
         v.stop_sequence - @cur_seq AS stops_ahead,
         CASE WHEN v.stop_sequence = @cur_seq THEN 0          -- 현재 정류장은 이동거리 0
              ELSE COALESCE(v.road_dist_m,                     -- 실제 도로 거리 (API)
                            ST_Distance_Sphere(POINT(v.longitude, v.latitude),
                                               POINT(LAG(v.longitude) OVER (ORDER BY v.stop_sequence),
                                                     LAG(v.latitude)  OVER (ORDER BY v.stop_sequence))) * @road_factor)
         END AS seg_m
  FROM v_route_stop_detail v
  WHERE v.route_name = @route_name
    AND v.stop_sequence BETWEEN @cur_seq AND @cur_seq + @max_ahead
),
ahead AS (                   -- 정류장별 버스 이동시간 (누적 도로 거리 ÷ 실측 속도, 정차 시간은 실측 속도에 포함)
  SELECT stop_sequence, stop_name, latitude, longitude, stops_ahead,
         SUM(seg_m) OVER (ORDER BY stop_sequence) / (@bus_kmh * 1000 / 60) AS bus_min
  FROM path
  WHERE stops_ahead >= 1
),
candidate AS (               -- 정류장 반경 안 화장실 + 도보시간
  SELECT a.stop_sequence, a.stop_name, a.stops_ahead, a.bus_min,
         d.restroom_name, COALESCE(d.road_address, d.lot_address) AS address, d.schedule_type, d.open_time, d.close_time,
         ST_Distance_Sphere(POINT(a.longitude, a.latitude), POINT(d.longitude, d.latitude)) AS dist_m
  FROM ahead a
  JOIN v_restroom_detail d
    ON d.latitude  BETWEEN a.latitude  - 0.0045 AND a.latitude  + 0.0045
   AND d.longitude BETWEEN a.longitude - 0.0057 AND a.longitude + 0.0057
)
SELECT stop_sequence, stop_name AS get_off_stop, stops_ahead, restroom_name, address,
       ROUND(dist_m)                                  AS dist_m,
       ROUND(bus_min, 1)                              AS bus_min,
       ROUND(dist_m * @walk_factor / (@walk_kmh * 1000 / 60), 1)           AS walk_min,
       ROUND(bus_min + dist_m * @walk_factor / (@walk_kmh * 1000 / 60), 1) AS total_min,
       CASE WHEN schedule_type = '미기재' THEN '운영시간 미확인' ELSE '운영 중' END AS open_status
FROM candidate
WHERE dist_m <= @radius_m
  AND (   schedule_type IN ('상시', '미기재')
       OR (    NOT (schedule_type = '정시_평일' AND @is_weekend)
           AND (   @now_min        >= TIME_TO_SEC(open_time) / 60 AND @now_min        < TIME_TO_SEC(close_time) / 60
                OR @now_min + 1440 >= TIME_TO_SEC(open_time) / 60 AND @now_min + 1440 < TIME_TO_SEC(close_time) / 60)))
ORDER BY total_min, stops_ahead
LIMIT 5;

-- Q9. 트랜잭션 [8장 별첨: 트랜잭션 · 원자성]
--     두 UPDATE를 하나의 작업 단위로 묶고, 확인 후 ROLLBACK 하면 둘 다 취소됨
START TRANSACTION;
UPDATE restroom       SET phone_number = '02-000-0000'  WHERE source_record_id = 289570;
UPDATE restroom_hours SET close_time   = '20:00:00'     WHERE source_record_id = 289570;
SELECT restroom_name, phone_number, close_time FROM v_restroom_detail WHERE source_record_id = 289570;
ROLLBACK;   -- 실제로 바꾸려면 COMMIT
SELECT restroom_name, phone_number, close_time FROM v_restroom_detail WHERE source_record_id = 289570;
