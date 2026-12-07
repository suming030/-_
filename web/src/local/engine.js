/* 서버 없이 브라우저에서 도는 버전 (GitHub Pages 배포용).
 * backend/ 의 Python 로직(formatters, mock_repository, recommend, trip_guess, FakeProvider, realtime_match)을
 * 그대로 옮겼다. 응답 구조가 Flask API와 같아서 화면 코드는 바뀌지 않는다.
 * 데이터: 빌드 때 backend/mock_data/*.json 을 data/ 로 복사해 처음 한 번 내려받는다.
 * 서울시 실시간 버스 API는 브라우저에서 부를 수 없어(키 노출·http) 시연용 가상 차량만 쓴다. */

/* ── formatters ─────────────────────────────────────────── */
const BUS_STOP_COLUMNS = ["stop_id", "ars_id", "stop_name", "latitude", "longitude"];
const RESTROOM_COLUMNS = ["source_record_id", "restroom_name", "road_address", "lot_address", "district_name",
  "latitude", "longitude", "phone_number", "access_type", "location_type", "remarks"];
const HOURS_COLUMNS = ["schedule_type", "open_time", "close_time"];
const FACILITY_COLUMNS = ["male_restroom_present", "female_restroom_present", "shared_restroom_present",
  "accessible_restroom_present", "diaper_changing_station_present", "emergency_bell_present", "entrance_cctv_present"];
const FIXTURE_COLUMNS = ["male_toilet_count", "male_urinal_count", "male_accessible_toilet_count",
  "male_accessible_urinal_count", "male_child_toilet_count", "male_child_urinal_count",
  "female_toilet_count", "female_accessible_toilet_count", "female_child_toilet_count"];
const FILTER_COLUMNS = {
  accessible: "accessible_restroom_present",
  diaper: "diaper_changing_station_present",
  bell: "emergency_bell_present",
  cctv: "entrance_cctv_present",
};
const SCHEDULE_ALWAYS = "상시";
const SCHEDULE_UNKNOWN = "미기재";
const SCHEDULE_WEEKDAY = "정시_평일";
const DISTANCE_NOTE = "지구 곡률을 고려한 직선거리(ST_Distance_Sphere 기준)이며, 실제 도보 이동거리와 다릅니다.";

const r1 = (x) => Math.round(x * 10) / 10;
const pick = (o, cols) => Object.fromEntries(cols.map((c) => [c, o?.[c] ?? null]));
const hhmm = (v) => (v == null ? null : String(v).trim().slice(0, 5));
const isNull = (row, cols) => row == null || cols.every((c) => row[c] == null);

function formatHours(row) {
  if (isNull(row, HOURS_COLUMNS)) return null;
  const st = row.schedule_type;
  const openT = hhmm(row.open_time);
  let closeT = hhmm(row.close_time);
  const is24h = st === SCHEDULE_ALWAYS || (openT === "00:00" && closeT === "24:00");
  let overnight = false;
  if (closeT && closeT.length === 5 && closeT > "24:00") {
    closeT = `${String(Number(closeT.slice(0, 2)) - 24).padStart(2, "0")}${closeT.slice(2)}`;
    overnight = true;
  } else if (openT && closeT && closeT < openT) {
    overnight = true;
  }
  const isImputed = st === SCHEDULE_UNKNOWN;
  // 팀 DB 확인: 09:00~18:00으로 채운 값은 '미기재' 8곳뿐 -> 나머지는 실제 운영시간
  const mayBeImputed = false;
  let label;
  if (is24h) label = "24시간 개방";
  else if (isImputed) label = "운영시간 미확인";
  else {
    label = `${openT}~${closeT}`;
    if (overnight) label += "(익일)";
    if (st === SCHEDULE_WEEKDAY) label = "평일 " + label;
  }
  return { schedule_type: st, open_time: openT, close_time: closeT, is_24h: is24h, overnight,
    is_imputed: isImputed, may_be_imputed: mayBeImputed, label };
}

const formatFixture = (row) => (isNull(row, FIXTURE_COLUMNS) ? null : pick(row, FIXTURE_COLUMNS));

function formatBusStop(s) {
  const o = pick(s, BUS_STOP_COLUMNS);
  o.stop_id = String(o.stop_id);
  o.ars_id = o.ars_id == null ? null : String(o.ars_id);
  o.latitude = Number(o.latitude);
  o.longitude = Number(o.longitude);
  return o;
}

function formatRestroomSummary(base, hours, fac, d) {
  const o = pick(base, RESTROOM_COLUMNS);
  o.latitude = Number(o.latitude);
  o.longitude = Number(o.longitude);
  if (d != null) o.distance_m = r1(d);
  o.hours = formatHours(hours);
  o.facility = fac == null ? null : pick(fac, FACILITY_COLUMNS);
  return o;
}

const parseFilters = (list) => [...new Set(list || [])].filter((k) => k in FILTER_COLUMNS);

/* ── 거리 (MySQL ST_Distance_Sphere 와 같은 반지름) ───────────── */
const R = 6370986;
const rad = (d) => (d * Math.PI) / 180;
function sphere(lat1, lng1, lat2, lng2) {
  const p1 = rad(lat1), p2 = rad(lat2), dp = p2 - p1, dl = rad(lng2 - lng1);
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}
const distLL = (a, b) => sphere(a.latitude, a.longitude, b.latitude, b.longitude);

