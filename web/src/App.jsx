import { useEffect, useRef, useState } from "react";
import { Api } from "./api.js";
import { loadKakao, mapInsets } from "./lib/kakao.js";
import Icon from "./components/Icon.jsx";
import QuickPage from "./pages/QuickPage.jsx";
import RecommendPage from "./pages/RecommendPage.jsx";
import NearbyPage from "./pages/NearbyPage.jsx";
import Landing from "./pages/Landing.jsx";
import RestroomMapPage from "./pages/RestroomMapPage.jsx";

const SEOUL_CITY_HALL = { lat: 37.5666, lng: 126.9784 };
const DESKTOP = "(min-width: 900px)";

const PAGES = {
  quick: { title: "하차 추천" },
  map: { title: "주변 화장실", desc: "지도에서 가까운 화장실 바로 보기" },
  recommend: { title: "버스 직접 선택", desc: "노선과 지난 정류장을 골라 비교" },
  nearby: { title: "정류장으로 찾기", desc: "정류장 반경 300m·500m·1km 안 화장실" },
};

export default function App() {
  const [started, setStarted] = useState(false); // 시작 화면을 지났는지
  const [page, setPage] = useState("quick"); // quick(메인·자동) | recommend(직접 선택) | nearby(보조)
  const [demo, setDemo] = useState(false);
  const [menu, setMenu] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [map, setMap] = useState(null);
  const [mapError, setMapError] = useState("");
  const [info, setInfo] = useState(null);
  const mapRef = useRef(null);
  const panelRef = useRef(null);

  useEffect(() => {
    let alive = true;
    loadKakao()
      .then((kakao) => {
        if (!alive || !mapRef.current) return;
        setMap(new kakao.maps.Map(mapRef.current, {
          center: new kakao.maps.LatLng(SEOUL_CITY_HALL.lat, SEOUL_CITY_HALL.lng),
          level: 6,
        }));
      })
      .catch((e) => alive && setMapError(e.message));
    Api.info().then(setInfo).catch(() => setInfo({ error: true }));
    return () => {
      alive = false;
    };
  }, []);

  // 지도 크기 재계산 + 패널이 가리는 영역을 지도 맞춤(fitTo)에 반영
  useEffect(() => {
    const mq = window.matchMedia(DESKTOP);
    const update = () => {
      const r = panelRef.current?.getBoundingClientRect();
      if (!r) return;
      if (mq.matches) Object.assign(mapInsets, { top: 0, right: 0, bottom: 0, left: r.right });
      else Object.assign(mapInsets, { top: 56, right: 0, bottom: window.innerHeight - r.top, left: 0 });
      map?.relayout();
    };
    const ro = new ResizeObserver(update);
    if (panelRef.current) ro.observe(panelRef.current);
    if (mapRef.current) ro.observe(mapRef.current);
    mq.addEventListener("change", update);
    update();
    return () => {
      ro.disconnect();
      mq.removeEventListener("change", update);
    };
  }, [map]);

  const go = (p) => {
    setPage(p);
    setMenu(false);
    setExpanded(false);
    setStarted(true);
  };

  return (
    <div className="app">
      <div ref={mapRef} className="map" />
      {mapError && (
        <div className="map-fallback">
          <b>지도를 불러오지 못했어요</b>
          <p>{mapError}</p>
        </div>
      )}

      {!started && (
        <Landing onStart={() => go("quick")} onDemo={() => { setDemo(true); go("quick"); }} onPage={go} />
      )}

      <div className="topbar">
        <button type="button" className="fab" onClick={() => setMenu(true)} aria-label="메뉴">
          <Icon name="menu" />
        </button>
        {demo && <span className="demo-tag">시연 모드</span>}
      </div>

      <main ref={panelRef} className={`panel ${expanded ? "expanded" : ""} ${page === "map" ? "compact" : ""}`}>
        <button type="button" className="handle" onClick={() => setExpanded((v) => !v)} aria-label={expanded ? "패널 줄이기" : "패널 펼치기"} />
        {page !== "quick" && (
          <header className="panel-head">
            <button type="button" className="icon-btn" onClick={() => go("quick")} aria-label="뒤로">
              <Icon name="back" />
            </button>
            <h1>{PAGES[page].title}</h1>
          </header>
        )}
        <div className="panel-body">
          {started && page === "quick" && <QuickPage map={map} demo={demo} setDemo={setDemo} onManual={() => go("recommend")} />}
          {page === "recommend" && <RecommendPage map={map} />}
          {page === "nearby" && <NearbyPage map={map} />}
          {started && page === "map" && <RestroomMapPage map={map} />}
        </div>
      </main>

      {menu && (
        <div className="scrim" onClick={() => setMenu(false)}>
          <nav className="menu" onClick={(e) => e.stopPropagation()} aria-label="메뉴">
            <div className="menu-head">
              <b>급해요</b>
              <button type="button" className="icon-btn" onClick={() => setMenu(false)} aria-label="닫기"><Icon name="close" /></button>
            </div>
            <button type="button" className={`menu-item ${page === "quick" ? "on" : ""}`} onClick={() => go("quick")}>
              <span><b>지금 내릴 곳 추천</b><small>위치로 버스를 찾아 자동 추천</small></span>
            </button>
            {["map", "recommend", "nearby"].map((p) => (
              <button key={p} type="button" className={`menu-item ${page === p ? "on" : ""}`} onClick={() => go(p)}>
                <span><b>{PAGES[p].title}</b><small>{PAGES[p].desc}</small></span>
              </button>
            ))}
            <div className="menu-sep" />
            <button type="button" className="menu-item" onClick={() => { setDemo((d) => !d); go("quick"); }}>
              <span><b>{demo ? "시연 모드 끄기" : "시연 모드"}</b><small>{demo ? "실제 내 위치로 돌아가기" : "241번 버스에 탄 상황을 재생"}</small></span>
            </button>
            <button type="button" className="menu-item" onClick={() => { setMenu(false); setStarted(false); }}>
              <span><b>처음 화면</b><small>서비스 소개와 시작 버튼</small></span>
            </button>
            <p className="menu-foot">
              {info == null ? "서버 확인 중" : info.error ? "서버에 연결되지 않음" : `데이터 ${info.data_source === "mysql" ? "MySQL" : "Mock"}`}
              {info?.realtime_bus_api ? " · 실시간 버스 연결됨" : ""}
            </p>
          </nav>
        </div>
      )}
    </div>
  );
}
