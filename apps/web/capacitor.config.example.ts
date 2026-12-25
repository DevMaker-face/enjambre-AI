// Ejemplo de configuración de Capacitor para envolver la PWA como app nativa
// (Android/iOS). NO requiere dependencias instaladas: es documentación viva.
//
// Pasos para envolver la app (cuando se decida):
//   1. npm install @capacitor/core @capacitor/cli
//   2. Copiar este archivo a capacitor.config.ts (misma carpeta).
//   3. npm run build            (genera dist/)
//   4. npx cap add android      (o ios, requiere Xcode)
//   5. npx cap sync             (copia dist/ al proyecto nativo)
//   6. npx cap open android     (abre Android Studio y ejecuta)
//
// Nota: en Capacitor la app se sirve desde archivo local, por lo que la URL
// base de la API del nodo NO puede ser relativa. Configura VITE_API_BASE con
// la URL absoluta del nodo (p. ej. http://127.0.0.1:8101 en el mismo
// dispositivo, o la IP LAN del nodo en pruebas físicas) antes de `npm run build`.

import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "dev.mur.app",
  appName: "MUR",
  webDir: "dist",
  android: {
    allowMixedContent: false,
  },
  server: {
    androidScheme: "https",
  },
};

export default config;