/* ── 저장소 (mock_repository) ──────────────────────────────── */
let dbPromise = null;
function loadDb() {
  if (dbPromise) return dbPromise;
  const base = `${import.meta.env.BASE_URL}data/`;
  const names = ["bus_stop", "bus_route", "route_stop", "restroom", "restroom_hours", "restroom_facility", "restroom_fixture", "_meta"];
  dbPromise = Promise.all(names.map((n) => fetch(`${base}${n}.json`).then((r) => {
    if (!r.ok) throw new Error(`데이터(${n})를 불러오지 못했어요.`);
    return r.json();
  }))).then(([stops, routes, routeStops, restrooms, hours, facility, fixture, meta]) => {
    const db = {};
    db.busStops = stops.filter((s) => s.latitude != null && s.longitude != null);
    db.stopById = new Map(db.busStops.map((s) => [String(s.stop_id), s]));
    db.routeName = new Map(routes.map((r) => [String(r.route_id), r.route_name]));
    db.routesByStop = new Map();
    db.stopsByRoute = new Map();
    for (const rs of routeStops) {
      const sid = String(rs.stop_id), rid = String(rs.route_id);
      if (!db.routesByStop.has(sid)) db.routesByStop.set(sid, []);
      db.routesByStop.get(sid).push(rs);
      if (!db.stopsByRoute.has(rid)) db.stopsByRoute.set(rid, []);
      db.stopsByRoute.get(rid).push(rs);
    }
    for (const lst of db.stopsByRoute.values()) lst.sort((a, b) => a.stop_sequence - b.stop_sequence);
    db.restrooms = restrooms.filter((r) => r.latitude != null && r.longitude != null);
    db.restroomById = new Map(db.restrooms.map((r) => [Number(r.source_record_id), r]));
    db.hours = new Map(hours.map((h) => [h.source_record_id, h]));
    db.facility = new Map(facility.map((f) => [f.source_record_id, f]));
    db.fixture = new Map(fixture.map((f) => [f.source_record_id, f]));
    db.meta = meta || {};
    db.routeCache = new Map();
    return db;
  });
  dbPromise.catch(() => { dbPromise = null; });
  return dbPromise;
}

function searchBusStops(db, keyword, limit = 30) {
  const kw = keyword.trim(), kwNs = kw.replace(/ /g, ""), digits = /^\d+$/.test(kw);
  const scored = [];
  for (const s of db.busStops) {
    const name = (s.stop_name || "").replace(/ /g, ""), ars = String(s.ars_id ?? "");
    let rank;
    if (ars === kw) rank = 0;
    else if (name === kwNs) rank = 1;
    else if (digits && ars.startsWith(kw)) rank = 2;
    else if (name.startsWith(kwNs)) rank = 3;
    else if (name.includes(kwNs)) rank = 4;
    else continue;
    scored.push([rank, s.stop_name || "", s]);
  }
  scored.sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  return scored.slice(0, limit).map((x) => formatBusStop(x[2]));
}

function getBusStop(db, stopId) {
  const s = db.stopById.get(String(stopId));
  if (!s) return null;
  const out = formatBusStop(s);
  const routes = [...(db.routesByStop.get(String(stopId)) || [])]
    .sort((a, b) => (db.routeName.get(String(a.route_id)) || "").localeCompare(db.routeName.get(String(b.route_id)) || ""));
  out.routes = routes.map((rs) => ({ route_id: String(rs.route_id), route_name: db.routeName.get(String(rs.route_id)), stop_sequence: rs.stop_sequence }));
  return out;
}

function busStopsNearby(db, lat, lng, radius = 500, limit = 20) {
  const found = [];
  for (const s of db.busStops) {
    if (Math.abs(s.latitude - lat) > 0.01 || Math.abs(s.longitude - lng) > 0.013) continue;
    const d = sphere(lat, lng, s.latitude, s.longitude);
    if (d <= radius) found.push([d, s]);
  }
  found.sort((a, b) => a[0] - b[0]);
  return found.slice(0, limit).map(([d, s]) => ({ ...formatBusStop(s), distance_m: r1(d) }));
}

const routeSummary = (db, rid) => ({ route_id: rid, route_name: db.routeName.get(rid), stop_count: (db.stopsByRoute.get(rid) || []).length });

function searchRoutes(db, keyword, limit = 30) {
  const kw = keyword.trim().toUpperCase();
  const scored = [];
  for (const [rid, name] of db.routeName) {
    const n = (name || "").toUpperCase();
    let rank;
    if (n === kw) rank = 0;
    else if (n.startsWith(kw)) rank = 1;
    else if (n.includes(kw)) rank = 2;
    else continue;
    scored.push([rank, n.length, n, rid]);
  }
  scored.sort((a, b) => a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0));
  return scored.slice(0, limit).map((x) => routeSummary(db, x[3]));
}

function routesForStops(db, stopIds) {
  const out = [];
  for (const sid of stopIds) for (const rs of db.routesByStop.get(String(sid)) || []) {
    const rid = String(rs.route_id);
    if (!out.includes(rid)) out.push(rid);
  }
  return out;
}

const getRoute = (db, rid) => (db.routeName.has(String(rid)) ? routeSummary(db, String(rid)) : null);

function routeStops(db, rid) {
  rid = String(rid);
  if (db.routeCache.has(rid)) return db.routeCache.get(rid);
  const out = [];
  for (const rs of db.stopsByRoute.get(rid) || []) {
    const s = db.stopById.get(String(rs.stop_id));
    if (s) out.push({ stop_sequence: rs.stop_sequence, ...formatBusStop(s) });
  }
  db.routeCache.set(rid, out);
  return out;
}

