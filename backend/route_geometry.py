"""버스 노선의 실제 도로 경로 (scripts/fetch_route_paths.py 로 받아 둔 backend/route_paths/*.json).

- 정류장 간 도로 거리(서울시 노선정보조회 fullSectDist)로 버스 이동거리를 계산하고
- 지도에 버스가 실제로 다니는 길을 그린다.
파일이 없거나 정류장이 맞지 않는 구간은 None 을 돌려주고, 부르는 쪽이 직선 추정으로 대신한다.
DB 테이블이 아니라 화면·계산용 보조 파일이다.
"""
import json
import math
from functools import lru_cache
from pathlib import Path

PATH_DIR = Path(__file__).resolve().parent / "route_paths"
SNAP_MAX_M = 120   # 정류장이 경로에서 이보다 멀면 그 정류장 주변은 경로를 그리지 않는다
                   # (공항버스·경기 경유 노선 일부는 API 경로 좌표가 노선 일부만 담고 있음)


def _gap_m(p, s):
    k = math.cos(math.radians(p[0]))
    return math.hypot((p[1] - float(s["longitude"])) * 111320 * k, (p[0] - float(s["latitude"])) * 110540)


@lru_cache(maxsize=256)
def load(route_id):
    f = PATH_DIR / f"{route_id}.json"
    if not f.exists():
        return None
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # seq -> (stop_id, path_idx, sect_m)
    d["by_seq"] = {s[0]: (str(s[1]), s[2], s[3]) for s in d.get("stops", [])}
    return d


class RouteGeometry:
    """한 노선의 우리 DB 정류장(stop_sequence, stop_id)과 경로 파일을 맞춰 본 결과."""

    def __init__(self, route_id, stops):
        self.data = load(str(route_id))
        self.path = self.data["path"] if self.data else []
        self._ok = set()  # 순번·정류장 ID 가 경로 파일과 같은 우리 stop_sequence (도로 거리 사용 가능)
        self._idx = {}    # 우리 stop_sequence -> path 인덱스 (경로에 제대로 붙은 정류장만, 지도용)
        if not self.data:
            return
        by_seq = self.data["by_seq"]
        for s in stops:
            hit = by_seq.get(s["stop_sequence"])
            if hit and hit[0] == str(s["stop_id"]):
                self._ok.add(s["stop_sequence"])
                if _gap_m(self.path[hit[1]], s) <= SNAP_MAX_M:
                    self._idx[s["stop_sequence"]] = hit[1]

    @property
    def available(self):
        return bool(self._ok)

    def sect_m(self, prev, stop):
        """prev -> stop 구간의 도로 거리(m). 정류장이 경로 파일과 맞지 않으면 None."""
        seq = stop["stop_sequence"]
        if seq not in self._ok or prev["stop_sequence"] not in self._ok:
            return None
        if not stop.get("wrapped") and prev["stop_sequence"] != seq - 1:
            return None
        if stop.get("wrapped") and prev["stop_sequence"] != seq - 1 and seq != 2:
            return None
        d = self.data["by_seq"][seq][2]
        return d if d and d > 0 else None

    def segment(self, prev, stop):
        """prev -> stop 구간의 도로 좌표 [[lat,lng],...]. 없으면 None."""
        a, b = self._idx.get(prev["stop_sequence"]), self._idx.get(stop["stop_sequence"])
        if a is None or b is None:
            return None
        if not stop.get("wrapped") and prev["stop_sequence"] != stop["stop_sequence"] - 1:
            return None
        seg = self.path[a: b + 1] if b >= a else self.path[a:] + self.path[: b + 1]  # 순환 노선은 처음으로 이어짐
        # 그린 선의 길이가 도로 거리와 크게 다르면(경로 좌표 일부 누락) 쓰지 않는다
        want = self.data["by_seq"].get(stop["stop_sequence"], (None, None, 0))[2]
        length = sum(_gap_m(p, {"latitude": q[0], "longitude": q[1]}) for p, q in zip(seg, seg[1:]))
        if want and not (0.6 * want <= length <= 1.6 * want + 50):
            return None
        return seg
