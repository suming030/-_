-- =====================================================================
-- 웹 API가 실행하는 조회 SQL 모음 (backend/repositories/mysql_repository.py 와 동일)
-- 팀원이 만든 DB에서 직접 실행해 결과를 검증하는 용도.
--
-- [전제] 테이블/컬럼명은 최종 엑셀과 동일 (bus_route, bus_stop, route_stop,
--        restroom, restroom_hours, restroom_facility, restroom_fixture)
--        팀원 스키마의 이름이 다르면 mysql_repository.py 의 SQL만 고치면 된다.
-- =====================================================================

-- 0) 스키마 확인: 팀원 DB 컬럼이 웹에서 쓰는 컬럼과 같은지
SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_KEY
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('bus_route','bus_stop','route_stop','restroom',
                     'restroom_hours','restroom_facility','restroom_fixture')
ORDER BY TABLE_NAME, ORDINAL_POSITION;

-- 1) 정류장 검색  GET /api/bus-stops?keyword=강남역
SET @kw = '강남역';
SELECT stop_id, ars_id, stop_name, latitude, longitude
FROM bus_stop
WHERE ars_id = @kw
   OR REPLACE(stop_name, ' ', '') LIKE CONCAT('%', REPLACE(@kw, ' ', ''), '%')
ORDER BY CASE WHEN ars_id = @kw THEN 0
              WHEN stop_name = @kw THEN 1
              WHEN stop_name LIKE CONCAT(@kw, '%') THEN 3
              ELSE 4 END, stop_name
LIMIT 30;

-- 2) 정류장 + 경유 노선  GET /api/bus-stops/{stopId}
SET @stop_id = '121000091';
SELECT rs.route_id, br.route_name, rs.stop_sequence
FROM route_stop rs
JOIN bus_route br ON br.route_id = rs.route_id
WHERE rs.stop_id = @stop_id
ORDER BY br.route_name;

-- 3) 반경 내 화장실  GET /api/bus-stops/{stopId}/nearby-restrooms?radius=500
--    * ST_Distance_Sphere(POINT(경도, 위도), POINT(경도, 위도)) -> m (지구 곡률 반영 직선거리)
--    * POINT는 (x=경도, y=위도) 순서!
--    * BETWEEN 사각형으로 후보를 먼저 줄이고(인덱스 사용), 정확한 원 반경은 HAVING으로 거른다.
--    * 정류장-화장실 FK 없이 좌표로만 연결 (별도 연결 테이블 만들지 않음)
SET @radius = 500;
SELECT latitude, longitude INTO @lat, @lng FROM bus_stop WHERE stop_id = @stop_id;
SET @dlat = @radius / 111000;
SET @dlng = @radius / (111000 * COS(RADIANS(@lat)));

SELECT r.source_record_id, r.restroom_name, r.road_address, r.lot_address,
       r.latitude, r.longitude, r.access_type,
       h.schedule_type, h.open_time, h.close_time,
       f.accessible_restroom_present, f.diaper_changing_station_present,
       f.emergency_bell_present, f.entrance_cctv_present,
       ROUND(ST_Distance_Sphere(POINT(r.longitude, r.latitude), POINT(@lng, @lat)), 1) AS distance_m
FROM restroom r
LEFT JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
LEFT JOIN restroom_facility f ON f.source_record_id = r.source_record_id
WHERE r.latitude  BETWEEN @lat - @dlat AND @lat + @dlat
  AND r.longitude BETWEEN @lng - @dlng AND @lng + @dlng
  -- 필터 예시 (복수 선택 시 AND로 추가):
  -- AND f.accessible_restroom_present = TRUE
  -- AND f.entrance_cctv_present = TRUE
HAVING distance_m <= @radius
ORDER BY distance_m;

-- 4) 화장실 상세  GET /api/restrooms/{restroomId}
--    LEFT JOIN 이므로 restroom_fixture(2,180건)에 없는 화장실도 기본정보는 조회된다.
SET @rid = 289570;
SELECT r.*, h.schedule_type, h.open_time, h.close_time,
       f.male_restroom_present, f.female_restroom_present, f.shared_restroom_present,
       f.accessible_restroom_present, f.diaper_changing_station_present,
       f.emergency_bell_present, f.entrance_cctv_present,
       x.male_toilet_count, x.male_urinal_count, x.male_accessible_toilet_count,
       x.male_accessible_urinal_count, x.male_child_toilet_count, x.male_child_urinal_count,
       x.female_toilet_count, x.female_accessible_toilet_count, x.female_child_toilet_count