function nearbyRestrooms(db, stop, radius, filters) {
  const lat0 = stop.latitude, lng0 = stop.longitude;
  const dlat = radius / 111000, dlng = radius / (111000 * Math.cos(rad(lat0)));
  const cols = filters.map((k) => FILTER_COLUMNS[k]);
  const items = [];
  for (const r of db.restrooms) {
    if (Math.abs(r.latitude - lat0) > dlat || Math.abs(r.longitude - lng0) > dlng) continue;
    const d = sphere(lat0, lng0, r.latitude, r.longitude);
    if (d > radius) continue;
    const fac = db.facility.get(r.source_record_id);
    if (cols.length && (!fac || !cols.every((c) => fac[c] === true))) continue;
    items.push(formatRestroomSummary(r, db.hours.get(r.source_record_id), fac, d));
  }
  items.sort((a, b) => a.distance_m - b.distance_m);
  return items;
}

function restroomsInBounds(db, sw, ne, filters, center, limit = 300) {
  const cols = filters.map((k) => FILTER_COLUMNS[k]);
  const found = [];
  for (const r of db.restrooms) {
    if (r.latitude < sw.lat || r.latitude > ne.lat || r.longitude < sw.lng || r.longitude > ne.lng) continue;
    const fac = db.facility.get(r.source_record_id);
    if (cols.length && (!fac || !cols.every((c) => fac[c] === true))) continue;
    found.push([center ? sphere(center.lat, center.lng, r.latitude, r.longitude) : 0, r, fac]);
  }
  found.sort((a, b) => a[0] - b[0]);
  return found.slice(0, limit).map(([d, r, fac]) => formatRestroomSummary(r, db.hours.get(r.source_record_id), fac, center ? d : null));
}

function getRestroom(db, id, stop) {
  const r = db.restroomById.get(Number(id));
  if (!r) return null;
  const d = stop ? distLL(stop, r) : null;
  const rid = r.source_record_id;
  const o = formatRestroomSummary(r, db.hours.get(rid), db.facility.get(rid), d);
  o.fixture = formatFixture(db.fixture.get(rid));
  return o;
}

/* ── 추천 (recommend.py) ───────────────────────────────────── */
const BUS_SPEED_KMH = 20, BUS_DWELL_SEC = 20, BUS_ROAD_FACTOR = 1.25;
const WALK_SPEED_KMH = 4, WALK_DETOUR_FACTOR = 1.3, CIRCULAR_GAP_M = 300;
const NOTE = "버스 이동시간은 정류장 간 거리로 추정한 값이고, 도보시간은 직선거리에 우회 보정을 곱한 추정치입니다. 실시간 버스 위치·도보 경로를 반영하지 않으므로 실제 도착시간과 다를 수 있습니다.";
const NOTE_REALTIME = "버스 이동시간은 타고 있는 차량의 도착예정시간입니다(정보가 없는 정류장은 추정치). 도보시간은 직선거리에 우회 보정을 곱한 추정치라 실제와 다를 수 있습니다.";
const NOTE_BUS = "버스 이동시간은 정류장 간 거리로 추정한 값입니다.";
const NOTE_BUS_ROAD = "버스 이동시간은 정류장 간 실제 도로 거리(서울시 노선 경로)를 평균 속도로 나눈 추정치입니다.";

/* ── 버스 노선 실제 도로 경로 (backend/route_geometry.py 와 같음) ──
   scripts/fetch_route_paths.py 로 받은 data/route_paths/<노선ID>.json 을 노선별로 한 번만 받는다. */
const SNAP_MAX_M = 120;
const pathCache = new Map();
function gapM(p, s) {
  const k = Math.cos(rad(p[0]));
  return Math.hypot((p[1] - Number(s.longitude)) * 111320 * k, (p[0] - Number(s.latitude)) * 110540);
}
function loadRoutePath(routeId) {
  if (!pathCache.has(routeId)) {
    const url = `${import.meta.env.BASE_URL}data/route_paths/${routeId}.json`;
    pathCache.set(routeId, fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((d) => {
      if (!d || !Array.isArray(d.path)) return null;
      d.bySeq = new Map((d.stops || []).map(([seq, sid, idx, sect]) => [seq, [String(sid), idx, sect]]));
      return d;
    }));
  }
  return pathCache.get(routeId);
}
function routeGeometry(data, stops) {
  const ok = new Set(), idx = new Map();
  const path = data ? data.path : [];
  if (data) {
    for (const s of stops) {
      const hit = data.bySeq.get(s.stop_sequence);
      if (hit && hit[0] === String(s.stop_id)) {
        ok.add(s.stop_sequence);
        if (gapM(path[hit[1]], s) <= SNAP_MAX_M) idx.set(s.stop_sequence, hit[1]);
      }
    }
  }
  const sectOf = (seq) => (data.bySeq.get(seq) || [null, null, 0])[2];
  return {
    available: ok.size > 0,
    sectM(prev, stop) {
      const seq = stop.stop_sequence;
      if (!ok.has(seq) || !ok.has(prev.stop_sequence)) return null;
      if (prev.stop_sequence !== seq - 1 && !(stop.wrapped && seq === 2)) return null;
      const d = sectOf(seq);
      return d > 0 ? d : null;
    },
    segment(prev, stop) {
      const a = idx.get(prev.stop_sequence), b = idx.get(stop.stop_sequence);
      if (a == null || b == null) return null;
      if (!stop.wrapped && prev.stop_sequence !== stop.stop_sequence - 1) return null;
      const seg = b >= a ? path.slice(a, b + 1) : [...path.slice(a), ...path.slice(0, b + 1)];
      const want = sectOf(stop.stop_sequence);
      let len = 0;
      for (let i = 1; i < seg.length; i++) len += gapM(seg[i - 1], { latitude: seg[i][0], longitude: seg[i][1] });
      if (want && !(0.6 * want <= len && len <= 1.6 * want + 50)) return null;
      return seg;
    },
  };
}
const NOTE_BUS_REALTIME = "버스 이동시간은 타고 있는 차량의 도착예정시간입니다(정보가 없는 정류장은 추정치).";

