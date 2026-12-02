import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      injectRegister: null, // src/main.jsx에서 직접 등록 (앱(Capacitor)에서는 등록하지 않음)
      includeAssets: ["icons/favicon.svg", "icons/apple-touch-icon.png"],
      manifest: {
        name: "급해요 - 버스에서 화장실 급할 때 하차 추천",
        short_name: "급해요",
        description: "버스에서 화장실이 급할 때, 어느 정류장에서 내려야 가장 빨리 화장실에 갈 수 있는지 추천합니다.",
        lang: "ko",
        start_url: "/",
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
        // 앱 화면(HTML/JS/CSS)만 캐시. API·카카오맵은 항상 네트워크 사용 (실시간 데이터)
        globPatterns: ["**/*.{js,css,html,svg,png}"],
        navigateFallbackDenylist: [/^\/api\//],
      },
    }),
  ],
  server: {
    port: 5173,
    // 개발 중에는 /api 요청을 Flask(5000)로 전달 -> CORS 설정 없이 동작
    proxy: { "/api": "http://127.0.0.1:5000" },
  },
});
