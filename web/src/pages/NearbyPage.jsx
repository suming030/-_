/* 보조 기능: 정류장(검색/내 위치) 선택 -> 반경 내 화장실 거리순 + 시설 필터 */
import { useEffect, useState } from "react";
import { Api } from "../api.js";
import { useOverlays, htmlMarker, latLng, fitTo, esc } from "../lib/kakao.js";
import { getCurrentPosition } from "../lib/geo.js";
import { fmtDist, fmtRadius, hoursShort, facilityTags, FILTERS } from "../lib/format.js";
import { RadiusPicker, FilterChips, Field } from "../components/Controls.jsx";
import RestroomDetail from "../components/RestroomDetail.jsx";
import Icon from "../components/Icon.jsx";

export default function NearbyPage({ map }) {
  const [kw, setKw] = useState("");
  const [stopResults, setStopResults] = useState(null);
  const [myPos, setMyPos] = useState(null);
  const [msg, setMsg] = useState("");
  const [stop, setStop] = useState(null);
  const [radius, setRadius] = useState(500);
  const [filters, setFilters] = useState([]);
  const [data, setData] = useState(null);
  const [detailId, setDetailId] = useState(null);
  const [activeId, setActiveId] = useState(null);

  async function onSearch(e) {
    e.preventDefault();
    if (!kw.trim()) return;
    setMsg("");
    try {
      const d = await Api.searchBusStops(kw.trim());
      setStopResults({ title: `'${kw.trim()}' 검색 결과`, items: d.items });
    } catch (err) {
      setMsg(err.message);
    }
  }

  async function onMyLocation() {
    setMsg("현재 위치 확인 중…");
    try {
      const pos = await getCurrentPosition();
      setMyPos(pos);
      const d = await Api.busStopsNearby(pos.lat, pos.lng, 500);
      setStopResults({ title: "내 위치에서 가까운 정류장 (500m 이내)", items: d.items });
      setMsg(d.items.length ? "" : "500m 안에 정류장이 없습니다.");
      if (map) {
        map.setCenter(latLng(pos));
        map.setLevel(4);
      }
    } catch (err) {
      setMsg(err.message);
    }
  }

  async function selectStop(stopId) {
    try {
      setStop(await Api.getBusStop(stopId));
      setStopResults(null);
    } catch (err) {
      setMsg(err.message);
    }
  }

  useEffect(() => {
    if (!stop) return;
    let alive = true;
    setData(null);
    Api.nearbyRestrooms(stop.stop_id, radius, filters)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setMsg(e.message));
    return () => {
      alive = false;
    };
  }, [stop, radius, filters]);

  // 지도: 내 위치, 검색된 정류장, 선택 정류장 + 반경 원 + 화장실
  useOverlays(map, () => {
    const items = [];
    if (myPos) items.push(htmlMarker(myPos, { className: "mk-me", yAnchor: 0.5, title: "내 위치", z: 10 }));
    (stopResults?.items || []).forEach((s) =>
      items.push(htmlMarker(s, { className: "mk-label", html: `<span>${esc(s.stop_name)}</span>`, title: `${s.stop_name} (${s.ars_id ?? "-"})`, onClick: () => selectStop(s.stop_id), z: 4 })),
    );
    if (stop) {
      items.push(htmlMarker(stop, { className: "mk-label strong", html: `<span>${esc(stop.stop_name)}</span>`, z: 6 }));
      items.push(new window.kakao.maps.Circle({
        center: latLng(stop), radius, strokeWeight: 2, strokeColor: "#1F5EFF", strokeOpacity: 0.8,
        strokeStyle: "dash", fillColor: "#1F5EFF", fillOpacity: 0.06,
      }));
      (data?.items || []).forEach((r, i) =>
        items.push(htmlMarker(r, {
          className: `mk-wc ${r.source_record_id === activeId ? "best" : ""}`,
          html: String(i + 1),
          title: `${r.restroom_name} · ${fmtDist(r.distance_m)}`,
          z: r.source_record_id === activeId ? 9 : 3,
          onClick: () => { setActiveId(r.source_record_id); setDetailId(r.source_record_id); },
        })),
      );
    }
    return items;
  }, [myPos, stopResults, stop, radius, data, activeId]);

  useEffect(() => {
    if (!map) return;
    if (stop) {
      const c = new window.kakao.maps.Circle({ center: latLng(stop), radius });
      map.setBounds(c.getBounds(), 20, 20, 20, 20);
    } else if (stopResults?.items?.length) {
      fitTo(map, myPos ? [myPos, ...stopResults.items] : stopResults.items, 40);
    }
  }, [map, stop, radius, stopResults, myPos]);

  const filterLabel = filters.map((k) => FILTERS.find((f) => f.key === k)?.label).join(", ");

  return (
    <div className="page">
      <section className="step">
        <form className="row" onSubmit={onSearch}>
          <input className="input" type="search" placeholder="정류장명 또는 ARS 번호 (예: 강남역, 22167)" value={kw} onChange={(e) => setKw(e.target.value)} aria-label="정류장 검색" />
          <button className="btn" type="submit">검색</button>
        </form>
        <button type="button" className="btn sub full icon" onClick={onMyLocation}><Icon name="locate" size={18} />내 위치 주변 정류장</button>
        {msg && <p className="hint">{msg}</p>}
        {stopResults && (
          <>
            <p className="sub-label">{stopResults.title}</p>
            <ul className="pick-list">
              {stopResults.items.length === 0 && <li className="muted pad">결과가 없습니다.</li>}
              {stopResults.items.map((s) => (
                <li key={s.stop_id}>
                  <button type="button" onClick={() => selectStop(s.stop_id)}>
                    <span className="grow">{s.stop_name}</span>
                    <span className="muted small">{s.distance_m != null ? fmtDist(s.distance_m) + " · " : ""}{s.ars_id ?? "-"}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      {stop && (
        <section className="step">
          <div className="picked">
            <span className="stop-dot" />
            <div className="grow">
              <b>{stop.stop_name}</b>
              <div className="muted small">ARS {stop.ars_id ?? "-"} · 경유 노선 {stop.routes?.length ?? 0}개</div>
            </div>
          </div>
          {stop.routes?.length > 0 && (
            <div className="route-chips">{stop.routes.map((r) => <span key={r.route_id + r.stop_sequence} className="route-chip">{r.route_name}</span>)}</div>
          )}
          <Field label="반경"><RadiusPicker value={radius} onChange={setRadius} /></Field>
          <Field label="편의시설"><FilterChips value={filters} onChange={setFilters} /></Field>
        </section>
      )}

      {stop && data && (
        <section className="step">
          <p className="result-summary">
            반경 <b>{fmtRadius(data.radius_m)}</b> 안 화장실 <b>{data.count}곳</b>
            {filterLabel && <span className="muted"> ({filterLabel} 있음)</span>}
          </p>
          <p className="note">거리는 정류장 기준 직선거리(지구 곡률 반영)이며 실제 도보거리와 다릅니다.</p>
          {data.items.length === 0 && <p className="empty">조건에 맞는 화장실이 없습니다. 반경을 넓히거나 필터를 해제해 보세요.</p>}
          <ol className="restroom-list">
            {data.items.map((r, i) => (
              <li key={r.source_record_id}>
                <button type="button" className={r.source_record_id === activeId ? "active" : ""}
                        onMouseEnter={() => setActiveId(r.source_record_id)}
                        onClick={() => { setActiveId(r.source_record_id); setDetailId(r.source_record_id); }}>
                  <span className="num">{i + 1}</span>
                  <span className="grow">
                    <span className="row-between"><b className="ellipsis">{r.restroom_name}</b><span className="dist">{fmtDist(r.distance_m)}</span></span>
                    <span className="muted small block">{hoursShort(r.hours)} · {r.access_type ?? ""}</span>
                    <span className="tags">
                      {facilityTags(r.facility).length
                        ? facilityTags(r.facility).map((t) => <span key={t} className="tag">{t}</span>)
                        : <span className="muted small">편의시설 확인된 항목 없음</span>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </section>
      )}

      {detailId && (
        <RestroomDetail restroomId={detailId} stopId={stop?.stop_id} stopName={stop?.stop_name} onClose={() => setDetailId(null)} />
      )}
    </div>
  );
}