function nowSeoul() {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23", weekday: "short",
  }).formatToParts(new Date()).map((x) => [x.type, x.value]));
  const wd = { Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6 }[p.weekday];
  return { y: p.year, mo: p.month, d: p.day, h: Number(p.hour), m: Number(p.minute), weekday: wd };
}
const minutes = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));

function openStatus(h, at, weekday) {
  if (!h || h.is_imputed) return "unknown";
  if (h.is_24h) return "open";
  if (!h.open_time || !h.close_time) return "unknown";
  let inside;
  if (h.schedule_type === SCHEDULE_WEEKDAY && weekday >= 5) inside = false;
  else {
    const start = minutes(h.open_time);
    let end = minutes(h.close_time);
    if (h.overnight) end += 1440;
    inside = (start <= at && at < end) || (start <= at + 1440 && at + 1440 < end);
  }
  if (inside) return "open";
  return h.may_be_imputed ? "uncertain" : "closed";
}

function upcomingStops(stops, fromSeq, maxStops) {
  const idx = stops.findIndex((s) => s.stop_sequence === fromSeq);
  if (idx < 0) return [null, []];
  const ahead = stops.slice(idx + 1, idx + 1 + maxStops).map((s) => ({ ...s, wrapped: false }));
  if (ahead.length < maxStops && stops.length > 2 && distLL(stops[0], stops.at(-1)) <= CIRCULAR_GAP_M) {
    for (const s of stops.slice(1, idx)) {
      if (ahead.length >= maxStops) break;
      ahead.push({ ...s, wrapped: true });
    }
  }
  return [stops[idx], ahead];
}

const stopBrief = (s) => pick(s, ["stop_sequence", "stop_id", "ars_id", "stop_name", "latitude", "longitude"]);

function recommend(db, routeId, fromSeq, { maxStops = 10, radius = 500, filters = [], at = null, includeCurrent = false, alternatives = 3, etaBySeq = null, pathData = null } = {}) {
  etaBySeq = etaBySeq || {};
  const hasEta = Object.keys(etaBySeq).length > 0;
  const route = getRoute(db, routeId);
  if (!route) throw new Error("노선을 찾을 수 없습니다.");
  const stops = routeStops(db, routeId);
  const [current, ahead] = upcomingStops(stops, fromSeq, maxStops);
  if (!current) throw new Error("이 노선에 해당 순번(stop_sequence)의 정류장이 없습니다.");

  const now = nowSeoul();
  const atMin = at ? minutes(at) : now.h * 60 + now.m;
  const weekday = now.weekday;
  const busMpm = (BUS_SPEED_KMH * 1000) / 60, walkMpm = (WALK_SPEED_KMH * 1000) / 60;
  const src = [...(includeCurrent ? [[0, current]] : []), ...ahead.map((s, i) => [i + 1, s])];

  const candidates = [];
  const geo = routeGeometry(pathData, stops);
  let rideM = 0, prev = current, roadAll = true, roadSegments = 0;
  const busPath = [[current.latitude, current.longitude]];   // 지도에 그릴 버스 길 (현재 정류장부터)
  for (const [stopsAhead, stop] of src) {
    if (stopsAhead > 0) {
      const sect = geo.sectM(prev, stop);
      if (sect != null && sect <= distLL(prev, stop) * 5 + 200) { rideM += sect; roadSegments += 1; }
      else { rideM += distLL(prev, stop) * BUS_ROAD_FACTOR; roadAll = false; }
      const seg = geo.segment(prev, stop);
      if (seg && seg.length > 1) busPath.push(...seg.slice(1)); else busPath.push([stop.latitude, stop.longitude]);
      prev = stop;
    }
    let rideMin = rideM / busMpm + (Math.max(0, stopsAhead - 1) * BUS_DWELL_SEC) / 60;
    let basis = "estimated";
    if (stopsAhead > 0 && !stop.wrapped && etaBySeq[stop.stop_sequence] != null) {
      rideMin = etaBySeq[stop.stop_sequence] / 60;
      basis = "realtime";
    }
    const options = [];
    let closed = 0;
    for (const r of nearbyRestrooms(db, stop, radius, filters)) {
      const status = openStatus(r.hours, atMin, weekday);
      if (status === "closed") { closed += 1; continue; }
      const walkM = r.distance_m * WALK_DETOUR_FACTOR, walkMin = walkM / walkMpm;
      options.push({ ...r, open_status: status, walk_m: Math.round(walkM), walk_min: r1(walkMin), walk_basis: "estimated", total_min: r1(rideMin + walkMin) });
    }
    options.sort((a, b) => a.walk_min - b.walk_min);
    candidates.push({
      stop: stopBrief(stop), stops_ahead: stopsAhead, wrapped: !!stop.wrapped,
      ride_m: Math.round(rideM), ride_min: r1(rideMin), ride_basis: basis,
      ride_dist_basis: stopsAhead === 0 ? "none" : roadAll ? "road" : "estimated",
      path_idx: busPath.length - 1,
      restroom_count: options.length, closed_count: closed,
      restroom: options[0] || null,
      restroom_confirmed: options.find((o) => o.open_status === "open") || null,
      alternatives: options.slice(1, 1 + alternatives),
      total_min: options[0] ? options[0].total_min : null,
    });
  }
  const result = {
    route, current_stop: stopBrief(current),
    query: { radius_m: radius, max_stops: maxStops, filters, include_current: includeCurrent, weekday },
    assumptions: {
      time_basis: hasEta ? "realtime" : "estimated",
      realtime_stop_count: candidates.filter((c) => c.ride_basis === "realtime").length,
      bus_speed_kmh: BUS_SPEED_KMH, bus_dwell_sec: BUS_DWELL_SEC, bus_road_factor: BUS_ROAD_FACTOR,
      bus_road_segments: roadSegments,
      walk_speed_kmh: WALK_SPEED_KMH, walk_detour_factor: WALK_DETOUR_FACTOR,
      walk_route_provider: null, walk_routed_count: 0,
      note: hasEta ? NOTE_REALTIME : roadSegments ? `${NOTE_BUS_ROAD} ${NOTE.slice(NOTE.indexOf("도보시간"))}` : NOTE,
    },
    candidates, distance_note: DISTANCE_NOTE,
    bus_path: busPath, bus_path_basis: geo.available ? "road" : "straight",
  };
  pickBest(result);
  return result;
}

