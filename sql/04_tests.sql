-- =========================================================
-- 화장실 통합정보 DB 및 버스 하차 정류장 추천 시스템
-- 4) 테스트 · 저장 프로시저 · 권한 (MySQL 8.0.16 이상)
--    restroom_bus_db_full.sql 실행 후 사용
--
--    [실행 방법]
--    1. Workbench 쿼리 탭 툴바에서 "실패해도 계속 실행" 버튼
--       (빨간 원 + 화살표 모양, Toggle whether execution of SQL script should continue after failed statements)을 켠다.
--    2. 번개 아이콘(⚡)으로 전체 실행 → 아래 Output 창에 테스트마다 성공(초록)/오류(빨강)와 메시지가 한 줄씩 나온다.
--    3. Output 창을 캡처한다. (빨간 오류가 "기대 결과"와 같으면 제약조건이 제대로 동작한 것)
--
--    ※ 데이터를 실제로 바꾸는 테스트(T11)는 트랜잭션 안에서 하고 ROLLBACK 하므로 데이터는 그대로 남는다.
-- =========================================================
USE restroom_bus_db;

-- ---------------------------------------------------------
-- A. 무결성 제약조건 테스트 [5장 무결성 제약조건 · 7장 CREATE TABLE 제약조건]
--    모두 "오류가 나야 정상"인 테스트
-- ---------------------------------------------------------

-- T1. 개체 무결성: 기본키 중복  → 기대: Error 1062 Duplicate entry '100100124' for key 'bus_route.PRIMARY'
INSERT INTO bus_route (route_id, route_name) VALUES ('100100124', '테스트노선');

-- T2. 대체키(UNIQUE) 중복: 이미 있는 노선명 147  → 기대: Error 1062 Duplicate entry '147' for key 'bus_route.uq_bus_route_name'
INSERT INTO bus_route (route_id, route_name) VALUES ('999999999', '147');

-- T3. 참조 무결성: 없는 노선을 참조  → 기대: Error 1452 Cannot add or update a child row: a foreign key constraint fails
INSERT INTO route_stop (route_id, stop_sequence, stop_id) VALUES ('999999999', 1, '100000001');

-- T4. 참조 무결성(ON DELETE RESTRICT): 노선이 경유 중인 정류장 삭제  → 기대: Error 1451 Cannot delete or update a parent row
DELETE FROM bus_stop
WHERE stop_id IN (SELECT stop_id FROM route_stop WHERE route_id = '100100124' AND stop_sequence = 2);

-- T5. 도메인(CHECK): 한국 범위를 벗어난 위도  → 기대: Error 3819 Check constraint 'chk_restroom_lat' is violated.
UPDATE restroom SET latitude = 50 WHERE source_record_id = 289570;

-- T6. CHECK: 개방 시각이 종료 시각보다 늦음  → 기대: Error 3819 Check constraint 'chk_hours_order' is violated.
UPDATE restroom_hours SET open_time = '20:00:00', close_time = '09:00:00' WHERE source_record_id = 289570;

-- T7. CHECK: 정해진 값 외의 운영유형  → 기대: Error 3819 Check constraint 'chk_hours_type' is violated.
UPDATE restroom_hours SET schedule_type = '야간' WHERE source_record_id = 289570;

-- T8. CHECK: 시설 여부에 0, 1 이외의 값  → 기대: Error 3819 Check constraint 'chk_fac_bell' is violated.
UPDATE restroom_facility SET emergency_bell_present = 2 WHERE source_record_id = 289570;

-- T9. 데이터 타입(UNSIGNED): 음수 변기 수  → 기대: Error 1264 Out of range value for column 'male_toilet_count'
UPDATE restroom_fixture SET male_toilet_count = -1 ORDER BY source_record_id LIMIT 1;

-- T10. NOT NULL: 화장실명 없이 입력  → 기대: Error 1048 Column 'restroom_name' cannot be null
INSERT INTO restroom (source_record_id, restroom_name, lot_address, latitude, longitude)
VALUES (1, NULL, '서울특별시 테스트구', 37.5, 127.0);

