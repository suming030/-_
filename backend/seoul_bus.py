"""서울시 실시간 버스 API 클라이언트 (공공데이터포털)

- 버스위치정보조회: http://ws.bus.go.kr/api/rest/buspos/getBusPosByRtid?busRouteId=&serviceKey=
    item: vehId, plainNo, gpsX(경도), gpsY(위도), sectOrd(구간순번), stopFlag(1=정류소 도착),
          dataTm(데이터 시각), nextStId, lastStnId, isrunyn ...
- 버스도착정보조회: http://ws.bus.go.kr/api/rest/arrive/getArrInfoByRouteAll?busRouteId=&serviceKey=
    item(정류장별): staOrd, stId, arsId, vehId1/vehId2(첫·둘째 도착 차량), exps1/exps2(도착예정 초),
          kals1/neus1(다른 방식 예측 초), arrmsg1/arrmsg2("3분20초후[2번째 전]") ...

우리 DB의 route_id / stop_id / ars_id 가 서울시 busRouteId / stId / arsId 와 같은 체계라 그대로 넘긴다.

키(SEOUL_BUS_API_KEY)가 없으면 사용하지 않는다. 'demo' 이면 시연용 가상 차량(FakeProvider)을 쓴다.
요청 수를 아끼기 위해 노선별 응답을 잠깐 캐시한다 (개발계정은 일일 호출 한도가 있음).
"""
import json
import random
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

BASE = "http://ws.bus.go.kr/api/rest"
POS_CACHE_SEC = 12
ARR_CACHE_SEC = 20
TIMEOUT_SEC = 6


class BusApiError(Exception):
    pass


def _parse(raw):
    """JSON 또는 XML 응답 -> (헤더코드, 메시지, item 목록)"""
    text = raw.decode("utf-8", errors="replace").strip()
    if text.startswith("{"):
        d = json.loads(text)
        head = d.get("msgHeader") or d.get("ServiceResult", {}).get("msgHeader", {})
        body = d.get("msgBody") or d.get("ServiceResult", {}).get("msgBody", {}) or {}
        items = body.get("itemList") or []
        if isinstance(items, dict):
            items = [items]
        return str(head.get("headerCd", "")), head.get("headerMsg", ""), items
    root = ET.fromstring(text)
    cd = root.findtext(".//headerCd") or root.findtext(".//returnReasonCode") or ""
    msg = root.findtext(".//headerMsg") or root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg") or ""
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("itemList")]
    return cd, msg, items


def _num(v, cast=float):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


_ARRMSG = re.compile(r"(?:(\d+)분)?\s*(?:(\d+)초)?후")


def _eta_seconds(item, n):
    """n번째(1/2) 도착 차량의 도착예정 초. 여러 예측값 중 있는 것을 사용, 없으면 arrmsg 해석."""
    for key in (f"exps{n}", f"kals{n}", f"neus{n}"):
        v = _num(item.get(key), int)
        if v and v > 0:
            return v
    msg = item.get(f"arrmsg{n}") or ""
    if "곧 도착" in msg:
        return 30
    m = _ARRMSG.search(msg)
    if m and (m.group(1) or m.group(2)):
        return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
    return None


class SeoulBusProvider:
    name = "seoul"

    def __init__(self, key):
        # 포털의 '인코딩 키'(%가 들어 있음)를 줘도 동작하도록 한 번 디코딩
        self.key = urllib.parse.unquote(key) if "%" in key else key
        self._cache = {}

    def _get(self, path, params, ttl):
        ck = (path, tuple(sorted(params.items())))
        hit = self._cache.get(ck)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        qs = urllib.parse.urlencode({"serviceKey": self.key, "resultType": "json", **params})
        try:
            with urllib.request.urlopen(f"{BASE}/{path}?{qs}", timeout=TIMEOUT_SEC) as r:
                raw = r.read()
        except Exception as e:  # 네트워크/타임아웃
            raise BusApiError(f"서울시 버스 API 연결 실패: {e}") from e
        try:
            cd, msg, items = _parse(raw)
        except Exception as e:
            raise BusApiError(f"서울시 버스 API 응답 해석 실패: {raw[:200]!r}") from e
        if cd not in ("0", "4", ""):   # 0=정상, 4=결과 없음
            raise BusApiError(f"서울시 버스 API 오류({cd}): {msg}")
        self._cache[ck] = (time.time(), items)
        return items

    def positions(self, route_id):
        """노선의 운행 중 차량 위치 목록"""
        out = []
        for it in self._get("buspos/getBusPosByRtid", {"busRouteId": route_id}, POS_CACHE_SEC):
            lat, lng = _num(it.get("gpsY")), _num(it.get("gpsX"))
            if not lat or not lng or it.get("isrunyn") == "0":
                continue
            out.append({
                "route_id": str(route_id), "veh_id": it.get("vehId"), "plain_no": it.get("plainNo"),
                "lat": lat, "lng": lng, "sect_ord": _num(it.get("sectOrd"), int),
                "stop_flag": it.get("stopFlag") == "1", "data_tm": it.get("dataTm"),
                "next_st_id": it.get("nextStId"),
            })
        return out

    def arrivals(self, route_id):
        """정류장 순번(staOrd) -> [(vehId, 도착예정초), ...]"""
        out = {}
        for it in self._get("arrive/getArrInfoByRouteAll", {"busRouteId": route_id}, ARR_CACHE_SEC):
            ord_ = _num(it.get("staOrd"), int)
            if ord_ is None:
                continue
            # 빈 칸은 vehId "0" 으로 온다 (실제 API 확인)
            out[ord_] = [(it.get(f"vehId{n}"), _eta_seconds(it, n)) for n in (1, 2)
                         if it.get(f"vehId{n}") not in (None, "", "0")]
        return out