/* 가장 빠른 정류장 고르기 (도보 경로로 시간이 바뀐 뒤 다시 부른다) */
function pickBest(result) {
  const { candidates } = result;
  const best = (key) => {
    let bi = null;
    candidates.forEach((c, i) => {
      if (!c[key]) return;
      const b = bi == null ? null : candidates[bi];
      if (b == null || c[key].total_min < b[key].total_min || (c[key].total_min === b[key].total_min && c.stops_ahead < b.stops_ahead)) bi = i;
    });
    return bi;
  };
  const bestI = best("restroom"), bestConfI = best("restroom_confirmed");
  candidates.forEach((c, i) => { c.is_best = i === bestI; });
  const next = candidates.find((c) => c.stops_ahead === 1);
  result.best_index = bestI;
  result.best_confirmed_index = bestConfI;
  result.saving_vs_next_stop_min = bestI != null && next && next.total_min != null ? r1(next.total_min - candidates[bestI].total_min) : null;
}

/* ── 실제 도보 경로 (walk_route.py + recommend._apply_walk_routes) ──
 * T map 보행자 경로 API를 브라우저에서 직접 부른다. 키는 web/.env 의 VITE_TMAP_APP_KEY (빌드에 포함됨).
 * 키가 없거나 실패하면 직선거리 추정치를 그대로 쓴다. */
const TMAP_KEY = (import.meta.env?.VITE_TMAP_APP_KEY || "").trim();
const TMAP_URL = "https://apis.openapi.sk.com/tmap/routes/pedestrian?version=1&format=json";
const ROUTE_TOP_STOPS = 4, ROUTE_PER_STOP = 2, ROUTE_TIMEOUT_MS = 4000, ROUTE_CACHE_MAX = 500;
const NOTE_WALK_ROUTE = "도보시간은 유력 후보만 T map 실제 보행자 경로로 계산했고, 나머지는 직선거리에 우회 보정을 곱한 추정치입니다.";
const routeCache = new Map();

function parseTmap(data) {
  const feats = data?.features || [];
  if (!feats.length) return null;
  const p = feats[0].properties || {};
  if (p.totalDistance == null || p.totalTime == null) return null;
  const path = [];
  for (const f of feats) {
    if (f.geometry?.type !== "LineString") continue;
    for (const [lng, lat] of f.geometry.coordinates) {
      const last = path.at(-1);
      if (!last || last[0] !== lat || last[1] !== lng) path.push([lat, lng]);
    }
  }
  return { distance_m: Number(p.totalDistance), duration_s: Number(p.totalTime), path };
}

async function walkRoute(a, b) {
  const key = [a.latitude, a.longitude, b.latitude, b.longitude].map((v) => Number(v).toFixed(5)).join(",");
  if (routeCache.has(key)) return routeCache.get(key);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ROUTE_TIMEOUT_MS);
  try {
    const res = await fetch(TMAP_URL, {
      method: "POST", signal: ctrl.signal,
      headers: { appKey: TMAP_KEY, "Content-Type": "application/json" },
      body: JSON.stringify({ startX: Number(a.longitude), startY: Number(a.latitude), endX: Number(b.longitude), endY: Number(b.latitude),
        startName: "start", endName: "end", reqCoordType: "WGS84GEO", resCoordType: "WGS84GEO" }),
    });
    if (!res.ok) return null;
    const out = parseTmap(await res.json());
    if (out) {
      if (routeCache.size >= ROUTE_CACHE_MAX) routeCache.delete(routeCache.keys().next().value);
      routeCache.set(key, out);
    }
    return out;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function applyWalkRoutes(result) {
  if (!TMAP_KEY) return result;
  const ranked = result.candidates.filter((c) => c.restroom)
    .sort((x, y) => x.restroom.total_min - y.restroom.total_min || x.stops_ahead - y.stops_ahead)
    .slice(0, ROUTE_TOP_STOPS);
  const targets = ranked.flatMap((c) => [c.restroom, ...c.alternatives].slice(0, ROUTE_PER_STOP).map((o) => [c, o]));
  const routes = await Promise.all(targets.map(([c, o]) => walkRoute(c.stop, o)));
  let routed = 0;
  targets.forEach(([c, o], i) => {
    const r = routes[i];
    if (!r) return;
    const walkMin = r.duration_s / 60;
    Object.assign(o, { walk_m: Math.round(r.distance_m), walk_min: r1(walkMin), walk_basis: "route", walk_path: r.path,
      total_min: r1(c.ride_min + walkMin) });
    routed += 1;
  });
  if (!routed) return result;
  for (const c of ranked) {
    const all = [c.restroom, ...c.alternatives].sort((x, y) => x.walk_min - y.walk_min);
    c.restroom = all[0];
    c.alternatives = all.slice(1);
    c.restroom_confirmed = all.find((o) => o.open_status === "open") || c.restroom_confirmed;
    c.total_min = c.restroom.total_min;
  }
  pickBest(result);
  const a = result.assumptions;
  a.walk_route_provider = "tmap";
  a.walk_routed_count = routed;
  a.note = `${a.time_basis === "realtime" ? NOTE_BUS_REALTIME : a.bus_road_segments ? NOTE_BUS_ROAD : NOTE_BUS} ${NOTE_WALK_ROUTE} 실제 도착시간과 다를 수 있습니다.`;
  return result;
}

/* ── 버스·방향 추측 (trip_guess.py) ─────────────────────────── */
const NEAR_STOP_M = 300, ON_ROUTE_M = 150, BACK_WINDOW = 25, BACK_TOLERANCE_M = 30, MOVING_M = 40, MAX_CANDIDATES = 6;

function toXY(lat0, lng0) {
  const kx = 111320 * Math.cos(rad(lat0)), ky = 110540;
  return (p) => [(p.lng - lng0) * kx, (p.lat - lat0) * ky];
}
const llp = (s) => ({ lat: s.latitude, lng: s.longitude });
function seg(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy;
  const t = L2 === 0 ? 0 : Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2));
  return [Math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy)), t];
}