-- ---------------------------------------------------------
-- B. 참조 무결성(ON DELETE CASCADE) + 트랜잭션 [5장 · 8장 별첨 트랜잭션]
--    화장실을 지우면 약한 개체(운영시간·시설·변기)도 함께 지워지는지 확인 후 ROLLBACK
-- ---------------------------------------------------------
-- T11. 기대: 삭제 전 restroom·hours·facility·fixture 모두 1 → 삭제 후 모두 0 → ROLLBACK 후 다시 모두 1
START TRANSACTION;
SELECT 'before' AS step,
       (SELECT COUNT(*) FROM restroom          WHERE source_record_id = 289570) AS restroom_cnt,
       (SELECT COUNT(*) FROM restroom_hours    WHERE source_record_id = 289570) AS hours_cnt,
       (SELECT COUNT(*) FROM restroom_facility WHERE source_record_id = 289570) AS facility_cnt,
       (SELECT COUNT(*) FROM restroom_fixture  WHERE source_record_id = 289570) AS fixture_cnt;
DELETE FROM restroom WHERE source_record_id = 289570;
SELECT 'after delete' AS step,
       (SELECT COUNT(*) FROM restroom          WHERE source_record_id = 289570) AS restroom_cnt,
       (SELECT COUNT(*) FROM restroom_hours    WHERE source_record_id = 289570) AS hours_cnt,
       (SELECT COUNT(*) FROM restroom_facility WHERE source_record_id = 289570) AS facility_cnt,
       (SELECT COUNT(*) FROM restroom_fixture  WHERE source_record_id = 289570) AS fixture_cnt;
ROLLBACK;
SELECT 'after rollback' AS step,
       (SELECT COUNT(*) FROM restroom          WHERE source_record_id = 289570) AS restroom_cnt,
       (SELECT COUNT(*) FROM restroom_hours    WHERE source_record_id = 289570) AS hours_cnt,
       (SELECT COUNT(*) FROM restroom_facility WHERE source_record_id = 289570) AS facility_cnt,
       (SELECT COUNT(*) FROM restroom_fixture  WHERE source_record_id = 289570) AS fixture_cnt;

-- ---------------------------------------------------------
-- C. 뷰 변경 [7장 뷰: 변경 가능/불가능한 뷰, WITH CHECK OPTION, DROP VIEW]
-- ---------------------------------------------------------
-- T12. 계산(CASE)으로 만든 열은 뷰로 수정 불가  → 기대: Error 1348 Column 'open_status' is not updatable
UPDATE v_restroom_open_status SET open_status = '운영 중' WHERE source_record_id = 289570;

-- T13. WITH CHECK OPTION: 24시간 화장실 뷰에서 조건을 벗어나게 수정  → 기대: Error 1369 CHECK OPTION failed
CREATE OR REPLACE VIEW v_hours_24h AS
SELECT source_record_id, schedule_type, open_time, close_time
FROM restroom_hours
WHERE schedule_type = '상시'
WITH CHECK OPTION;
UPDATE v_hours_24h SET schedule_type = '정시' WHERE source_record_id = 289573;   -- 신당역공영주차장 화장실 (상시)
DROP VIEW v_hours_24h;

-- ---------------------------------------------------------
-- D. 물리적 설계 확인: 인덱스 사용 여부 [8장 물리적 설계]
--    T14. 결과의 key 열에 idx_restroom_location 이 나오면 반경 검색이 좌표 인덱스를 사용한 것
-- ---------------------------------------------------------
EXPLAIN
SELECT restroom_name
FROM restroom
WHERE latitude  BETWEEN 37.5665 - 0.0050 AND 37.5665 + 0.0050
  AND longitude BETWEEN 126.9780 - 0.0063 AND 126.9780 + 0.0063;

