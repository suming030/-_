/* 추천 결과 + 지도 표시 (자동 추천 / 직접 선택 화면 공용) */
import { useEffect } from "react";
import { useOverlays, htmlMarker, line, fitTo, esc } from "../lib/kakao.js";
import { fmtDist, fmtMin, fmtM, facilityTags } from "../lib/format.js";
import { StatusBadge } from "./Controls.jsx";
import Icon, { POOP_SRC, poopPinHtml } from "./Icon.jsx";

const C = { bus: "#1F5EFF", busSoft: "#B9C8EE", walk: "#FF6A13", ink: "#111418" };

export function Result({ result, selected, onSelect, onDetail, title = null, extra = null }) {
  const { candidates, best_index: bi, best_confirmed_index: bci } = result;
  const best = bi != null ? candidates[bi] : null;
  const conf = bci != null && bci !== bi ? candidates[bci] : null;
  const maxTotal = Math.max(...candidates.map((c) => c.total_min ?? c.ride_min), 1);
  const live = best?.ride_basis === "realtime";

  return (
    <section className="result">
      {title}
      {best ? (
        <>
          <div className="hero">
            <p className="eyebrow">{best.stops_ahead === 0 ? "지금 정류장에서" : `${best.stops_ahead}정거장 뒤`}</p>
            <h2 className="hero-stop">{best.stop.stop_name}</h2>
            <p className="hero-tail">에서 내리세요</p>
          </div>

          <div className="metrics" aria-label="예상 소요 시간">
            <div>
              <span className="m-label"><Icon name="bus" size={14} />버스{live && <em className="live">실시간</em>}</span>
              <b>{best.stops_ahead === 0 ? "0분" : fmtM(best.ride_min)}</b>
            </div>
            <div>
              <span className="m-label"><Icon name="walk" size={14} />도보{best.restroom.walk_basis === "route" && <em className="live">실제 길</em>}</span>
              <b>{fmtM(best.restroom.walk_min)}</b>
            </div>
            <div className="total">
              <span className="m-label">화장실까지 예상</span>
              <b>{fmtMin(best.total_min)}</b>
            </div>
          </div>

          <button type="button" className="place" onClick={() => onDetail(best.restroom, best)}>
            <img className="wc-poop" src={POOP_SRC} alt="" />
            <span className="grow">
              <b className="place-name">{best.restroom.restroom_name}</b>
              <span className="place-sub">{walkDistText(best.restroom)} · {best.restroom.hours?.label ?? "운영시간 정보 없음"}</span>
            </span>
            <StatusBadge status={best.restroom.open_status} />
            <Icon name="chevron" size={18} className="dim" />
          </button>

          {result.saving_vs_next_stop_min > 0.4 && (
            <p className="gain">다음 정류장에서 바로 내릴 때보다 {fmtMin(result.saving_vs_next_stop_min)} 빨라요</p>
          )}
          {best.restroom.open_status !== "open" && (
            <p className="caution">운영시간이 확실하지 않은 곳이에요. {conf ? "운영이 확인된 곳은 아래에 있어요." : "방문 전 확인을 권장해요."}</p>
          )}
        </>
      ) : (
        <div className="state compact">
          <h2 className="state-title">반경 안에 갈 수 있는 화장실이 없어요</h2>
          <p className="state-sub">반경을 넓히거나 비교할 정류장 수를 늘려 보세요.</p>
        </div>
      )}

      {conf && (
        <button type="button" className="row-link" onClick={() => onSelect(bci)}>
          <span className="grow">
            <span className="row-title">운영 확인된 곳 중 가장 빠른 곳</span>
            <span className="row-sub">{conf.stop.stop_name} ({conf.stops_ahead}정거장 뒤) · {conf.restroom_confirmed.restroom_name}</span>
          </span>
          <b className="row-val">{fmtMin(conf.restroom_confirmed.total_min)}</b>
          <Icon name="chevron" size={18} className="dim" />
        </button>
      )}

      {extra}

      <div className="section-head">
        <h3>정류장별 비교</h3>
        <span className="legend"><i className="lg-bus" />버스 <i className="lg-walk" />도보</span>
      </div>
      <ol className="cands">
        {candidates.map((c, i) => (
          <li key={`${c.stop.stop_sequence}-${i}`} className={`${c.is_best ? "best" : ""} ${i === selected ? "selected" : ""}`}>
            <button type="button" className="cand" onClick={() => onSelect(i)}>
              <span className="cand-n">{c.stops_ahead === 0 ? "지금" : c.stops_ahead}</span>
              <span className="grow">
                <span className="cand-name">
                  {c.stop.stop_name}
                  {c.wrapped && <span className="tag">회차 후</span>}
                  {c.is_best && <span className="tag best">추천</span>}
                </span>
                <span className="bar">
                  <i className="bar-bus" style={{ width: `${(c.ride_min / maxTotal) * 100}%` }} />
                  {c.restroom && <i className="bar-walk" style={{ width: `${(c.restroom.walk_min / maxTotal) * 100}%` }} />}
                </span>
                <span className="cand-sub">
                  {c.restroom
                    ? `버스 ${fmtM(c.ride_min)} · 도보 ${fmtM(c.restroom.walk_min)} · ${c.restroom.restroom_name}`
                    : `버스 ${fmtM(c.ride_min)} · 반경 안 화장실 없음${c.closed_count ? ` (운영 종료 ${c.closed_count}곳)` : ""}`}
                </span>
              </span>
              <span className="cand-total">{c.total_min != null ? fmtM(c.total_min) : "-"}</span>
            </button>
            {i === selected && c.restroom && (
              <ul className="opts">
                {[c.restroom, ...c.alternatives].map((r) => (
                  <li key={r.source_record_id}>
                    <button type="button" onClick={() => onDetail(r, c)}>
                      <span className="grow">
                        <span className="opt-name">{r.restroom_name}</span>
                        <span className="cand-sub">
                          도보 {fmtM(r.walk_min)} · {walkDistText(r)}{facilityTags(r.facility).map((t) => ` · ${t}`).join("")}
                        </span>
                      </span>
                      <StatusBadge status={r.open_status} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>

      <p className="fine">{result.assumptions.note}</p>
    </section>
  );
}

// 실제 경로면 "걸어서 534m", 아니면 "정류장에서 직선 400m" (직선과 도보 거리를 섞지 않기 위해)
function walkDistText(r) {
  return r.walk_basis === "route" ? `걸어서 ${fmtDist(r.walk_m)}` : `정류장에서 직선 ${fmtDist(r.distance_m)}`;
}

export function useResultMapLayers(map, { result, selected, onSelect, onDetail }) {
  useOverlays(map, () => {
    if (!result) return [];
    const { candidates, current_stop: cur, best_index: bi } = result;
    const items = [];
    const best = bi != null ? candidates[bi] : null;
    const sel = selected != null ? candidates[selected] : null;

    // 앞으로 지나갈 경로(연한 선) + 추천 정류장까지(진한 선)
    // bus_path: 버스가 실제로 다니는 도로 좌표(서울시 노선 경로). 없는 구간은 정류장끼리 직선으로 이어져 있다.
    const busPath = result.bus_path?.length > 1 ? result.bus_path.map(([latitude, longitude]) => ({ latitude, longitude })) : null;
    if (busPath) {
      items.push(line(busPath, { strokeColor: C.busSoft, strokeWeight: 5, strokeOpacity: 1 }));
      if (best && best.stops_ahead > 0 && best.path_idx != null) {
        items.push(line(busPath.slice(0, best.path_idx + 1), { strokeColor: C.bus, strokeWeight: 6, strokeOpacity: 1 }));
      }
    } else {
      items.push(line([cur, ...candidates.filter((c) => c.stops_ahead > 0).map((c) => c.stop)], { strokeColor: C.busSoft, strokeWeight: 5, strokeOpacity: 1 }));
      if (best && best.stops_ahead > 0) {
        const upto = candidates.filter((c) => c.stops_ahead > 0 && c.stops_ahead <= best.stops_ahead).map((c) => c.stop);
        items.push(line([cur, ...upto], { strokeColor: C.bus, strokeWeight: 6, strokeOpacity: 1 }));
      }
    }
    // 하차 후 도보: 실제 경로가 있으면 그 길(실선), 없으면 직선(점선)
    const walkLine = (c, color) => {
      const r = c?.restroom;
      if (!r) return null;
      const path = r.walk_path?.length > 1 ? [c.stop, ...r.walk_path.map(([latitude, longitude]) => ({ latitude, longitude })), r] : null;
      return path
        ? line(path, { strokeColor: color, strokeWeight: 5, strokeOpacity: 0.95 })
        : line([c.stop, r], { strokeColor: color, strokeWeight: 4, strokeStyle: "shortdash", strokeOpacity: 1 });
    };
    items.push(walkLine(best, C.walk));
    if (sel && sel !== best) items.push(walkLine(sel, C.ink));

    items.push(htmlMarker(cur, { className: "mk-label", html: `<span>${esc(cur.stop_name)}</span>`, title: "방금 지난 정류장", z: 6 }));

    candidates.forEach((c, i) => {
      if (c.stops_ahead === 0) return;
      const isBest = i === bi;
      items.push(htmlMarker(c.stop, isBest
        ? { className: "mk-label strong", html: "하차", title: `하차 · ${c.stop.stop_name}`, z: 10, onClick: () => onSelect(i) }
        : { className: `mk-num ${i === selected ? "sel" : ""}`, html: `${c.stops_ahead}`, title: `${c.stops_ahead}정거장 뒤 · ${c.stop.stop_name}`, z: 4, yAnchor: 0.5, onClick: () => onSelect(i) }));
    });

    const seen = new Set();
    candidates.forEach((c, i) => {
      if (!c.restroom || seen.has(c.restroom.source_record_id)) return;
      seen.add(c.restroom.source_record_id);
      const isBest = i === bi;
      items.push(htmlMarker(c.restroom, {
        className: `mk-poop ${isBest ? "best" : ""} ${i === selected && !isBest ? "on" : ""}`,
        html: poopPinHtml(),
        title: `${c.restroom.restroom_name} (${c.stop.stop_name}에서 도보 ${fmtMin(c.restroom.walk_min)})`,
        z: isBest ? 9 : 3,
        onClick: () => onDetail({ id: c.restroom.source_record_id, stopId: c.stop.stop_id, stopName: c.stop.stop_name }),
      }));
    });
    return items;
  }, [result, selected]);

  // 결과가 나오면 '지난 정류장 -> 하차 정류장 -> 화장실'이 한눈에 보이게
  useEffect(() => {
    if (!map || !result) return;
    const { candidates, current_stop: cur, best_index: bi } = result;
    if (bi == null) {
      fitTo(map, [cur, ...candidates.map((c) => c.stop)], 40);
      return;
    }
    const best = candidates[bi];
    const upto = candidates.filter((c) => c.stops_ahead <= Math.max(1, best.stops_ahead)).map((c) => c.stop);
    fitTo(map, [cur, ...upto, best.restroom], 48);
  }, [map, result]);
}