function locateOnRoute(db, routeId, lat, lng, hintSeq = null, win = 3) {
  const stops = routeStops(db, routeId);
  if (stops.length < 2) return null;
  const f = toXY(lat, lng), sxy = stops.map((s) => f(llp(s)));
  let lo = 0, hi = stops.length - 2;
  if (hintSeq != null) {
    const idx = stops.findIndex((s) => s.stop_sequence === hintSeq);
    if (idx >= 0) { lo = Math.max(0, idx - win); hi = Math.min(stops.length - 2, idx + win); }
  }
  let best = null;
  for (let j = lo; j <= hi; j++) {
    const d = r1(seg([0, 0], sxy[j], sxy[j + 1])[0]);
    if (!best || d < best.d || (d === best.d && j > best.j)) best = { d, j };   // 경계면 뒤 구간
  }
  if (!best) return null;
  return { from_seq: stops[best.j].stop_sequence, current_stop: stopBrief(stops[best.j]), next_stop: stopBrief(stops[best.j + 1]), distance_m: best.d };
}

function guess(db, points) {
  const last = points.at(-1), f = toXY(last.lat, last.lng), pts = points.map(f);
  let moved = 0;
  for (let i = 0; i < pts.length - 1; i++) moved += Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]);
  const near = busStopsNearby(db, last.lat, last.lng, NEAR_STOP_M, 40);
  const routeIds = routesForStops(db, near.map((s) => s.stop_id));

  let candidates = [];
  for (const rid of routeIds) {
    const stops = routeStops(db, rid);
    if (stops.length < 2) continue;
    const sxy = stops.map((s) => f(llp(s)));
    const seglen = sxy.slice(0, -1).map((a, i) => Math.hypot(sxy[i + 1][0] - a[0], sxy[i + 1][1] - a[1]));
    const cum = [0];
    for (const L of seglen) cum.push(cum.at(-1) + L);
    const legs = [];
    for (let j = 0; j < stops.length - 1; j++) {
      const [d, t] = seg(pts.at(-1), sxy[j], sxy[j + 1]);
      if (d > ON_ROUTE_M) continue;
      const prog = cum[j] + t * seglen[j];
      const dists = [d];
      let penalty = 0, prev = prog;
      for (let pi = pts.length - 2; pi >= 0; pi--) {
        let bd = null, bp = null;
        for (let k = Math.max(0, j - BACK_WINDOW); k <= j; k++) {
          const [dk, tk] = seg(pts[pi], sxy[k], sxy[k + 1]);
          if (bd == null || dk < bd) { bd = dk; bp = cum[k] + tk * seglen[k]; }
        }
        dists.push(bd);
        if (bp > prev + BACK_TOLERANCE_M) penalty += bp - prev;
        prev = Math.min(prev, bp);
      }
      legs.push({ score: dists.reduce((a, b) => a + b, 0) / dists.length + 0.5 * penalty, dist: d, j });
    }
    if (!legs.length) continue;
    legs.sort((a, b) => a.score - b.score);
    const best = legs[0];
    const alt = legs.slice(1).find((lg) => Math.abs(lg.j - best.j) > 3) || null;
    const leg = (lg) => ({ from_seq: stops[lg.j].stop_sequence, current_stop: stopBrief(stops[lg.j]), next_stop: stopBrief(stops[lg.j + 1]), distance_m: r1(lg.dist), score: r1(lg.score) });
    candidates.push({ route: getRoute(db, rid), ...leg(best), alt: alt && (moved < MOVING_M || alt.score - best.score < 25) ? leg(alt) : null });
  }
  candidates.sort((a, b) => a.score - b.score || (a.route.route_name || "").length - (b.route.route_name || "").length);
  candidates = candidates.slice(0, MAX_CANDIDATES);
  let confidence;
  if (!candidates.length) confidence = "none";
  else if (moved < MOVING_M) confidence = "low";
  else if (candidates.length === 1 || candidates[1].score - candidates[0].score > 30) confidence = "high";
  else confidence = "medium";
  return {
    moved_m: r1(moved), point_count: points.length, confidence,
    message: {
      none: "근처에 버스 노선이 없습니다. 버스 정류장 300m 이내에서 다시 시도해 주세요.",
      low: "아직 이동 거리가 짧아 방향이 불확실해요. 버스가 움직이면 자동으로 더 정확해져요.",
      medium: "같은 길을 지나는 노선이 여러 개예요. 타고 있는 버스를 한 번 눌러 확인해 주세요.",
      high: "타고 있는 버스를 찾았어요.",
    }[confidence],
    candidates,
  };
}

