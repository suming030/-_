"""Flask 앱 — REST API + (빌드된 경우) React 화면(web/dist) 제공.

API — 핵심: 최적 하차 정류장 추천
  GET /api/routes?keyword=241                          노선 검색
  GET /api/routes/<route_id>/stops                     노선 경유 정류장 (stop_sequence 순)
  GET /api/routes/<route_id>/recommendation?from_seq=62&max_stops=10&radius=500&filters=&at=HH:MM
API — 보조: 정류장 주변 화장실
  GET /api/info
  GET /api/bus-stops?keyword=강남                      정류장명 / ARS 번호 검색
  GET /api/bus-stops/nearby?lat=&lng=&radius=500       내 위치 주변 정류장
  GET /api/bus-stops/in-bounds?sw_lat=&sw_lng=&ne_lat=&ne_lng=
  GET /api/bus-stops/<stop_id>                         정류장 + 경유 노선
  GET /api/bus-stops/<stop_id>/nearby-restrooms?radius=500&filters=accessible,diaper
  GET /api/restrooms/<restroom_id>?stopId=<stop_id>    화장실 상세 (stopId 주면 거리 포함)
"""
import os

from flask import Flask, jsonify, request, send_from_directory

from backend import config
from backend import formatters as fmt
from backend import recommend as rec
from backend import trip_guess as tg
from backend import realtime_match as rt
from backend.walk_route import make_walker
from backend.seoul_bus import BusApiError, FakeProvider, make_provider
from backend.repositories import get_repository

WEB_DIST = config.ROOT / "web" / "dist"

# 다른 주소에서 API를 부르는 경우 허용할 출처
#  - Vite 개발서버 / 미리보기, 안드로이드 앱(https://localhost), iOS 앱(capacitor://localhost)
CORS_ORIGINS = set(filter(None, os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:4173,https://localhost,http://localhost,capacitor://localhost",
).split(",")))


