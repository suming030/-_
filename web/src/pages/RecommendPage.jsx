/* 핵심 기능: 버스 노선 선택 -> 현재 정류장 선택 -> 앞으로 지나갈 정류장 비교 -> 최적 하차 정류장·화장실 추천 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Api } from "../api.js";
import { useOverlays, htmlMarker, line, fitTo } from "../lib/kakao.js";
import { Result, useResultMapLayers } from "../components/RecommendResult.jsx";
import { getCurrentPosition, distanceM } from "../lib/geo.js";
import { fmtDist } from "../lib/format.js";
import { RadiusPicker, FilterChips, Field, Segmented } from "../components/Controls.jsx";
import RestroomDetail from "../components/RestroomDetail.jsx";
import Icon from "../components/Icon.jsx";

export default function RecommendPage({ map }) {
  const [route, setRoute] = useState(null);
  const [stops, setStops] = useState([]);
  const [fromSeq, setFromSeq] = useState(null);
  const [opts, setOpts] = useState({ radius: 500, maxStops: 10, filters: [], includeCurrent: false, at: "" });
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);

  const currentStop = stops.find((s) => s.stop_sequence === fromSeq) || null;

  // 노선 선택 -> 경유 정류장 불러오기
  useEffect(() => {
    if (!route) return;
    let alive = true;
    setStops([]);
    setFromSeq(null);
    setResult(null);
    Api.routeStops(route.route_id)
      .then((d) => alive && setStops(d.items))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [route]);

  // 현재 정류장·조건이 바뀌면 추천 다시 계산
  useEffect(() => {
    if (!route || fromSeq == null) return;
    let alive = true;
    setLoading(true);
    setError("");
    Api.recommendation(route.route_id, { fromSeq, ...opts })
      .then((d) => {
        if (!alive) return;
        setResult(d);
        setSelected(d.best_index);
      })
      .catch((e) => alive && setError(e.message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [route, fromSeq, opts]);

  const setOpt = (k) => (v) => setOpts((o) => ({ ...o, [k]: v }));

  useRouteMapLayers(map, { stops, fromSeq, result, onPickStop: setFromSeq, showStopDots: !result });
  useResultMapLayers(map, { result, selected, onSelect: setSelected, onDetail: setDetail });

  return (
    <div className="page">
      {/* ① 노선 선택 */}
      <section className="step">
        <StepTitle n={1} title="타고 있는 버스 노선" done={!!route} />
        {route ? (
          <div className="picked">
            <span className="route-no sm">{route.route_name}</span>
            <span className="muted small">경유 정류장 {route.stop_count}개</span>
            <button type="button" className="link" onClick={() => { setRoute(null); setStops([]); setResult(null); }}>변경</button>
          </div>
        ) : (
          <RouteSearch onPick={setRoute} />
        )}
      </section>

      {/* ② 현재 정류장 선택 */}
      {route && (
        <section className="step">
          <StepTitle n={2} title="지금 지나는(지난) 정류장" done={fromSeq != null} />
          {currentStop ? (
            <div className="picked">
              <span className="stop-dot" />
              <div className="grow">
                <b>{currentStop.stop_name}</b>
                <div className="muted small">순번 {currentStop.stop_sequence} · ARS {currentStop.ars_id ?? "-"}</div>
              </div>
              <button type="button" className="link" onClick={() => { setFromSeq(null); setResult(null); }}>변경</button>
            </div>
          ) : (
            <StopPicker stops={stops} onPick={setFromSeq} />
          )}
        </section>
      )}

      {/* ③ 조건 */}
      {currentStop && (
        <section className="step">
          <StepTitle n={3} title="조건" />
          <Field label="비교할 정류장">
            <Segmented label="비교할 정류장 수" options={[5, 10, 15]} value={opts.maxStops} onChange={setOpt("maxStops")} format={(v) => `${v}곳`} />
          </Field>
          <Field label="화장실 반경">
            <RadiusPicker value={opts.radius} onChange={setOpt("radius")} />
          </Field>
          <Field label="필수 시설">
            <FilterChips value={opts.filters} onChange={setOpt("filters")} />
          </Field>
          <Field label="기타">
            <label className="check">
              <input type="checkbox" checked={opts.includeCurrent} onChange={(e) => setOpt("includeCurrent")(e.target.checked)} />
              버스가 지금 이 정류장에 서 있음 (바로 하차 가능)
            </label>
            <label className="check">
              기준 시각
              <input type="time" value={opts.at} onChange={(e) => setOpt("at")(e.target.value)} />
              {opts.at ? <button type="button" className="link" onClick={() => setOpt("at")("")}>지금으로</button> : <span className="muted small">(비우면 현재 시각)</span>}
            </label>
          </Field>
        </section>
      )}

      {error && <p className="error">{error}</p>}
      {loading && <p className="muted">추천 계산 중…</p>}

      {/* ④ 추천 결과 */}
      {result && !loading && (
        <Result result={result} selected={selected} onSelect={setSelected} title={<StepTitle n={4} title="추천" />}
                onDetail={(r, c) => setDetail({ id: r.source_record_id, stopId: c.stop.stop_id, stopName: c.stop.stop_name })} />
      )}

      {detail && (
        <RestroomDetail restroomId={detail.id} stopId={detail.stopId} stopName={detail.stopName} onClose={() => setDetail(null)} />
      )}
    </div>
  );
}

