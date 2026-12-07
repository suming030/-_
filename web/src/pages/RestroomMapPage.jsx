/* 주변 화장실 지도 — 정류장 검색 없이, 지도를 움직이면 보이는 영역의 화장실이 바로 뜬다.
 * 일정 이상 확대했을 때만 불러온다 (서울 전체 3,800여 곳을 한꺼번에 그리지 않기 위해). */
import { useEffect, useRef, useState } from "react";
import { Api } from "../api.js";
import { useOverlays, htmlMarker, latLng } from "../lib/kakao.js";
import { getCurrentPosition } from "../lib/geo.js";
import { fmtDist, facilityTags } from "../lib/format.js";
import { FilterChips } from "../components/Controls.jsx";
import RestroomDetail from "../components/RestroomDetail.jsx";
import Icon, { POOP_SRC as POOP, poopPinHtml } from "../components/Icon.jsx";

const SHOW_LEVEL = 5;          // 카카오맵 레벨 5 이하(골목이 보일 만큼)로 확대했을 때만 표시

export default function RestroomMapPage({ map }) {
  const [myPos, setMyPos] = useState(null);
  const [locMsg, setLocMsg] = useState("");
  const [filters, setFilters] = useState([]);
  const [data, setData] = useState(null);       // {items} | null(확대 필요)
  const [error, setError] = useState("");
  const [active, setActive] = useState(null);
  const [detailId, setDetailId] = useState(null);
  const reqId = useRef(0);
  const filtersRef = useRef(filters);
  const myPosRef = useRef(myPos);
  filtersRef.current = filters;
  myPosRef.current = myPos;

  async function locate() {
    setLocMsg("내 위치 확인 중…");
    try {
      const p = await getCurrentPosition();
      setMyPos(p);
      setLocMsg("");
      if (map) {
        map.setLevel(4);
        map.setCenter(latLng(p));
      }
    } catch (e) {
      setLocMsg(e.message);
    }
  }

  // 처음 열면 내 위치로 이동 (실패하면 지금 보던 곳에서 확대만)
  useEffect(() => {
    if (!map) return;
    map.setLevel(4);   // 걸어서 갈 만한 범위가 보이게
    locate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map]);

  // 지도가 멈출 때마다 보이는 영역의 화장실 불러오기
  useEffect(() => {
    if (!map || !window.kakao) return undefined;
    const load = async () => {
      if (map.getLevel() > SHOW_LEVEL) {
        setData(null);
        return;
      }
      const b = map.getBounds();
      const sw = b.getSouthWest(), ne = b.getNorthEast(), c = map.getCenter();
      const me = myPosRef.current;
      const id = ++reqId.current;
      try {
        const d = await Api.restroomsInBounds(
          { sw: { lat: sw.getLat(), lng: sw.getLng() }, ne: { lat: ne.getLat(), lng: ne.getLng() } },
          { center: me || { lat: c.getLat(), lng: c.getLng() }, filters: filtersRef.current },
        );
        if (id === reqId.current) {
          setData({ ...d, from: me ? "me" : "center" });
          setError("");
        }
      } catch (e) {
        if (id === reqId.current) setError(e.message);
      }
    };
    const ev = window.kakao.maps.event;
    ev.addListener(map, "idle", load);
    load();
    return () => ev.removeListener(map, "idle", load);
  }, [map, filters, myPos]);

  useOverlays(map, () => [
    myPos && htmlMarker(myPos, { className: "mk-me", yAnchor: 0.5, title: "내 위치", z: 20 }),
    ...(data?.items || []).map((r) => htmlMarker(r, {
      className: `mk-poop ${r.source_record_id === active ? "on" : ""}`,
      html: poopPinHtml(),
      title: r.restroom_name,
      z: r.source_record_id === active ? 10 : 2,
      onClick: () => { setActive(r.source_record_id); setDetailId(r.source_record_id); },
    })),
  ], [data, active, myPos]);

  const items = data?.items || [];
  return (
    <div className="page map-page">
      <div className="map-head">
        <div>
          <p className="map-count">
            {data == null ? "지도를 더 확대하면 화장실이 보여요" : `지도 안 ${items.length}${items.length >= (data.limit || 300) ? "+" : ""}곳`}
          </p>
        </div>
        <button type="button" className="btn sub icon" onClick={locate}><Icon name="locate" size={18} />내 위치</button>
      </div>
      {locMsg && <p className="hint">{locMsg}</p>}
      {error && <p className="error">{error}</p>}
      <FilterChips value={filters} onChange={setFilters} />

      {items.length > 0 && (
        <ol className="restroom-list">
          {items.slice(0, 30).map((r) => (
            <li key={r.source_record_id}>
              <button type="button" className={r.source_record_id === active ? "active" : ""}
                      onClick={() => {
                        setActive(r.source_record_id);
                        map?.panTo(latLng(r));
                        setDetailId(r.source_record_id);
                      }}>
                <img className="poop-ico" src={POOP} alt="" />
                <span className="grow">
                  <span className="row-between">
                    <b className="ellipsis">{r.restroom_name}</b>
                    <span className="dist">{fmtDist(r.distance_m)}</span>
                  </span>
                  <span className="muted small block">
                    {r.hours?.label ?? "운영시간 정보 없음"}{facilityTags(r.facility).map((t) => ` · ${t}`).join("")}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
      {data && items.length === 0 && <p className="empty">이 영역에는 {filters.length ? "조건에 맞는 " : ""}화장실이 없어요. 지도를 옮겨 보세요.</p>}
      {items.length > 0 && (
        <p className="fine">거리는 {data.from === "me" ? "내 위치" : "지도 가운데"}에서 잰 직선거리로, 실제 걷는 거리와 달라요.</p>
      )}

      {detailId && <RestroomDetail restroomId={detailId} onClose={() => setDetailId(null)} />}
    </div>
  );
}
