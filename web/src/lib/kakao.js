/* 카카오맵 SDK 로더 + 지도 그리기 도우미 */
import { useEffect } from "react";

let loading = null;

export function loadKakao() {
  if (loading) return loading;
  const key = import.meta.env.VITE_KAKAO_JS_KEY;
  loading = new Promise((resolve, reject) => {
    if (!key) {
      reject(new Error("카카오 키가 없습니다. web/.env 파일의 VITE_KAKAO_JS_KEY를 설정하세요."));
      return;
    }
    if (window.kakao?.maps) {
      window.kakao.maps.load(() => resolve(window.kakao));
      return;
    }
    const s = document.createElement("script");
    s.src = `https://dapi.kakao.com/v2/maps/sdk.js?appkey=${key}&autoload=false`;
    s.onload = () =>
      window.kakao?.maps
        ? window.kakao.maps.load(() => resolve(window.kakao))
        : reject(new Error("카카오맵 SDK 초기화 실패"));
    // 앱(WebView)에서 실패하면 대부분 '도메인 미등록' -> 현재 주소를 보여줘서 등록할 값을 알 수 있게 함
    s.onerror = () =>
      reject(new Error(`카카오맵을 불러오지 못했습니다. 카카오 콘솔에 이 주소를 등록했는지 확인하세요: ${location.origin}`));
    document.head.appendChild(s);
  });
  return loading;
}

/** 지도 위 요소(마커·선·원)를 React 상태에 맞춰 그리고, 상태가 바뀌면 지운다. */
export function useOverlays(map, build, deps) {
  useEffect(() => {
    if (!map || !window.kakao) return undefined;
    const items = (build(window.kakao) || []).filter(Boolean);
    items.forEach((o) => o.setMap(map));
    return () => items.forEach((o) => o.setMap(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, ...deps]);
}

export const latLng = (p) => new window.kakao.maps.LatLng(p.latitude ?? p.lat, p.longitude ?? p.lng);

/** HTML 요소로 만든 마커 (CustomOverlay) */
export function htmlMarker(point, { className, html, title, onClick, z = 1, yAnchor = 1 }) {
  const el = document.createElement(onClick ? "button" : "div");
  el.className = className;
  el.innerHTML = html ?? "";
  if (title) el.title = title;
  if (onClick) {
    el.type = "button";
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      onClick();
    });
  }
  return new window.kakao.maps.CustomOverlay({ position: latLng(point), content: el, yAnchor, zIndex: z });
}

export function line(points, opts = {}) {
  if (!points || points.length < 2) return null;
  return new window.kakao.maps.Polyline({
    path: points.map(latLng),
    strokeWeight: 4,
    strokeColor: "#2563eb",
    strokeOpacity: 0.9,
    strokeStyle: "solid",
    ...opts,
  });
}

/** 지도 위를 덮는 화면 요소(바텀시트·왼쪽 패널·상단 버튼)의 크기. App이 갱신한다. */
export const mapInsets = { top: 0, right: 0, bottom: 0, left: 0 };

export function fitTo(map, points, pad = 40) {
  if (!map || !points?.length) return;
  const pts = points.filter(Boolean);
  if (pts.length === 1) {
    map.setLevel(4);
    map.setCenter(latLng(pts[0]));
    return;
  }
  const b = new window.kakao.maps.LatLngBounds();
  pts.forEach((p) => b.extend(latLng(p)));
  const i = mapInsets;
  map.setBounds(b, pad + i.top, pad + i.right, pad + i.bottom, pad + i.left);
}

/** 화면에 넣을 텍스트 이스케이프 (CustomOverlay는 innerHTML을 쓰므로 필요) */
export const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
