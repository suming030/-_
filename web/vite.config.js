import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { copyFileSync, existsSync, mkdirSync, readdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

// GitHub Pages 주소: https://suming030.github.io/<저장소 이름>/
const PAGES_BASE = "/-_/";
const MOCK_DATA = resolve(__dirname, "../backend/mock_data");
const ROUTE_PATHS = resolve(__dirname, "../backend/route_paths"); // 버스 노선 실제 도로 경로

/** Pages 빌드: 서버 대신 쓸 데이터(엑셀 변환 JSON)를 사이트에 함께 넣는다 */
function bundleMockData() {
  return {
    name: "bundle-mock-data",
    apply: "build",
    closeBundle() {
      const out = resolve(__dirname, "dist-pages");
      mkdirSync(resolve(out, "data"), { recursive: true });
      for (const f of readdirSync(MOCK_DATA).filter((n) => n.endsWith(".json"))) {
        copyFileSync(resolve(MOCK_DATA, f), resolve(out, "data", f));
      }
      if (existsSync(ROUTE_PATHS)) {
        mkdirSync(resolve(out, "data", "route_paths"), { recursive: true });
        for (const f of readdirSync(ROUTE_PATHS).filter((n) => n.endsWith(".json"))) {
          copyFileSync(resolve(ROUTE_PATHS, f), resolve(out, "data", "route_paths", f));
        }
      }
      writeFileSync(resolve(out, ".nojekyll"), ""); // '_meta.json' 같은 _ 파일을 숨기지 않게
    },
  };
}

export default defineConfig(({ mode }) => {
  const pages = mode === "pages";
  return {
    base: pages ? PAGES_BASE : "/",
    define: pages ? { "import.meta.env.VITE_STATIC": JSON.stringify("1") } : {},
    build: pages ? { outDir: "dist-pages" } : {},
    plugins: [
      react(),
      pages && bundleMockData(),
      VitePWA({
        registerType: "autoUpdate",
        injectRegister: null, // src/main.jsx에서 직접 등록 (앱(Capacitor)에서는 등록하지 않음)
        includeAssets: ["icons/favicon.svg", "icons/apple-touch-icon.png"],
        manifest: {
          name: "급할지도 - 버스에서 화장실 급할 때 하차 추천",
          short_name: "급할지도",
          description: "버스에서 화장실이 급할 때, 어느 정류장에서 내려야 가장 빨리 화장실에 갈 수 있는지 추천합니다.",
          lang: "ko",
          start_url: ".",
          scope: ".",
          display: "standalone",
          background_color: "#ffffff",
          theme_color: "#ffffff",
          icons: [
            { src: "icons/icon-192.png", sizes: "192x192", type: "image/png" },
            { src: "icons/icon-512.png", sizes: "512x512", type: "image/png" },
            { src: "icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
          ],
        },
        workbox: {
          // 앱 화면(HTML/JS/CSS)만 캐시. API·카카오맵·데이터는 네트워크 사용
          globPatterns: ["**/*.{js,css,html,svg,png}"],
          navigateFallbackDenylist: [/^\/api\//],
        },
      }),
    ].filter(Boolean),
    server: {
      port: 5173,
      // 개발 중에는 /api 요청을 Flask(5000)로 전달 -> CORS 설정 없이 동작
      proxy: { "/api": "http://127.0.0.1:5000" },
    },
  };
});
