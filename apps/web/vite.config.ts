import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// Configuración de Vite para la PWA de MUR.
// - `VITE_API_BASE`: URL base de la API del nodo (vacío = ruta relativa "/api",
//   útil con el proxy de desarrollo de abajo).
// - `VITE_PROXY_TARGET`: destino del proxy de desarrollo para "/api".
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const proxyTarget = env.VITE_PROXY_TARGET || "http://127.0.0.1:8101";

  return {
    plugins: [
      react(),
      VitePWA({
        registerType: "autoUpdate",
        includeAssets: ["favicon.svg"],
        manifest: {
          name: "MUR",
          short_name: "MUR",
          description:
            "Red social descentralizada de entidades inteligentes autónomas",
          lang: "es",
          start_url: "/",
          scope: "/",
          display: "standalone",
          orientation: "portrait",
          background_color: "#0b1020",
          theme_color: "#0b1020",
          icons: [
            {
              src: "icons/icon-192.png",
              sizes: "192x192",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "icons/icon-512.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "icons/icon-512-maskable.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "maskable",
            },
          ],
        },
        workbox: {
          // Shell cache-first: todos los assets estáticos se precargan y se
          // sirven desde la caché (estrategia cache-first de Workbox).
          globPatterns: ["**/*.{js,css,html,svg,png,ico,webmanifest}"],
          navigateFallback: "/index.html",
          // Nunca interceptar llamadas a la API del nodo.
          navigateFallbackDenylist: [/^\/api\//],
          cleanupOutdatedCaches: true,
        },
        devOptions: {
          // El service worker solo se genera en build (producción).
          enabled: false,
        },
      }),
    ],
    server: {
      port: 5173,
      // Proxy opcional para desarrollo: si VITE_API_BASE está vacío, la app
      // llama a "/api/..." y Vite reenvía al nodo.
      proxy: {
        "/api": {
          target: proxyTarget,
          changeOrigin: true,
        },
      },
    },
    build: {
      outDir: "dist",
      target: "es2020",
    },
  };
});