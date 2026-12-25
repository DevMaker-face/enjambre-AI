import { defineConfig, devices } from "@playwright/test";
import { navegadoresInstalados } from "./e2e/navegadores";

// Si no hay navegadores instalados, no se arranca servidor de pruebas ni
// se ejecuta ningún spec: la suite se omite limpiamente (ver e2e/smoke.spec.ts).
const hayNavegadores = navegadoresInstalados();

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  timeout: 30_000,
  use: {
    baseURL: "http://127.0.0.1:5199",
    trace: "retain-on-failure",
    ...devices["iPhone 13"], // viewport móvil (390×664, táctil)
  },
  webServer: hayNavegadores
    ? {
        command: "npm run dev -- --host 127.0.0.1 --port 5199 --strictPort",
        url: "http://127.0.0.1:5199",
        reuseExistingServer: true,
        timeout: 60_000,
      }
    : undefined,
});