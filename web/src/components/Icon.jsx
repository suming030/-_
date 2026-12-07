/* 선 아이콘 (이모티콘 대신). 24x24, 굵기 1.8 */
const PATHS = {
  menu: "M4 7h16M4 12h16M4 17h10",
  close: "M6 6l12 12M18 6L6 18",
  back: "M15 5l-7 7 7 7",
  chevron: "M9 6l6 6-6 6",
  locate: "M12 3v3M12 18v3M3 12h3M18 12h3M12 8a4 4 0 100 8 4 4 0 000-8z",
  search: "M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4",
  swap: "M7 7h11l-3-3M17 17H6l3 3",
  bus: "M6 4h12a2 2 0 012 2v10a1 1 0 01-1 1H5a1 1 0 01-1-1V6a2 2 0 012-2zM4 11h16M8 17v2M16 17v2M8 14h.01M16 14h.01",
  walk: "M13 4.5a1.5 1.5 0 100 .01M10 21l2-6 3 3v3M9 12l2-4 3 1 2 3M11 8l-2 5",
  check: "M5 12.5l4.5 4.5L19 7",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  pin: "M12 21s7-6.2 7-12a7 7 0 10-14 0c0 5.8 7 12 7 12zM12 7a2 2 0 100 4 2 2 0 000-4z",
  play: "M8 5v14l11-7z",
};

export default function Icon({ name, size = 20, stroke = 1.8, className = "" }) {
  return (
    <svg className={`ic ${className}`} width={size} height={size} viewBox="0 0 24 24" fill="none"
         stroke="currentColor" strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

/** 지도 마커용 SVG 문자열 */
export const iconSvg = (name, size = 16, color = "currentColor") =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${PATHS[name]}"/></svg>`;

/** 화장실 표시용 똥 그림 + 지도 핀 HTML */
export const POOP_SRC = `${import.meta.env.BASE_URL}icons/poop.png`;
export const poopPinHtml = () => `<span class="pin"></span><img src="${POOP_SRC}" alt="" draggable="false">`;
