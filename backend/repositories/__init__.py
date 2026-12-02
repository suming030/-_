"""데이터 저장소 선택. DATA_SOURCE 환경변수 하나로 mock <-> mysql 전환.

두 저장소는 같은 메서드와 같은 반환 구조를 가진다:
    search_bus_stops(keyword, limit) -> list[dict]
    get_bus_stop(stop_id)            -> dict | None   (경유 노선 routes 포함)
    bus_stops_in_bounds(sw_lat, sw_lng, ne_lat, ne_lng, limit) -> list[dict]
    nearby_restrooms(stop, radius_m, filters) -> list[dict]  (거리순)
    get_restroom(restroom_id, stop=None) -> dict | None
    info() -> dict  (데이터 출처/건수)
"""
from backend import config


def get_repository():
    if config.DATA_SOURCE == "mysql":
        from backend.repositories.mysql_repository import MySQLRepository
        return MySQLRepository(config.MYSQL)
    from backend.repositories.mock_repository import MockRepository
    return MockRepository(config.MOCK_DATA_DIR)