FROM restroom r
LEFT JOIN restroom_hours    h ON h.source_record_id = r.source_record_id
LEFT JOIN restroom_facility f ON f.source_record_id = r.source_record_id
LEFT JOIN restroom_fixture  x ON x.source_record_id = r.source_record_id
WHERE r.source_record_id = @rid;

-- 5) (권장) 반경 검색 속도용 인덱스 — 컬럼 추가 없이 인덱스만. 팀원과 협의 후 적용.
-- CREATE INDEX idx_restroom_lat_lng ON restroom (latitude, longitude);
-- CREATE INDEX idx_bus_stop_lat_lng ON bus_stop (latitude, longitude);
-- CREATE INDEX idx_bus_stop_ars     ON bus_stop (ars_id);
-- CREATE INDEX idx_route_stop_stop  ON route_stop (stop_id);

-- 6) 검증: mock(엑셀) 결과와 비교 — 강남역9번출구(121000091) 기준
--    300m: 4곳 / 500m: 5곳 / 1km: 28곳, 가장 가까운 곳 '강남역' 156.2m (엑셀 2026-11-25 버전 기준)

-- =====================================================================
-- 7) [핵심] 최적 하차 정류장 추천에 쓰는 조회  GET /api/routes/{routeId}/recommendation
--    (시간 계산·정렬·운영시간 판정은 backend/recommend.py 에서 수행)
-- =====================================================================
-- 7-1) 노선 검색
SELECT br.route_id, br.route_name, COUNT(rs.stop_sequence) AS stop_count
FROM bus_route br LEFT JOIN route_stop rs ON rs.route_id = br.route_id
WHERE br.route_name LIKE '%241%'
GROUP BY br.route_id, br.route_name;

-- 7-2) 현재 정류장 이후 정류장 (stop_sequence 순서 = 버스 진행 방향)
--      같은 정류장을 두 번 지나도 순번이 달라서 순서대로 나온다.
SET @route_id = '100100595';   -- 241번
SET @from_seq = 62;            -- 언주역2번출구.차병원사거리
SELECT rs.stop_sequence, s.stop_id, s.stop_name, s.latitude, s.longitude
FROM route_stop rs JOIN bus_stop s ON s.stop_id = rs.stop_id
WHERE rs.route_id = @route_id AND rs.stop_sequence > @from_seq
ORDER BY rs.stop_sequence
LIMIT 10;

-- 7-3) 후보 정류장 각각의 반경 500m 화장실 (위 3번 쿼리를 후보마다 실행)
--      한 번에 보고 싶을 때: 후보 정류장 x 화장실 조합을 한 쿼리로
WITH upcoming AS (
  SELECT rs.stop_sequence, s.stop_id, s.stop_name, s.latitude, s.longitude
  FROM route_stop rs JOIN bus_stop s ON s.stop_id = rs.stop_id
  WHERE rs.route_id = @route_id AND rs.stop_sequence > @from_seq
  ORDER BY rs.stop_sequence LIMIT 10
)
SELECT u.stop_sequence, u.stop_name, r.source_record_id, r.restroom_name,
       ROUND(ST_Distance_Sphere(POINT(r.longitude, r.latitude), POINT(u.longitude, u.latitude)), 1) AS distance_m
FROM upcoming u
JOIN restroom r
  ON r.latitude  BETWEEN u.latitude  - 0.0045 AND u.latitude  + 0.0045
 AND r.longitude BETWEEN u.longitude - 0.0057 AND u.longitude + 0.0057
WHERE ST_Distance_Sphere(POINT(r.longitude, r.latitude), POINT(u.longitude, u.latitude)) <= 500
ORDER BY u.stop_sequence, distance_m;
-- 기대값(엑셀 기준): 2정거장 뒤 '신논현역3번출구'에서 '신논현역 화장실' 약 88m
