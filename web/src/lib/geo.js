/* 현재 위치: 앱(Capacitor)은 네이티브 권한 요청, 웹은 브라우저 위치 API */
import { Capacitor } from "@capacitor/core";
import { Geolocation } from "@capacitor/geolocation";

const OPTIONS = { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 };

export async function getCurrentPosition() {
  if (Capacitor.isNativePlatform()) {
    let perm = await Geolocation.checkPermissions();
    if (perm.location !== "granted") perm = await Geolocation.requestPermissions();
    if (perm.location !== "granted") {
      throw new Error("위치 권한이 꺼져 있습니다. 휴대폰 설정 > 앱 > 하차추천 > 권한에서 위치를 허용해 주세요.");
    }
    const p = await Geolocation.getCurrentPosition(OPTIONS);
    return { lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy };
  }

  if (!("geolocation" in navigator)) throw new Error("이 브라우저는 위치 기능을 지원하지 않습니다.");
  if (!window.isSecureContext) throw new Error("위치는 https 주소나 localhost에서만 사용할 수 있습니다.");
  return new Promise((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }),
      (e) =>
        reject(
          new Error(
            e.code === 1
              ? "위치 권한이 거부되었습니다. 주소창 왼쪽 자물쇠 아이콘에서 위치를 허용해 주세요."
              : e.code === 3
                ? "위치 확인 시간이 초과되었습니다. 다시 시도해 주세요."
                : "현재 위치를 확인할 수 없습니다.",
          ),
        ),
      OPTIONS,
    );
  });
}

/** 위치 계속 받기 (버스가 움직이는 동안 추측을 갱신). 반환값: 멈추는 함수 */
export async function watchPosition(onPos, onError) {
  if (Capacitor.isNativePlatform()) {
    let perm = await Geolocation.checkPermissions();
    if (perm.location !== "granted") perm = await Geolocation.requestPermissions();
    if (perm.location !== "granted") throw new Error("위치 권한이 꺼져 있습니다. 휴대폰 설정에서 위치를 허용해 주세요.");
    const id = await Geolocation.watchPosition({ enableHighAccuracy: true, timeout: 15000, maximumAge: 3000 }, (p, err) => {
      if (err) onError?.(err);
      else if (p) onPos({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy });
    });
    return () => Geolocation.clearWatch({ id });
  }
  if (!("geolocation" in navigator)) throw new Error("이 브라우저는 위치 기능을 지원하지 않습니다.");
  if (!window.isSecureContext) throw new Error("위치는 https 주소나 localhost에서만 사용할 수 있습니다.");
  const id = navigator.geolocation.watchPosition(
    (p) => onPos({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }),
    (e) => onError?.(new Error(e.code === 1 ? "위치 권한이 거부되었습니다. 주소창 왼쪽 자물쇠 아이콘에서 위치를 허용해 주세요." : "현재 위치를 확인할 수 없습니다.")),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 3000 },
  );
  return () => navigator.geolocation.clearWatch(id);
}

/** 시연 모드: 실제 노선 정류장을 따라 움직이는 가짜 위치 (교실에서 버스를 탈 수 없으므로) */
export function simulateRide(stops, { fromSeq, toSeq, stepMs = 1500, stepsPerStop = 4 }, onPos) {
  const seg = stops.filter((s) => s.stop_sequence >= fromSeq && s.stop_sequence <= toSeq);
  const path = [];
  for (let i = 0; i < seg.length - 1; i++) {
    for (let k = 0; k < stepsPerStop; k++) {
      const f = k / stepsPerStop;
      path.push({
        lat: seg[i].latitude + (seg[i + 1].latitude - seg[i].latitude) * f,
        lng: seg[i].longitude + (seg[i + 1].longitude - seg[i].longitude) * f,
        accuracy: 10,
      });
    }
  }
  if (seg.length) path.push({ lat: seg.at(-1).latitude, lng: seg.at(-1).longitude, accuracy: 10 });
  let i = 0;
  onPos(path[i++]);
  const t = setInterval(() => {
    if (i >= path.length) return clearInterval(t);
    onPos(path[i++]);
  }, stepMs);
  return () => clearInterval(t);
}

/** 두 좌표 사이 직선거리(m) — ST_Distance_Sphere와 같은 지구 반지름 */
export function distanceM(a, b) {
  const R = 6370986;
  const toRad = (d) => (d * Math.PI) / 180;
  const la1 = toRad(a.latitude ?? a.lat), la2 = toRad(b.latitude ?? b.lat);
  const dLa = la2 - la1, dLo = toRad((b.longitude ?? b.lng) - (a.longitude ?? a.lng));
  const h = Math.sin(dLa / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin(dLo / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}