/* ── 시연용 가상 차량 + 차량 매칭 (FakeProvider, realtime_match.py) ── */
const RIDER_VEH = "999241001";
let rider = null;

function seeded(seed) {
  let s = seed >>> 0 || 1;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32);
}
const strHash = (str) => [...str].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

function fakePositions(db, rid) {
  const stops = routeStops(db, rid);
  if (stops.length < 2) return [];
  const rnd = seeded(strHash(rid + Math.floor(Date.now() / 60000)));
  const out = [];
  const step = Math.max(1, Math.floor(stops.length / 6));
  for (let i = 0, n = 0; i < stops.length - 1; i += step, n++) {
    const s = stops[i];
    out.push({ route_id: rid, veh_id: `9${rid.slice(-4)}${String(n).padStart(2, "0")}`,
      plain_no: `서울7${Math.floor(rnd() * 10)}사${1000 + Math.floor(rnd() * 9000)}`,
      lat: s.latitude + (rnd() - 0.5) * 0.004, lng: s.longitude + (rnd() - 0.5) * 0.004, sect_ord: s.stop_sequence, t: Date.now() / 1000 });
  }
  if (rider && rider.route_id === rid) {
    out.push({ route_id: rid, veh_id: RIDER_VEH, plain_no: "서울74사2410",
      lat: rider.lat + (Math.random() - 0.5) * 0.0004, lng: rider.lng + (Math.random() - 0.5) * 0.0004, sect_ord: rider.sect_ord, t: rider.t });
  }
  return out;
}

function fakeArrivals(db, rid) {
  if (!rider || rider.route_id !== rid) return {};
  const out = {};
  let secs = 0, prev = { latitude: rider.lat, longitude: rider.lng };
  for (const s of routeStops(db, rid)) {
    if (s.stop_sequence <= (rider.sect_ord || 0)) continue;
    secs += (distLL(prev, s) * 1.3) / ((17 * 1000) / 3600) + 25;
    prev = s;
    out[s.stop_sequence] = [[RIDER_VEH, Math.round(secs)]];
    if (Object.keys(out).length > 30) break;
  }
  return out;
}

const BASE_TOL_M = 60, BUS_MAX_MPS = 12, CONFIRM_STREAK = 2, MAX_ROUTES = 3;
const sessions = new Map();
const dPts = (a, b) => sphere(a.lat, a.lng, b.lat, b.lng);

function userAt(points, t) {
  const pts = points.filter((p) => p.t);
  if (!pts.length || t == null) return [points.at(-1), 0];
  if (t <= pts[0].t) return [pts[0], pts[0].t - t];
  if (t >= pts.at(-1).t) return [pts.at(-1), t - pts.at(-1).t];
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1];
    if (a.t <= t && t <= b.t) {
      const k = b.t === a.t ? 0 : (t - a.t) / (b.t - a.t);
      return [{ lat: a.lat + (b.lat - a.lat) * k, lng: a.lng + (b.lng - a.lng) * k }, 0];
    }
  }
  return [pts.at(-1), 0];
}

function match(db, sessionId, points, routeIds) {
  const sess = sessions.get(sessionId) || { veh: new Map() };
  sessions.set(sessionId, sess);
  routeIds = [...new Set(routeIds)].slice(0, MAX_ROUTES);
  const seen = [];
  for (const rid of routeIds) for (const v of fakePositions(db, rid)) {
    const [me, gap] = userAt(points, v.t);
    const d = dPts(me, v), tol = BASE_TOL_M + BUS_MAX_MPS * gap;
    const rec = sess.veh.get(v.veh_id) || { streak: 0 };
    rec.streak = d <= tol ? rec.streak + 1 : 0;
    Object.assign(rec, { vehicle: v, distance_m: r1(d) });
    sess.veh.set(v.veh_id, rec);
    seen.push(v.veh_id);
  }
  for (const [vid, rec] of sess.veh) if (!seen.includes(vid)) rec.streak = 0;
  const near = [...sess.veh.entries()].filter(([vid, r]) => seen.includes(vid) && r.streak > 0).map(([, r]) => r)
    .sort((a, b) => b.streak - a.streak || a.distance_m - b.distance_m);
  const strong = near.filter((r) => r.streak >= CONFIRM_STREAK);
  const info = (rec) => {
    const v = rec.vehicle;
    return { route: getRoute(db, v.route_id), veh_id: v.veh_id, plain_no: v.plain_no, lat: v.lat, lng: v.lng,
      sect_ord: v.sect_ord, distance_m: rec.distance_m, streak: rec.streak, ...(locateOnRoute(db, v.route_id, v.lat, v.lng, v.sect_ord) || {}) };
  };
  let status, matched = null;
  if (strong.length === 1) { status = "confirmed"; matched = info(strong[0]); }
  else if (strong.length > 1) { status = "ambiguous"; matched = info(strong[0]); }
  else if (near.length) { status = "checking"; matched = info(near[0]); }
  else status = "no_match";
  return {
    available: true, provider: "demo", status,
    message: {
      confirmed: "실시간 버스 위치와 내 위치가 계속 일치해요. 타고 있는 버스를 확인했어요.",
      ambiguous: "버스 두 대가 나란히 달리고 있어요. 조금 더 지나면 구분돼요.",
      checking: "실시간 버스와 내 위치를 맞춰 보는 중이에요…",
      no_match: "아직 내 위치와 겹치는 운행 차량이 없어요.",
    }[status],
    matched, others: status === "ambiguous" ? strong.slice(1, 3).map(info) : [],
    routes_checked: routeIds, vehicles_checked: seen.length,
  };
}

