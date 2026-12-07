/* 백엔드 REST API 호출. 화면 코드는 이 함수들만 사용한다.
 * 서버가 Mock(엑셀 데이터) -> MySQL로 바뀌어도 응답 구조가 같으므로 이 파일과 화면은 그대로다. */
const BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

async function post(path, body) {
  let res;
  try {
    res = await fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new Error("서버에 연결할 수 없습니다. 백엔드(Flask)가 켜져 있는지 확인하세요.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
  return data;
}

async function get(path, params = {}) {
  const qs = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""),
  ).toString();
  let res;
  try {
    res = await fetch(`${BASE}${path}${qs ? `?${qs}` : ""}`);
  } catch {
    throw new Error("서버에 연결할 수 없습니다. 백엔드(Flask)가 켜져 있는지 확인하세요.");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `요청 실패 (${res.status})`);
  return body;
}

const RemoteApi = {
  info: () => get("/api/info"),

  // 핵심(자동): 실시간 위치 -> 타고 있는 버스·지난 정류장 추측
  // points: [{lat, lng, t(epoch 초)}] / session: 실시간 차량 매칭 누적용 / demoRouteId: 시연 모드 노선
  guessTrip: (points, { session, demoRouteId } = {}) =>
    post("/api/trip/guess", {
      points: points.map(({ lat, lng, t }) => ({ lat, lng, t })),
      session,
      demo_route_id: demoRouteId,
    }),

  // 핵심: 노선 -> 정류장 -> 하차 추천
  searchRoutes: (keyword) => get("/api/routes", { keyword }),
  routeStops: (routeId) => get(`/api/routes/${encodeURIComponent(routeId)}/stops`),
  recommendation: (routeId, { fromSeq, maxStops, radius, filters, includeCurrent, at, vehId, demo }) =>
    get(`/api/routes/${encodeURIComponent(routeId)}/recommendation`, {
      from_seq: fromSeq,
      veh_id: vehId,
      demo: demo ? 1 : "",
      max_stops: maxStops,
      radius,
      filters: filters.join(","),
      include_current: includeCurrent ? 1 : "",
      at,
    }),

  // 보조: 정류장 주변 화장실
  searchBusStops: (keyword) => get("/api/bus-stops", { keyword }),
  busStopsNearby: (lat, lng, radius = 500) => get("/api/bus-stops/nearby", { lat, lng, radius }),
  getBusStop: (stopId) => get(`/api/bus-stops/${encodeURIComponent(stopId)}`),
  nearbyRestrooms: (stopId, radius, filters) =>
    get(`/api/bus-stops/${encodeURIComponent(stopId)}/nearby-restrooms`, {
      radius,
      filters: filters.join(","),
    }),
  getRestroom: (id, stopId) => get(`/api/restrooms/${encodeURIComponent(id)}`, { stopId }),
  // 지도 화면 영역 안 화장실 (정류장 검색 없이 지도에 표시)
  restroomsInBounds: ({ sw, ne }, { center, filters = [] } = {}) =>
    get("/api/restrooms/in-bounds", {
      sw_lat: sw.lat, sw_lng: sw.lng, ne_lat: ne.lat, ne_lng: ne.lng,
      lat: center?.lat, lng: center?.lng, filters: filters.join(","),
    }),
};

/* GitHub Pages(서버 없음) 빌드: 같은 함수를 브라우저 안 엔진으로 처리 (npm run build:pages) */
const STATIC = import.meta.env.VITE_STATIC === "1";
const local = () => import("./local/engine.js").then((m) => m.Api);
export const Api = STATIC
  ? Object.fromEntries(Object.keys(RemoteApi).map((k) => [k, (...args) => local().then((L) => L[k](...args))]))
  : RemoteApi;
