/* 화면 표시 규칙 — NULL을 0/없음으로 단정하지 않는다 */

export const FILTERS = [
  { key: "accessible", label: "장애인", column: "accessible_restroom_present" },
  { key: "diaper", label: "기저귀 교환대", column: "diaper_changing_station_present" },
  { key: "bell", label: "비상벨", column: "emergency_bell_present" },
  { key: "cctv", label: "CCTV", column: "entrance_cctv_present" },
];

export const RADII = [300, 500, 1000];

export const fmtDist = (m) =>
  m == null ? "-" : m >= 1000 ? `${(m / 1000).toFixed(1)}km` : `${Math.round(m)}m`;

export const fmtRadius = (m) => (m >= 1000 ? `${m / 1000}km` : `${m}m`);

/** 추정 시간은 '약 N분'으로 (1분 미만은 1분) */
export const fmtMin = (min) => (min == null ? "-" : `약 ${Math.max(1, Math.round(min))}분`);

export const OPEN_STATUS = {
  open: { label: "운영 중", tone: "ok" },
  uncertain: { label: "운영 확인 필요", tone: "warn" },
  unknown: { label: "운영시간 미확인", tone: "muted" },
  closed: { label: "운영 종료", tone: "bad" },
};

export function hoursShort(h) {
  if (!h) return "운영시간 정보 없음";
  return h.label + (h.is_imputed || h.may_be_imputed ? " *" : "");
}

export function facilityTags(fac) {
  if (!fac) return [];
  return FILTERS.filter((f) => fac[f.column] === true).map((f) => f.label);
}

/** 짧은 표기 'N분' (예상치임은 화면의 '예상' 문구와 하단 안내로 밝힌다) */
export const fmtM = (min) => (min == null ? "-" : `${Math.max(1, Math.round(min))}분`);
