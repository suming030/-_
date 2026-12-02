import { useEffect, useState } from "react";
import { Api } from "../api.js";
import { fmtDist } from "../lib/format.js";
import Icon from "./Icon.jsx";

function Presence({ v, falseMayBeImputed }) {
  if (v === true) return <span className="yes">있음</span>;
  if (v === false) return <span className="no">없음{falseMayBeImputed && <sup>*</sup>}</span>;
  return <span className="unknown">미확인</span>;
}

/** 설비 개수: NULL은 '미확인' (0개로 표시하지 않음) */
const Count = ({ v }) => (v == null ? <span className="unknown">미확인</span> : `${v}개`);

function Hours({ h }) {
  if (!h) return <span className="unknown">정보 없음</span>;
  return (
    <>
      <b>{h.label}</b>
      {h.is_imputed && (
        <div className="warn-box">
          원본에 운영시간이 없어 전처리 과정에서 {h.open_time}~{h.close_time}로 임시 보완된 값입니다. 실제 운영시간은 현장 확인이 필요합니다.
        </div>
      )}
      {h.may_be_imputed && (
        <div className="warn-box soft">09:00~18:00은 미기재 운영시간을 보완한 값일 수 있습니다. 방문 전 확인을 권장합니다.</div>
      )}
    </>
  );
}

export default function RestroomDetail({ restroomId, stopId, stopName, onClose }) {
  const [r, setR] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    setR(null);
    setError("");
    Api.getRestroom(restroomId, stopId)
      .then((d) => alive && setR(d))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [restroomId, stopId]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <section className="sheet" role="dialog" aria-modal="true" aria-label="화장실 상세정보" onClick={(e) => e.stopPropagation()}>
        <button type="button" className="sheet-close" onClick={onClose} aria-label="닫기"><Icon name="close" /></button>
        {error && <p className="error">{error}</p>}
        {!r && !error && <p className="muted">불러오는 중…</p>}
        {r && <DetailBody r={r} stopName={stopName} />}
      </section>
    </div>
  );
}

function DetailBody({ r, stopName }) {
  const f = r.facility;
  const x = r.fixture;
  const kakaoLink = `https://map.kakao.com/link/to/${encodeURIComponent(r.restroom_name)},${r.latitude},${r.longitude}`;
  return (
    <>
      <h2 className="detail-title">{r.restroom_name}</h2>
      <div className="tags">
        {[r.access_type, r.location_type, r.district_name].filter(Boolean).map((t) => (
          <span key={t} className="tag">{t}</span>
        ))}
      </div>

      <dl className="info">
        <dt>주소</dt>
        <dd>
          {r.road_address && <div>{r.road_address}</div>}
          {r.lot_address && <div className="muted">지번 {r.lot_address}</div>}
          {!r.road_address && !r.lot_address && <span className="unknown">정보 없음</span>}
        </dd>
        {r.distance_m != null && (
          <>
            <dt>거리</dt>
            <dd>
              <b>직선 {fmtDist(r.distance_m)}</b>
              <div className="muted small">{stopName ? `${stopName} 기준 · ` : ""}실제 도보거리와 다름</div>
            </dd>
          </>
        )}
        <dt>운영시간</dt>
        <dd><Hours h={r.hours} /></dd>
        <dt>연락처</dt>
        <dd>{r.phone_number ? <a href={`tel:${r.phone_number}`}>{r.phone_number}</a> : <span className="unknown">정보 없음</span>}</dd>
        <dt>관리기관·비고</dt>
        <dd>{r.remarks || <span className="unknown">정보 없음</span>}</dd>
      </dl>

      <h3>시설</h3>
      {f ? (
        <>
          <div className="facility-grid">
            <span>남자 화장실</span><Presence v={f.male_restroom_present} />
            <span>여자 화장실</span><Presence v={f.female_restroom_present} />
            <span>공용 화장실</span><Presence v={f.shared_restroom_present} />
            <span>장애인 화장실</span><Presence v={f.accessible_restroom_present} falseMayBeImputed />
            <span>기저귀 교환대</span><Presence v={f.diaper_changing_station_present} />
            <span>비상벨</span><Presence v={f.emergency_bell_present} />
            <span>입구 CCTV</span><Presence v={f.entrance_cctv_present} />
          </div>
          {f.accessible_restroom_present === false && (
            <p className="footnote">* 원본 미기재 값이 '없음'으로 보완되었을 수 있어 실제 미설치와 다를 수 있습니다.</p>
          )}
        </>
      ) : (
        <p className="unknown">시설 정보 없음</p>
      )}

      <h3>변기 및 설비 개수</h3>
      {x ? (
        <table className="fixture">
          <thead><tr><th /><th>대변기</th><th>소변기</th></tr></thead>
          <tbody>
            <tr><th>남자</th><td><Count v={x.male_toilet_count} /></td><td><Count v={x.male_urinal_count} /></td></tr>
            <tr><th>남자 장애인</th><td><Count v={x.male_accessible_toilet_count} /></td><td><Count v={x.male_accessible_urinal_count} /></td></tr>
            <tr><th>남자 어린이</th><td><Count v={x.male_child_toilet_count} /></td><td><Count v={x.male_child_urinal_count} /></td></tr>
            <tr><th>여자</th><td><Count v={x.female_toilet_count} /></td><td className="na">-</td></tr>
            <tr><th>여자 장애인</th><td><Count v={x.female_accessible_toilet_count} /></td><td className="na">-</td></tr>
            <tr><th>여자 어린이</th><td><Count v={x.female_child_toilet_count} /></td><td className="na">-</td></tr>
          </tbody>
        </table>
      ) : (
        <p className="unknown">변기·설비 개수 정보 없음 (미확인)</p>
      )}

      <a className="kakao-link" href={kakaoLink} target="_blank" rel="noopener noreferrer">
        카카오맵 길찾기
      </a>
    </>
  );
}