-- ---------------------------------------------------------
-- E. 저장 프로시저 [7장 Recent Update: Embedded SQL vs Stored Procedure]
--    Q8(하차 정류장 추천)을 DB 안에 저장해 두고 CALL 로 호출
-- ---------------------------------------------------------
DROP PROCEDURE IF EXISTS sp_recommend_stop;
DELIMITER //
CREATE PROCEDURE sp_recommend_stop(IN p_route VARCHAR(20), IN p_seq INT, IN p_ahead INT, IN p_radius INT, IN p_at TIME)
BEGIN
  -- p_at: 기준 시각 (NULL 이면 지금 시각)
  DECLARE v_now     INT     DEFAULT TIME_TO_SEC(COALESCE(p_at, CURTIME())) DIV 60;
  DECLARE v_weekend BOOLEAN DEFAULT WEEKDAY(NOW()) >= 5;
  DECLARE v_dlat    DOUBLE  DEFAULT p_radius / 111000;
  DECLARE v_dlng    DOUBLE  DEFAULT p_radius / 88000;
  DECLARE v_bus_mpm DOUBLE  DEFAULT 13.5 * 1000 / 60;   -- 실측 버스 운행 속도(정차 포함, m/분)
  DECLARE v_walk_f  DOUBLE  DEFAULT 1.44;                -- 실측 도보 우회 계수 (T map)

  WITH path AS (
    SELECT v.stop_sequence, v.stop_name, v.latitude, v.longitude,
           v.stop_sequence - p_seq AS stops_ahead,
           CASE WHEN v.stop_sequence = p_seq THEN 0
                ELSE COALESCE(v.road_dist_m,          -- 실제 도로 거리, 없으면 직선 × 1.25
                              ST_Distance_Sphere(POINT(v.longitude, v.latitude),
                                                 POINT(LAG(v.longitude) OVER (ORDER BY v.stop_sequence),
                                                       LAG(v.latitude)  OVER (ORDER BY v.stop_sequence))) * 1.25)
           END AS seg_m
    FROM v_route_stop_detail v
    WHERE v.route_name = p_route
      AND v.stop_sequence BETWEEN p_seq AND p_seq + p_ahead
  ),
  ahead AS (
    SELECT stop_sequence, stop_name, latitude, longitude, stops_ahead,
           SUM(seg_m) OVER (ORDER BY stop_sequence) / v_bus_mpm AS bus_min
    FROM path
    WHERE stops_ahead >= 1
  ),
  candidate AS (
    SELECT a.stop_sequence, a.stop_name, a.stops_ahead, a.bus_min,
           d.restroom_name, d.schedule_type, d.open_time, d.close_time,
           ST_Distance_Sphere(POINT(a.longitude, a.latitude), POINT(d.longitude, d.latitude)) AS dist_m
    FROM ahead a
    JOIN v_restroom_detail d
      ON d.latitude  BETWEEN a.latitude  - v_dlat AND a.latitude  + v_dlat
     AND d.longitude BETWEEN a.longitude - v_dlng AND a.longitude + v_dlng
  )
  SELECT stop_sequence, stop_name AS get_off_stop, stops_ahead, restroom_name,
         ROUND(dist_m) AS dist_m,
         ROUND(bus_min + dist_m * v_walk_f / (4000 / 60), 1) AS total_min
  FROM candidate
  WHERE dist_m <= p_radius
    AND (   schedule_type IN ('상시', '미기재')
         OR (    NOT (schedule_type = '정시_평일' AND v_weekend)
             AND (   v_now        >= TIME_TO_SEC(open_time) / 60 AND v_now        < TIME_TO_SEC(close_time) / 60
                  OR v_now + 1440 >= TIME_TO_SEC(open_time) / 60 AND v_now + 1440 < TIME_TO_SEC(close_time) / 60)))
  ORDER BY total_min, stops_ahead
  LIMIT 5;
END //
DELIMITER ;

-- T15. 기대: Q8 과 같은 결과 (1위 돌곶이역2번출구 · 장위2동 주민센터 · 3.8분), 기준 시각 17:10 (평일에 실행)
CALL sp_recommend_stop('147', 10, 10, 500, '17:10:00');

-- ---------------------------------------------------------
-- F. 권한 관리 (DCL) [3장 데이터 언어 · 7장]
--    웹 서비스용 계정에는 조회(SELECT) 권한만 준다 → 웹이 뚫려도 데이터 수정·삭제 불가
--    ※ 비밀번호는 예시이므로 실제로 쓸 때는 바꾼다
-- ---------------------------------------------------------
-- T16. 기대: GRANT USAGE ... / GRANT SELECT ON `restroom_bus_db`.* TO `rb_web`@`localhost`
CREATE USER IF NOT EXISTS 'rb_web'@'localhost' IDENTIFIED BY 'ChangeMe!2026';
GRANT SELECT ON restroom_bus_db.* TO 'rb_web'@'localhost';
SHOW GRANTS FOR 'rb_web'@'localhost';
