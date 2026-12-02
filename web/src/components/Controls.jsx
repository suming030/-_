import { FILTERS, RADII, fmtRadius } from "../lib/format.js";

export function Segmented({ options, value, onChange, format = (v) => v, label }) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o} type="button" role="radio" aria-checked={o === value}
                className={o === value ? "active" : ""} onClick={() => onChange(o)}>
          {format(o)}
        </button>
      ))}
    </div>
  );
}

export function RadiusPicker({ value, onChange }) {
  return <Segmented label="반경" options={RADII} value={value} onChange={onChange} format={fmtRadius} />;
}

export function FilterChips({ value, onChange }) {
  const toggle = (key) => onChange(value.includes(key) ? value.filter((k) => k !== key) : [...value, key]);
  return (
    <div className="chips-row wrap">
      {FILTERS.map((f) => (
        <button key={f.key} type="button" aria-pressed={value.includes(f.key)}
                className={`route-chip small ${value.includes(f.key) ? "on" : ""}`} onClick={() => toggle(f.key)}>
          {f.label}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, children }) {
  return (
    <div className="field">
      <span className="field-label">{label}</span>
      <div className="field-body">{children}</div>
    </div>
  );
}

/** 운영 상태: 배경 없는 짧은 글자 */
export function StatusBadge({ status }) {
  const map = {
    open: ["운영 중", "ok"],
    uncertain: ["확인 필요", "warn"],
    unknown: ["시간 미확인", "muted"],
    closed: ["운영 종료", "bad"],
  };
  const [label, tone] = map[status] || map.unknown;
  return <span className={`status ${tone}`}>{label}</span>;
}