class FakeProvider:
    """시연용 가상 차량. 실제 API와 같은 형태의 데이터를 만든다.
    - 사용자가 탄 노선(시연 노선)에는 사용자 위치와 같이 움직이는 차량 1대 + 앞뒤 차량
    - 다른 후보 노선에는 노선 위 임의 위치 차량들 (같은 도로를 달려도 같은 자리에 있지는 않음)
    """
    name = "demo"

    def __init__(self, repo):
        self.repo = repo
        self.rider = None     # {"route_id", "lat", "lng", "sect_ord"} — 시연 화면이 보낸 현재 위치
        self._rand = random.Random(7)

    def set_rider(self, route_id, lat, lng, sect_ord, t=None):
        # 시연은 빨리 감기(초속 수십 m)라 차량 시각을 초 단위로 자르면 위치가 어긋난다 -> 정확한 시각(t)을 같이 둔다
        self.rider = {"route_id": str(route_id), "lat": lat, "lng": lng, "sect_ord": sect_ord, "t": t}

    def _stops(self, route_id):
        return self.repo.route_stops(route_id)

    def positions(self, route_id):
        stops = self._stops(route_id)
        if len(stops) < 2:
            return []
        now = datetime.now().strftime("%Y%m%d%H%M%S")
        rnd = random.Random(hash((route_id, int(time.time() // 60))))
        out = []
        idx_pool = list(range(0, len(stops) - 1, max(1, len(stops) // 6)))
        for n, i in enumerate(idx_pool):
            s = stops[i]
            out.append({"route_id": str(route_id), "veh_id": f"9{route_id[-4:]}{n:02d}",
                        "plain_no": f"서울7{rnd.randint(0, 9)}사{rnd.randint(1000, 9999)}",
                        "lat": s["latitude"] + rnd.uniform(-0.002, 0.002),
                        "lng": s["longitude"] + rnd.uniform(-0.002, 0.002),
                        "sect_ord": s["stop_sequence"], "stop_flag": False, "data_tm": now, "next_st_id": None})
        r = self.rider
        if r and r["route_id"] == str(route_id):
            out.append({"route_id": str(route_id), "veh_id": "999241001", "plain_no": "서울74사2410",
                        "lat": r["lat"] + self._rand.uniform(-0.0002, 0.0002),
                        "lng": r["lng"] + self._rand.uniform(-0.0002, 0.0002),
                        "sect_ord": r["sect_ord"], "stop_flag": False, "data_tm": now, "next_st_id": None,
                        "t": r.get("t")})
        return out

    def arrivals(self, route_id):
        r = self.rider
        if not r or r["route_id"] != str(route_id):
            return {}
        stops = self._stops(route_id)
        out, secs, prev = {}, 0.0, {"latitude": r["lat"], "longitude": r["lng"]}
        from backend.recommend import _dist
        for s in stops:
            if s["stop_sequence"] <= (r["sect_ord"] or 0):
                continue
            secs += _dist(prev, s) * 1.3 / (17 * 1000 / 3600) + 25   # 실제 API 값처럼 정류장마다 다른 속도
            prev = s
            out[s["stop_sequence"]] = [("999241001", int(secs))]
            if len(out) > 30:
                break
        return out


def make_provider(key, repo):
    if not key:
        return None
    if key.strip().lower() == "demo":
        return FakeProvider(repo)
    return SeoulBusProvider(key.strip())
