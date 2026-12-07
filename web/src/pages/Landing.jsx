import { POOP_SRC } from "../components/Icon.jsx";

/* 시작 화면 — 버튼 하나로 바로 시작. 위치 권한은 '시작'을 누른 뒤에 묻는다. */

/* 서비스 원리를 한 장으로: 버스가 지나갈 정류장 중 화장실까지 가장 빠른 곳에서 내린다 */
function RouteFigure() {
  // 숫자·글자 없이 분위기만: 버스가 가다가 한 정류장에서 내려 똥 핀까지 걸어가는 그림
  return (
    <svg className="figure" viewBox="0 0 320 150" role="img" aria-label="버스가 가다가 정류장에서 내려 화장실로 걸어가는 그림">
      {/* 노선: 지나온 길(파랑) / 남은 길(회색) */}
      <path d="M160 78 C 220 78, 250 112, 320 100" stroke="#E3E6EB" strokeWidth="6" fill="none" strokeLinecap="round" />
      <path d="M0 118 C 70 118, 100 78, 160 78" stroke="#1F5EFF" strokeWidth="6" fill="none" strokeLinecap="round" />
      {/* 정류장 */}
      <circle cx="120" cy="84" r="5" fill="#fff" stroke="#1F5EFF" strokeWidth="3" />
      <circle cx="236" cy="94" r="5" fill="#fff" stroke="#C5CAD3" strokeWidth="3" />
      {/* 걷는 길 */}
      <path d="M166 70 C 186 52, 205 58, 228 58" stroke="#FF6A13" strokeWidth="3" strokeDasharray="5 6" fill="none" strokeLinecap="round" />
      <circle cx="160" cy="78" r="9" fill="#fff" stroke="#111418" strokeWidth="3.5" />
      {/* 버스 */}
      <rect x="54" y="89" width="30" height="30" rx="9" fill="#1F5EFF" stroke="#fff" strokeWidth="3" />
      <g transform="translate(61 96)" stroke="#fff" strokeWidth="1.6" fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path d="M3 1h10a2 2 0 012 2v8a1 1 0 01-1 1H2a1 1 0 01-1-1V3a2 2 0 012-2zM1 7h14M4 12v2M12 12v2" />
      </g>
      {/* 똥 */}
      <image href={POOP_SRC} x="216" y="4" width="64" height="64" />
    </svg>
  );
}

export default function Landing({ onStart, onDemo, onPage }) {
  return (
    <div className="landing">
      <div className="landing-inner">
        <header className="landing-top">
          <span className="wordmark">급할지도</span>
          {/* 발표·팀 시연용: 눈에 띄지 않게 구석에 */}
          <button type="button" className="demo-link" onClick={onDemo}>시연</button>
        </header>

        <div className="landing-main">
          <h1 className="landing-title">화장실이 급할 때<br />어디서 내릴지<br />바로 알려드려요</h1>
          <p className="landing-sub">타고 있는 버스를 위치로 찾고, 앞으로 지날 정류장마다 화장실까지 걸리는 시간을 비교해 가장 빠른 곳을 골라요.</p>
          <RouteFigure />
          <ol className="landing-steps">
            <li><span>버스 찾기</span>위치와 실시간 버스 정보로 자동 확인</li>
            <li><span>시간 비교</span>버스로 더 가기 + 내려서 걷기</li>
            <li><span>하차 안내</span>가장 빨리 도착하는 정류장 한 곳</li>
          </ol>
        </div>

        <footer className="landing-cta">
          <button type="button" className="btn full big" onClick={onStart}>
            <span className="cta-main">지금 내릴 곳 찾기</span>
            <span className="cta-sub">버스 안에서</span>
          </button>
          <button type="button" className="btn full big alt" onClick={() => onPage("map")}>
            <span className="cta-main">주변 화장실 찾기</span>
            <span className="cta-sub">지도에서 바로</span>
          </button>
          <div className="landing-links">
            <button type="button" className="text-btn" onClick={() => onPage("recommend")}>버스 번호로 직접 고르기</button>
          </div>
          <p className="landing-fine">위치 정보는 타고 있는 버스와 가까운 화장실을 찾는 데만 쓰여요.</p>
        </footer>
      </div>
    </div>
  );
}