/* ── Flask API와 같은 모양의 함수들 ─────────────────────────── */
const need = (v, msg) => { if (!v) throw new Error(msg); return v; };

export const Api = {
  info: async () => {
    const db = await loadDb();
    return { data_source: "static", source_file: db.meta.source_file, converted_at: db.meta.converted_at,
      bus_stop_count: db.busStops.length, restroom_count: db.restrooms.length, realtime_bus_api: false, walk_route_api: !!TMAP_KEY };
  },

  guessTrip: async (points, { session, demoRouteId } = {}) => {
    const db = await loadDb();
    const pts = points.slice(-20).map((p) => ({ lat: Number(p.lat), lng: Number(p.lng), t: p.t ? Number(p.t) : null }));
    need(pts.length, "위치(points)가 필요합니다.");
    const result = guess(db, pts);
    if (demoRouteId) {
      const last = pts.at(-1);
      const loc = locateOnRoute(db, demoRouteId, last.lat, last.lng);
      if (loc) rider = { route_id: String(demoRouteId), lat: last.lat, lng: last.lng, sect_ord: loc.from_seq, t: last.t };
      result.realtime = match(db, session || "anon", pts, result.candidates.map((c) => c.route.route_id));
    } else {
      result.realtime = { available: false, message: "웹 시연판은 위치 추측만 사용합니다. (실시간 버스 API는 서버 버전에서 동작)" };
    }
    return result;
  },

  searchRoutes: async (keyword) => {
    const db = await loadDb();
    const items = searchRoutes(db, need(keyword?.trim(), "keyword(노선 번호)를 입력하세요."));
    return { keyword, count: items.length, items };
  },

  routeStops: async (routeId) => {
    const db = await loadDb();
    const route = need(getRoute(db, routeId), "노선을 찾을 수 없습니다.");
    const items = routeStops(db, routeId);
    return { route, count: items.length, items };
  },

  recommendation: async (routeId, { fromSeq, maxStops = 10, radius = 500, filters = [], includeCurrent, at, vehId, demo }) => {
    const db = await loadDb();
    let etaBySeq = null;
    if (vehId && demo) {
      etaBySeq = {};
      for (const [seq, lst] of Object.entries(fakeArrivals(db, String(routeId)))) {
        for (const [vid, secs] of lst) if (vid === vehId && secs) etaBySeq[seq] = secs;
      }
    }
    const pathData = await loadRoutePath(String(routeId));
    return applyWalkRoutes(recommend(db, String(routeId), Number(fromSeq), {
      maxStops: Math.max(1, Math.min(30, Number(maxStops) || 10)),
      radius: Math.max(100, Math.min(2000, Number(radius) || 500)),
      filters: parseFilters(filters), at: at || null, includeCurrent: !!includeCurrent, etaBySeq, pathData,
    }));
  },

  searchBusStops: async (keyword) => {
    const db = await loadDb();
    const items = searchBusStops(db, need(keyword?.trim(), "keyword를 입력하세요."));
    return { keyword, count: items.length, items };
  },

  busStopsNearby: async (lat, lng, radius = 500) => {
    const db = await loadDb();
    const r = Math.max(50, Math.min(2000, radius));
    const items = busStopsNearby(db, Number(lat), Number(lng), r);
    return { radius_m: r, count: items.length, items };
  },

  getBusStop: async (stopId) => need(getBusStop(await loadDb(), stopId), "정류장을 찾을 수 없습니다."),

  nearbyRestrooms: async (stopId, radius, filters) => {
    const db = await loadDb();
    const stop = need(getBusStop(db, stopId), "정류장을 찾을 수 없습니다.");
    const r = Math.max(100, Math.min(2000, Number(radius) || 500));
    const f = parseFilters(filters);
    const items = nearbyRestrooms(db, stop, r, f);
    return { stop, radius_m: r, filters: f, distance_type: "straight_line_sphere", distance_note: DISTANCE_NOTE, count: items.length, items };
  },

  restroomsInBounds: async ({ sw, ne }, { center, filters = [] } = {}) => {
    const db = await loadDb();
    if (ne.lat - sw.lat > 0.2 || ne.lng - sw.lng > 0.25) throw new Error("영역이 너무 넓어요. 지도를 더 확대해 주세요.");
    const f = parseFilters(filters);
    const items = restroomsInBounds(db, sw, ne, f, center?.lat != null ? center : null);
    return { count: items.length, limit: 300, filters: f, distance_note: DISTANCE_NOTE, items };
  },

  getRestroom: async (id, stopId) => {
    const db = await loadDb();
    const stop = stopId ? getBusStop(db, stopId) : null;
    const d = need(getRestroom(db, id, stop), "화장실을 찾을 수 없습니다.");
    if (stop) d.distance_note = DISTANCE_NOTE;
    return d;
  },
};
