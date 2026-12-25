import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "dev.mur.app",
  appName: "MUR",
  webDir: "dist",
  android: {
    allowMixedContent: false,
    buildOptions: {
      // Se llena en `npx cap open android` desde Android Studio.
      keystorePath: "",
      keystoreAlias: "",
    },
  },
  plugins: {
    SplashScreen: {
      launchShowDuration: 1500,
      backgroundColor: "#0b1020",
      androidSplashResourceName: "splash",
      androidScaleType: "CENTER_CROP",
      showSpinner: false,
    },
    StatusBar: {
      backgroundColor: "#0b1020",
      style: "DARK",
    },
    Keyboard: {
      resize: "body",
      style: "DARK",
    },
  },
  server: {
    androidScheme: "https",
    // En Android la app se sirve desde archivo local (file://), por lo que la
    // URL de la API del nodo DEBE ser absoluta. Configura VITE_API_BASE antes
    // de `npm run build` (p. ej. http://192.168.1.50:8101 para pruebas en LAN
    // con un dispositivo físico, o http://10.0.2.2:8101 si el nodo corre en
    // el emulador de Android en el mismo PC).
    cleartext: true,
  },
};

export default config;