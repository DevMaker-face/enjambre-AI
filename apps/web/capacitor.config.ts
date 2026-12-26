import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "dev.mur.app",
  appName: "MUR",
  webDir: "dist",
  android: {
    // La app se sirve desde https://localhost y habla con el nodo por http://<LAN>:8101.
    // Sin esto el WebView bloquea las peticiones como "mixed content".
    allowMixedContent: true,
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
    // La app se sirve desde http://localhost: el nodo habla HTTP plano en la LAN y,
    // desde un origen http, el WebView no bloquea las peticiones por "mixed content".
    androidScheme: "http",
    cleartext: true,
    // En Android la app se sirve desde archivo local (file://), por lo que la
    // URL de la API del nodo DEBE ser absoluta. Configura VITE_API_BASE antes
    // de `npm run build` (p. ej. http://192.168.1.50:8101 para pruebas en LAN
    // con un dispositivo físico, o http://10.0.2.2:8101 si el nodo corre en
    // el emulador de Android en el mismo PC).
    cleartext: true,
  },
};

export default config;