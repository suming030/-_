"""환경변수 기반 설정. 비밀값은 .env 파일(깃에 올리지 않음)에서 읽는다."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# mock  : backend/mock_data/*.json (엑셀 변환본) 사용 — DB 없이 시연 가능
# mysql : 팀원이 구축한 MySQL 8.0 DB 사용
DATA_SOURCE = os.getenv("DATA_SOURCE", "mock").strip().lower()

# 카카오맵 JavaScript 키 (브라우저에 노출되는 키이므로 카카오 개발자 콘솔에서 도메인 제한 필수)
KAKAO_JS_KEY = os.getenv("KAKAO_JS_KEY", "").strip()

MYSQL = {
    "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "database": os.getenv("MYSQL_DATABASE", "restroom_bus_db"),
}

MOCK_DATA_DIR = ROOT / "backend" / "mock_data"

# 서울시 실시간 버스 API 키 (공공데이터포털 '일반 인증키'). 없으면 위치 추측만 사용.
SEOUL_BUS_API_KEY = os.getenv("SEOUL_BUS_API_KEY", "").strip()

# T map 보행자 경로 API 키 (SK open API). 없으면 도보시간은 직선거리 x 보정 추정치.
TMAP_APP_KEY = os.getenv("TMAP_APP_KEY", "").strip()

# 반경 검색 허용 범위 (m)
DEFAULT_RADIUS = 500
MIN_RADIUS = 100
MAX_RADIUS = 2000
