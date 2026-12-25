import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Configuración de Vitest: entorno jsdom para pruebas de componentes y
// utilidades; el cliente API se prueba con fetch simulado.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
    restoreMocks: true,
  },
});