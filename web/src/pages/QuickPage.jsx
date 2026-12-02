/* 메인 화면 — 모든 사용자는 급하다는 전제.
 * 앱을 열면 바로 위치 확인 -> 타고 있는 버스·지난 정류장 자동 추측 -> 하차 추천.
 * 사용자가 할 일은 (추측이 틀렸을 때) 버스 번호 한 번 누르기뿐. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Api } from "../api.js";
import { useOverlays, htmlMarker } from "../lib/kakao.js";
import { watchPosition, simulateRide, distanceM } from "../lib/geo.js";
import { Result, useResultMapLayers } from "../components/RecommendResult.jsx";
import RestroomDetail from "../components/RestroomDetail.jsx";
import Icon, { iconSvg } from "../components/Icon.jsx";

const DEMO = { routeId: "100100595", name: "241", fromSeq: 60, toSeq: 66 }; // 시연: 241번, 선릉로 -> 신논현역
const MIN_MOVE_M = 10;   // 이만큼 움직였을 때만 위치 기록 (GPS 흔들림 무시)
const KEEP_POINTS = 10;

export default function QuickPage({ map, demo, setDemo, onManual }) {
  const [phase, setPhase] = useState("locating"); // locating | ready | error
  const [error, setError] = useState("");
  const [pos, setPos] = useState(null);
  const [guess, setGuess] = useState(null);
  const [pick, setPick] = useState(null);           // 사용자가 직접 고른 노선 {routeId, useAlt}
  const [switching, setSwitching] = useState(false);
  const [accessible, setAccessible] = useState(false);
  const [result, setResult] = useState(null);
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const points = useRef([]);
  const busy = useRef(false);
  const pending = useRef(false);
  const demoRef = useRef(false);
  const session = useRef("");

  // 위치가 들어올 때마다 기록 -> 버스 추측
  const onPosition = useCallback((raw) => {
    const p = { ...raw, t: Date.now() / 1000 };   // 시각: 실시간 버스 위치와 맞춰 보는 데 필요
    setPos(p);
    const last = points.current.at(-1);
    if (last && distanceM(last, p) < MIN_MOVE_M) return;
    points.current = [...points.current, p].slice(-KEEP_POINTS);
    runGuess();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function runGuess() {
    if (busy.current) {
      pending.current = true;
      return;
    }
    busy.current = true;
    try {
      const g = await Api.guessTrip(points.current, {
        session: session.current,
        demoRouteId: demoRef.current ? DEMO.routeId : undefined,
      });
      setGuess(g);
      setPhase("ready");
      setError("");
    } catch (e) {
      setError(e.message);
      setPhase("error");
    } finally {
      busy.current = false;
      if (pending.current) {
        pending.current = false;
        runGuess();
      }
    }
  }

  // 앱을 열자마자 위치 추적 시작 (시연 모드면 가짜 위치)
  useEffect(() => {
    let stop = () => {};
    let alive = true;
    points.current = [];
    demoRef.current = demo;
    session.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    setGuess(null);
    setResult(null);
    setPick(null);
    setPhase("locating");
    (async () => {
      try {
        if (demo) {
          const { items } = await Api.routeStops(DEMO.routeId);
          if (alive) stop = simulateRide(items, { fromSeq: DEMO.fromSeq, toSeq: DEMO.toSeq }, onPosition);
        } else {
          const s = await watchPosition(onPosition, (e) => { setError(e.message); setPhase((ph) => (ph === "ready" ? ph : "error")); });
          if (alive) stop = s;
          else s();
        }
      } catch (e) {
        if (alive) {
          setError(e.message);
          setPhase("error");
        }
      }
    })();
    return () => {
      alive = false;
      stop();
    };
  }, [demo, onPosition]);

  // 지금 추천에 쓸 노선·정류장 (우선순위)
  //  1) 사용자가 직접 고른 노선  2) 실시간 차량 매칭으로 확정된 버스  3) 위치 추측 1순위
  const cands = guess?.candidates || [];
  const rt = guess?.realtime;
  const confirmed = rt?.status === "confirmed" && rt.matched?.from_seq != null ? rt.matched : null;
  const picked = pick && cands.find((c) => c.route.route_id === pick.routeId);
  let view = null;
  if (picked) {
    const leg = pick.useAlt && picked.alt ? picked.alt : picked;
    view = { ...leg, route: picked.route, alt: picked.alt, source: "manual" };
  } else if (confirmed) {
    view = { ...confirmed, source: "realtime" };
  } else if (cands[0]) {
    view = { ...(pick?.useAlt && cands[0].alt ? cands[0].alt : cands[0]), route: cands[0].route, alt: cands[0].alt, source: "guess" };
  }
  const routeId = view?.route.route_id;
  const fromSeq = view?.from_seq;
  const vehId = view?.source === "realtime" ? view.veh_id : undefined;
  const unsure = view?.source === "guess" && guess.confidence !== "high";

  useEffect(() => {
    if (!routeId || fromSeq == null) return;
    let alive = true;
    Api.recommendation(routeId, { fromSeq, maxStops: 10, radius: 500, filters: accessible ? ["accessible"] : [], vehId, demo })
      .then((d) => {
        if (!alive) return;
        setResult(d);
        setSelected(d.best_index);
      })
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [routeId, fromSeq, accessible, vehId, demo]);

  useResultMapLayers(map, { result, selected, onSelect: setSelected, onDetail: setDetail });
  useOverlays(map, () => [
    pos && htmlMarker(pos, { className: "mk-me", yAnchor: 0.5, title: "내 위치", z: 20 }),
    rt?.matched && htmlMarker(rt.matched, { className: `mk-bus ${confirmed ? "on" : ""}`, html: iconSvg("bus", 16, "#fff"), yAnchor: 0.5, z: 19,
                                            title: `${rt.matched.route?.route_name ?? ""} ${rt.matched.plain_no ?? ""} 실시간 위치` }),
  ], [pos, rt?.matched?.lat, rt?.matched?.lng, !!confirmed]);

  const choose = (routeId, useAlt = false) => {
    setPick({ routeId, useAlt });
    setSwitching(false);
  };

  /* ── 상태: 찾는 중 / 실패 ── */
  if (!guess && phase !== "error") {
    return (
      <div className="quick">
        <div className="state">
          <h2 className="state-title">타고 있는 버스를 찾고 있어요</h2>
          <p className="state-sub">{demo ? "241번 버스 탑승 상황을 재생하는 중" : "위치를 몇 번 받으면 노선과 방향을 알 수 있어요"}</p>
          <div className="loader" />
        </div>
      </div>
    );
  }
  if (!guess && phase === "error") {
    return (
      <div className="quick">
        <div className="state">
          <h2 className="state-title">위치를 사용할 수 없어요</h2>
          <p className="state-sub">{error}</p>
          <div className="btn-row">
            <button type="button" className="btn" onClick={() => setDemo(true)}>시연 모드로 보기</button>
            <button type="button" className="btn sub" onClick={onManual}>버스 직접 고르기</button>
          </div>
        </div>
      </div>
    );
  }
  if (!view) {
    return (
      <div className="quick">
        <div className="state">
          <h2 className="state-title">근처에서 버스 노선을 못 찾았어요</h2>
          <p className="state-sub">{guess.message}</p>
          <div className="btn-row">
            <button type="button" className="btn sub" onClick={onManual}>버스 직접 고르기</button>
          </div>
        </div>
      </div>
    );
  }

  /* ── 탑승 중 ── */
  return (
    <div className="quick">
      <div className="ride">
        <span className="route-no">{view.route.route_name}</span>
        <div className="grow">
          <div className="ride-line">
            {view.source === "realtime"
              ? <><span className="live-dot" />실시간 확인 · {view.plain_no}{rt.provider === "demo" ? " (가상)" : ""}</>
              : view.source === "manual" ? "직접 선택한 버스" : unsure ? "위치로 추정 중" : "위치로 확인"}
          </div>
          <div className="ride-stop">{view.current_stop?.stop_name} <span className="arrow">→</span> {view.next_stop?.stop_name}</div>
        </div>
        <button type="button" className="text-btn" onClick={() => setSwitching((v) => !v)}>{switching ? "닫기" : "변경"}</button>
      </div>

      {(switching || unsure) && (
        <div className="switcher">
          <p className="switcher-q">{unsure && !switching ? "이 버스가 맞나요?" : "타고 있는 버스를 고르세요"}</p>
          <div className="chips-row">
            {cands.map((c) => (
              <button key={c.route.route_id} type="button" className={`route-chip ${c.route.route_id === view.route.route_id ? "on" : ""}`}
                      onClick={() => choose(c.route.route_id)}>
                {c.route.route_name}
              </button>
            ))}
            {view.alt && (
              <button type="button" className="route-chip ghost" onClick={() => choose(view.route.route_id, !pick?.useAlt)}>
                <Icon name="swap" size={16} /> 반대 방향
              </button>
            )}
            <button type="button" className="route-chip ghost" onClick={onManual}>목록에서 찾기</button>
          </div>
          {view.source !== "realtime" && rt?.available && rt.status !== "no_match" && <p className="fine">{rt.message}</p>}
        </div>
      )}

      {result ? (
        <Result result={result} selected={selected} onSelect={setSelected}
                onDetail={(r, c) => setDetail({ id: r.source_record_id, stopId: c.stop.stop_id, stopName: c.stop.stop_name })}
                extra={
                  <label className="switch-row">
                    <span>장애인 화장실만</span>
                    <input type="checkbox" className="switch" checked={accessible} onChange={(e) => setAccessible(e.target.checked)} />
                  </label>
                } />
      ) : (
        <div className="loader" />
      )}

      {detail && (
        <RestroomDetail restroomId={detail.id} stopId={detail.stopId} stopName={detail.stopName} onClose={() => setDetail(null)} />
      )}
    </div>
  );
}
