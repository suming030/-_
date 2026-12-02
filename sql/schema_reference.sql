-- =====================================================================
-- [참고용] 웹 API가 기대하는 테이블 구조 (최종 엑셀 컬럼 그대로)
-- ※ 실제 DB는 팀원이 만든 스키마를 따른다. 이 파일은 팀원 스키마와 비교/검토용이며,
--   팀원 DB 없이 로컬에서 MySQL 연동을 미리 테스트할 때만 사용한다.
-- ※ 타입은 엑셀 값 기준 추정치. 엑셀이 바뀌면 함께 확인할 것.
-- =====================================================================
CREATE DATABASE IF NOT EXISTS restroom_db DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE restroom_db;

CREATE TABLE bus_route (
  route_id   VARCHAR(20) PRIMARY KEY,
  route_name VARCHAR(50) NOT NULL
);

CREATE TABLE bus_stop (
  stop_id   VARCHAR(20) PRIMARY KEY,
  ars_id    VARCHAR(10),
  stop_name VARCHAR(100) NOT NULL,
  latitude  DECIMAL(12, 9) NOT NULL,
  longitude DECIMAL(12, 9) NOT NULL
);

CREATE TABLE route_stop (
  route_id      VARCHAR(20) NOT NULL,
  stop_sequence INT NOT NULL,
  stop_id       VARCHAR(20) NOT NULL,
  PRIMARY KEY (route_id, stop_sequence),
  FOREIGN KEY (route_id) REFERENCES bus_route (route_id),
  FOREIGN KEY (stop_id)  REFERENCES bus_stop (stop_id)
);

CREATE TABLE restroom (
  source_record_id INT PRIMARY KEY,
  restroom_name    VARCHAR(200) NOT NULL,
  road_address     VARCHAR(300),
  lot_address      VARCHAR(300),
  district_name    VARCHAR(20),
  latitude         DECIMAL(12, 9) NOT NULL,
  longitude        DECIMAL(12, 9) NOT NULL,
  phone_number     VARCHAR(50),
  access_type      VARCHAR(20),
  location_type    VARCHAR(50),
  remarks          VARCHAR(500)
);

CREATE TABLE restroom_hours (
  source_record_id INT PRIMARY KEY,
  schedule_type    VARCHAR(20),
  open_time        VARCHAR(5),   -- 'HH:MM' ('24:00' 포함). TIME 타입이어도 백엔드가 처리함
  close_time       VARCHAR(5),
  FOREIGN KEY (source_record_id) REFERENCES restroom (source_record_id)
);

CREATE TABLE restroom_facility (
  source_record_id                INT PRIMARY KEY,
  male_restroom_present           BOOLEAN NULL,
  female_restroom_present         BOOLEAN NULL,
  shared_restroom_present         BOOLEAN NULL,
  accessible_restroom_present     BOOLEAN NULL,
  diaper_changing_station_present BOOLEAN NULL,
  emergency_bell_present          BOOLEAN NULL,
  entrance_cctv_present           BOOLEAN NULL,
  FOREIGN KEY (source_record_id) REFERENCES restroom (source_record_id)
);

CREATE TABLE restroom_fixture (
  source_record_id               INT PRIMARY KEY,
  male_toilet_count              INT NULL,
  male_urinal_count              INT NULL,
  male_accessible_toilet_count   INT NULL,
  male_accessible_urinal_count   INT NULL,
  male_child_toilet_count        INT NULL,
  male_child_urinal_count        INT NULL,
  female_toilet_count            INT NULL,
  female_accessible_toilet_count INT NULL,
  female_child_toilet_count      INT NULL,
  FOREIGN KEY (source_record_id) REFERENCES restroom (source_record_id)
);
