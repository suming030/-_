"""실제 도보 경로 (T map 보행자 경로 API)

- 카카오는 도보 길찾기 API를 공개하지 않아(자동차 길찾기만 제공) T map을 쓴다.
- POST https://apis.openapi.sk.com/tmap/routes/pedestrian?version=1   (헤더 appKey)
    요청: startX/startY/endX/endY (경도/위도, WGS84), startName/endName
    응답: GeoJSON FeatureCollection
          - 첫 Point feature의 properties.totalDistance(m), totalTime(초)
          - LineString feature들의 geometry.coordinates = [[경도, 위도], ...] -> 지도에 그릴 실제 길

키(TMAP_APP_KEY)가 없거나 호출이 실패하면 None을 돌려주고, 추천은 기존 '직선거리 x 보정' 추정치를 쓴다.
같은 정류장 -> 같은 화장실 경로는 바뀌지 않으므로 메모리에 캐시해 호출 수(일일 한도)를 아낀다.
"""
import json
import threading
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

URL = "https://apis.openapi.sk.com/tmap/routes/pedestrian?version=1&format=json"
TIMEOUT_SEC = 4
CACHE_MAX = 5000


class TmapWalker:
    name = "tmap"

    def __init__(self, app_key):
        self.app_key = app_key
        self._cache = OrderedDict()
        self._lock = threading.Lock()

    def _request(self, start, end):
        body = {
            "startX": f"{start['longitude']:.7f}", "startY": f"{start['latitude']:.7f}",
            "endX": f"{end['longitude']:.7f}", "endY": f"{end['latitude']:.7f}",
            "startName": "start", "endName": "end",
            "reqCoordType": "WGS84GEO", "resCoordType": "WGS84GEO", "searchOption": "0",
        }
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
            "appKey": self.app_key, "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_tmap(data)

    def route(self, start, end):
        """start/end: latitude, longitude 를 가진 dict -> {distance_m, duration_s, path} 또는 None"""
        key = (round(start["latitude"], 6), round(start["longitude"], 6),
               round(end["latitude"], 6), round(end["longitude"], 6))
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        try:
            result = self._request(start, end)
        except Exception:      # 네트워크/한도 초과/키 오류 -> 추정치로 대체 (캐시하지 않음)
            return None
        if result:
            with self._lock:
                self._cache[key] = result
                while len(self._cache) > CACHE_MAX:
                    self._cache.popitem(last=False)
        return result

    def routes(self, pairs):
        """[(start, end), ...] 를 동시에 조회 -> 같은 순서의 결과 목록"""
        if not pairs:
            return []
        with ThreadPoolExecutor(max_workers=min(6, len(pairs))) as ex:
            return list(ex.map(lambda p: self.route(*p), pairs))


def parse_tmap(data):
    feats = data.get("features") or []
    dist = dur = None
    path = []
    for f in feats:
        props, geom = f.get("properties") or {}, f.get("geometry") or {}
        if dist is None and "totalDistance" in props:
            dist, dur = props.get("totalDistance"), props.get("totalTime")
        if geom.get("type") == "LineString":
            for lng, lat in geom.get("coordinates") or []:
                pt = [round(lat, 6), round(lng, 6)]
                if not path or path[-1] != pt:
                    path.append(pt)
    if dist is None:
        return None
    return {"distance_m": int(dist), "duration_s": int(dur or 0), "path": path}


def make_walker(app_key):
    return TmapWalker(app_key) if app_key else None