def create_app():
    app = Flask(__name__, static_folder=None)
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    repo = get_repository()
    real_provider = make_provider(config.SEOUL_BUS_API_KEY, repo)   # 키 없으면 None
    demo_provider = FakeProvider(repo)                               # 시연 모드 전용 가상 차량
    walker = make_walker(config.TMAP_APP_KEY)                        # T map 키 없으면 None -> 도보 추정치

    def error(status, message):
        return jsonify({"error": message}), status

    @app.after_request
    def cors(resp):
        origin = request.headers.get("Origin")
        if origin in CORS_ORIGINS and request.path.startswith("/api/"):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
        return resp

    @app.get("/api/info")
    def info():
        return jsonify({**repo.info(), "realtime_bus_api": real_provider is not None,
                        "walk_route_api": walker is not None})

    @app.get("/api/bus-stops")
    def search_bus_stops():
        keyword = request.args.get("keyword", "").strip()
        if len(keyword) < 1:
            return error(400, "keyword를 입력하세요.")
        limit = min(request.args.get("limit", 30, type=int), 100)
        items = repo.search_bus_stops(keyword, limit)
        return jsonify({"keyword": keyword, "count": len(items), "items": items})

    @app.get("/api/bus-stops/in-bounds")
    def bus_stops_in_bounds():
        try:
            box = [float(request.args[k]) for k in ("sw_lat", "sw_lng", "ne_lat", "ne_lng")]
        except (KeyError, ValueError):
            return error(400, "sw_lat, sw_lng, ne_lat, ne_lng가 필요합니다.")
        limit = min(request.args.get("limit", 300, type=int), 500)
        items = repo.bus_stops_in_bounds(*box, limit=limit)
        return jsonify({"count": len(items), "items": items})

    @app.get("/api/bus-stops/nearby")
    def bus_stops_nearby():
        try:
            lat, lng = float(request.args["lat"]), float(request.args["lng"])
        except (KeyError, ValueError):
            return error(400, "lat, lng가 필요합니다.")
        radius = max(50, min(2000, request.args.get("radius", 500, type=int)))
        items = repo.bus_stops_nearby(lat, lng, radius, limit=min(request.args.get("limit", 20, type=int), 50))
        return jsonify({"radius_m": radius, "count": len(items), "items": items})

    # ── 버스 노선 / 최적 하차 추천 (핵심 기능) ──────────────────────
    @app.get("/api/routes")
    def search_routes():
        keyword = request.args.get("keyword", "").strip()
        if not keyword:
            return error(400, "keyword(노선 번호)를 입력하세요.")
        items = repo.search_routes(keyword, min(request.args.get("limit", 30, type=int), 100))
        return jsonify({"keyword": keyword, "count": len(items), "items": items})

    @app.post("/api/trip/guess")
    def trip_guess():
        """실시간 위치 -> 타고 있는 노선 후보 + 방금 지난 정류장 추측
        body: {"points": [{"lat": 37.5, "lng": 127.0}, ...]}  (오래된 것 -> 최신 순, 최대 20개)"""
        body = request.get_json(silent=True) or {}
        try:
            points = [{"lat": float(p["lat"]), "lng": float(p["lng"]),
                       "t": float(p["t"]) if p.get("t") else None}
                      for p in body.get("points", [])][-20:]
        except (KeyError, TypeError, ValueError):
            return error(400, "points는 [{lat, lng, t}, ...] 형식이어야 합니다. (t = epoch 초, 선택)")
        if not points:
            return error(400, "위치(points)가 필요합니다.")
        result = tg.guess(repo, points)

        # 실시간 차량 매칭 (키가 있거나 시연 모드일 때)
        demo_route = body.get("demo_route_id")
        provider = None
        if demo_route:
            provider = demo_provider
            loc = tg.locate_on_route(repo, demo_route, points[-1]["lat"], points[-1]["lng"])
            if loc:
                provider.set_rider(demo_route, points[-1]["lat"], points[-1]["lng"], loc["from_seq"], points[-1]["t"])
        elif real_provider:
            provider = real_provider
        if provider is None:
            result["realtime"] = {"available": False,
                                  "message": "실시간 버스 API 키가 없어 위치 추측만 사용합니다."}
        else:
            try:
                result["realtime"] = rt.match(provider, repo, body.get("session"), points,
                                              [c["route"]["route_id"] for c in result["candidates"]])
            except BusApiError as e:
                result["realtime"] = {"available": False, "message": str(e)}
        return jsonify(result)

    @app.get("/api/routes/<route_id>/stops")
    def route_stops(route_id):
        route = repo.get_route(route_id)
        if route is None:
            return error(404, "노선을 찾을 수 없습니다.")
        items = repo.route_stops(route_id)
        return jsonify({"route": route, "count": len(items), "items": items})

    @app.get("/api/routes/<route_id>/recommendation")
    def recommendation(route_id):
        from_seq = request.args.get("from_seq", type=int)
        if from_seq is None:
            return error(400, "from_seq(현재 정류장 순번)가 필요합니다.")
        max_stops = max(1, min(rec.MAX_MAX_STOPS, request.args.get("max_stops", rec.DEFAULT_MAX_STOPS, type=int)))
        radius = max(config.MIN_RADIUS, min(config.MAX_RADIUS,
                                            request.args.get("radius", config.DEFAULT_RADIUS, type=int)))
        filters = fmt.parse_filters(request.args.get("filters"))
        at = None
        if request.args.get("at"):  # 시연용: 특정 시각 기준 (예: at=23:30)
            try:
                h, m = map(int, request.args["at"].split(":"))
                at = rec.now_seoul().replace(hour=h, minute=m, second=0, microsecond=0)
            except ValueError:
                return error(400, "at은 HH:MM 형식이어야 합니다.")
        # 확정된 차량(veh_id)이 있으면 그 차량의 정류장별 실제 도착예정시간을 사용
        eta, eta_error = None, None
        veh_id = request.args.get("veh_id")
        if veh_id:
            provider = demo_provider if request.args.get("demo") in ("1", "true") else real_provider
            if provider:
                try:
                    arr = provider.arrivals(route_id)
                    eta = {seq: secs for seq, lst in arr.items() for vid, secs in lst if vid == veh_id and secs}
                except BusApiError as e:
                    eta_error = str(e)
        try:
            result = rec.recommend(repo, route_id, from_seq, max_stops=max_stops,
                                   radius_m=radius, filters=filters, at=at,
                                   include_current=request.args.get("include_current") in ("1", "true"),
                                   eta_by_seq=eta, walker=walker)
        except LookupError as e:
            return error(404, str(e))
        result["distance_note"] = fmt.DISTANCE_NOTE
        if eta_error:
            result["assumptions"]["realtime_error"] = eta_error
        return jsonify(result)

    @app.get("/api/bus-stops/<stop_id>")
    def get_bus_stop(stop_id):
        stop = repo.get_bus_stop(stop_id)
        return jsonify(stop) if stop else error(404, "정류장을 찾을 수 없습니다.")

    @app.get("/api/bus-stops/<stop_id>/nearby-restrooms")
    def nearby_restrooms(stop_id):
        stop = repo.get_bus_stop(stop_id)
        if stop is None:
            return error(404, "정류장을 찾을 수 없습니다.")
        radius = request.args.get("radius", config.DEFAULT_RADIUS, type=int)
        radius = max(config.MIN_RADIUS, min(config.MAX_RADIUS, radius))
        filters = fmt.parse_filters(request.args.get("filters"))
        items = repo.nearby_restrooms(stop, radius, filters)
        return jsonify({
            "stop": stop,
            "radius_m": radius,
            "filters": filters,
            "distance_type": "straight_line_sphere",
            "distance_note": fmt.DISTANCE_NOTE,
            "count": len(items),
            "items": items,
        })

    @app.get("/api/restrooms/in-bounds")
    def restrooms_in_bounds():
        """지도 화면 영역 안 화장실 — 정류장 검색 없이 지도에 바로 표시"""
        try:
            box = [float(request.args[k]) for k in ("sw_lat", "sw_lng", "ne_lat", "ne_lng")]
        except (KeyError, ValueError):
            return error(400, "sw_lat, sw_lng, ne_lat, ne_lng가 필요합니다.")
        if box[2] - box[0] > 0.2 or box[3] - box[1] > 0.25:
            return error(400, "영역이 너무 넓어요. 지도를 더 확대해 주세요.")
        center = None
        if request.args.get("lat") and request.args.get("lng"):
            center = (request.args.get("lat", type=float), request.args.get("lng", type=float))
        filters = fmt.parse_filters(request.args.get("filters"))
        limit = max(1, min(500, request.args.get("limit", 300, type=int)))
        items = repo.restrooms_in_bounds(*box, filters, center=center, limit=limit)
        return jsonify({"count": len(items), "limit": limit, "filters": filters,
                        "distance_note": fmt.DISTANCE_NOTE, "items": items})

    @app.get("/api/restrooms/<int:restroom_id>")
    def get_restroom(restroom_id):
        stop = None
        stop_id = request.args.get("stopId")
        if stop_id:
            stop = repo.get_bus_stop(stop_id)
        detail = repo.get_restroom(restroom_id, stop)
        if detail is None:
            return error(404, "화장실을 찾을 수 없습니다.")
        if stop is not None:
            detail["distance_note"] = fmt.DISTANCE_NOTE
        return jsonify(detail)

    # ── React 화면 (web/dist) — `cd web && npm run build` 후 제공됨 ──────────
    @app.get("/")
    @app.get("/<path:path>")
    def spa(path=""):
        if path.startswith("api/"):
            return error(404, "없는 API입니다.")
        if not (WEB_DIST / "index.html").exists():
            return ("<h3>React 화면이 아직 빌드되지 않았습니다.</h3>"
                    "<p>개발 중: <code>cd web &amp;&amp; npm run dev</code> 후 http://localhost:5173 접속<br>"
                    "또는 <code>cd web &amp;&amp; npm run build</code> 후 이 페이지 새로고침</p>"), 200
        target = WEB_DIST / path
        if path and target.is_file():
            return send_from_directory(WEB_DIST, path)
        return send_from_directory(WEB_DIST, "index.html")

    @app.errorhandler(Exception)
    def handle_error(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            return error(e.code, e.description)
        app.logger.exception(e)
        return error(500, f"서버 오류: {type(e).__name__}")

    return app


app = create_app()

if __name__ == "__main__":
    print(f"DATA_SOURCE={config.DATA_SOURCE}  KAKAO_JS_KEY={'설정됨' if config.KAKAO_JS_KEY else '없음'}")
    # 휴대폰(앱)에서 접속하려면 .env 에 FLASK_HOST=0.0.0.0 (같은 와이파이)
    app.run(host=os.getenv("FLASK_HOST", "127.0.0.1"), port=5000, debug=True)
