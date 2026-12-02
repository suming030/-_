/* 시작 화면 — 버튼 하나로 바로 시작. 위치 권한은 '시작'을 누른 뒤에 묻는다. */

/* 서비스 원리를 한 장으로: 버스가 지나갈 정류장 중 화장실까지 가장 빠른 곳에서 내린다 */
function RouteFigure() {
  return (
    <svg className="figure" viewBox="0 0 320 150" role="img" aria-label="버스 노선 위 세 번째 정류장에서 내려 화장실로 걸어가는 그림">
      {/* 노선 */}
      <line x1="24" y1="96" x2="296" y2="96" stroke="#E3E6EB" strokeWidth="6" strokeLinecap="round" />
      <line x1="24" y1="96" x2="214" y2="96" stroke="#1F5EFF" strokeWidth="6" strokeLinecap="round" />
      {/* 버스 */}
      <rect x="10" y="80" width="32" height="32" rx="9" fill="#1F5EFF" stroke="#fff" strokeWidth="3" />
      <g transform="translate(18 88)" stroke="#fff" strokeWidth="1.6" fill="none" strokeLinecap="round" strokeLinejoin="round">
        <path d="M3 1h10a2 2 0 012 2v8a1 1 0 01-1 1H2a1 1 0 01-1-1V3a2 2 0 012-2zM1 7h14M4 12v2M12 12v2" />
      </g>
      {/* 정류장 */}
      {[88, 151, 214, 277].map((x, i) => (
        <circle key={x} cx={x} cy="96" r={i === 2 ? 9 : 6} fill="#fff" stroke={i === 2 ? "#111418" : i < 2 ? "#1F5EFF" : "#C5CAD3"} strokeWidth="3" />
      ))}
      <text x="88" y="128" textAnchor="middle" className="fig-t">1</text>
      <text x="151" y="128" textAnchor="middle" className="fig-t">2</text>
      <text x="277" y="128" textAnchor="middle" className="fig-t">4</text>
      {/* 하차 라벨 */}
      <rect x="190" y="112" width="48" height="26" rx="7" fill="#111418" />
      <text x="214" y="130" textAnchor="middle" className="fig-l">하차</text>
      {/* 도보 + 화장실 */}
      <path d="M214 87 C 214 60, 236 44, 256 38" stroke="#FF6A13" strokeWidth="3" strokeDasharray="5 5" fill="none" strokeLinecap="round" />
      <rect x="252" y="14" width="40" height="40" rx="11" fill="#FF6A13" />
      <text x="272" y="39" textAnchor="middle" className="fig-wc">WC</text>
      {/* 비교 수치 */}
      <text x="88" y="70" textAnchor="middle" className="fig-m">13분</text>
      <text x="151" y="70" textAnchor="middle" className="fig-m">11분</text>
      <text x="214" y="22" textAnchor="middle" className="fig-m strong">8분</text>
    </svg>
  );
}

export default function Landing({ onStart, onDemo, onPage }) {
  return (
    <div className="landing">
      <div className="landing-inner">
        <header className="landing-top">
          <span className="wordmark">급해요</span>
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
          <button type="button" className="btn full big" onClick={onStart}>지금 내릴 곳 찾기</button>
          <button type="button" className="btn sub full" onClick={onDemo}>시연으로 둘러보기</button>
          <div className="landing-links">
            <button type="button" className="text-btn" onClick={() => onPage("recommend")}>버스 직접 선택</button>
            <span aria-hidden="true">·</span>
            <button type="button" className="text-btn" onClick={() => onPage("nearby")}>정류장 주변 화장실</button>
          </div>
          <p className="landing-fine">위치 정보는 타고 있는 버스를 찾는 데만 쓰여요.</p>
        </footer>
      </div>
    </div>
  );
}