function StepTitle({ n, title, done }) {
  return (
    <h2 className={`step-title ${done ? "done" : ""}`}>
      <span className="step-n">{n}</span>
      {title}
    </h2>
  );
}

/* ── ① 노선 검색 ─────────────────────────────────────────── */
function RouteSearch({ onPick }) {
  const [kw, setKw] = useState("");
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const k = kw.trim();
    if (!k) {
      setItems(null);
      return undefined;
    }
    const t = setTimeout(() => {
      Api.searchRoutes(k).then((d) => { setItems(d.items); setError(""); }).catch((e) => setError(e.message));
    }, 200);
    return () => clearTimeout(t);
  }, [kw]);

  return (
    <div>
      <input className="input" type="search" inputMode="search" placeholder="버스 번호 (예: 241, 146, N61)" value={kw}
             onChange={(e) => setKw(e.target.value)} autoFocus aria-label="버스 노선 번호" />
      {error && <p className="error">{error}</p>}
      {items && (
        <ul className="pick-list">
          {items.length === 0 && <li className="muted pad">'{kw}' 노선이 없습니다.</li>}
          {items.map((r) => (
            <li key={r.route_id}>
              <button type="button" onClick={() => onPick(r)}>
                <span className="route-no sm">{r.route_name}</span>
                <span className="muted small">정류장 {r.stop_count}개</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="hint">예: <button type="button" className="link" onClick={() => setKw("241")}>241</button> 선택 후 '언주역2번출구'를 지난 정류장으로</p>
    </div>
  );
}

/* ── ② 현재 정류장 선택 (목록 / 지도 / 내 위치) ───────────────── */
function StopPicker({ stops, onPick }) {
  const [q, setQ] = useState("");
  const [gpsMsg, setGpsMsg] = useState("");
  const listRef = useRef(null);
  const nq = q.replace(/\s/g, "");
  const shown = useMemo(
    () => stops.map((s, i) => ({ s, next: stops[i + 1] })).filter(({ s }) => !nq || s.stop_name.replace(/\s/g, "").includes(nq) || (s.ars_id || "").startsWith(nq)),
    [stops, nq],
  );

  async function pickNearest() {
    setGpsMsg("현재 위치 확인 중…");
    try {
      const pos = await getCurrentPosition();
      let best = null;
      for (const s of stops) {
        const d = distanceM(pos, s);
        if (!best || d < best.d) best = { s, d };
      }
      if (!best) return;
      if (best.d > 1000) {
        setGpsMsg(`이 노선에서 가장 가까운 정류장이 ${fmtDist(best.d)} 떨어져 있어요. 노선을 다시 확인해 주세요.`);
        return;
      }
      setGpsMsg("");
      onPick(best.s.stop_sequence);
    } catch (e) {
      setGpsMsg(e.message);
    }
  }

  if (!stops.length) return <p className="muted">정류장 불러오는 중…</p>;
  return (
    <div>
      <div className="row">
        <input className="input" type="search" placeholder="정류장 이름 / ARS 번호로 찾기" value={q} onChange={(e) => setQ(e.target.value)} aria-label="정류장 찾기" />
        <button type="button" className="btn sub icon" onClick={pickNearest}><Icon name="locate" size={18} />내 위치</button>
      </div>
      {gpsMsg && <p className="hint">{gpsMsg}</p>}
      <p className="hint">지도에서 노선 위 정류장 점을 눌러도 선택돼요. 같은 이름이 두 번이면 '다음 정류장'으로 방향을 구분하세요.</p>
      <ul className="pick-list tall" ref={listRef}>
        {shown.map(({ s, next }) => (
          <li key={s.stop_sequence}>
            <button type="button" onClick={() => onPick(s.stop_sequence)}>
              <span className="seq">{s.stop_sequence}</span>
              <span className="grow">
                {s.stop_name}
                {next && <span className="muted small block">다음 {next.stop_name}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ── 지도 표시 ───────────────────────────────────────────── */
function useRouteMapLayers(map, { stops, fromSeq, onPickStop, showStopDots }) {
  // 노선 전체 선 + (정류장 선택 단계) 클릭 가능한 정류장 점
  useOverlays(map, () => {
    if (!stops.length) return [];
    const items = [line(stops, { strokeColor: "#9AA3B2", strokeWeight: 3, strokeOpacity: 0.7 })];
    if (showStopDots) {
      stops.forEach((s) => {
        items.push(htmlMarker(s, {
          className: `mk-dot ${s.stop_sequence === fromSeq ? "on" : ""}`,
          title: `${s.stop_sequence}. ${s.stop_name}`,
          yAnchor: 0.5,
          onClick: () => onPickStop(s.stop_sequence),
        }));
      });
    }
    return items;
  }, [stops, fromSeq, showStopDots]);

  useEffect(() => {
    if (map && stops.length && fromSeq == null) fitTo(map, stops, 30);
  }, [map, stops, fromSeq]);
}

