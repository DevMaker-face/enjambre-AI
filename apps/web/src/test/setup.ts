// Configuración de Vitest: matchers de jest-dom y limpieza de RTL.
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Asegura localStorage (jsdom lo provee; si falta, mock en memoria para
// que las pruebas del cliente API y utilidades funcionen en cualquier entorno).
if (typeof localStorage === "undefined") {
  const store: Record<string, string> = {};
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    get: () => ({
      getItem: (key: string) => store[key] ?? null,
      setItem: (key: string, value: string) => {
        store[key] = value;
      },
      removeItem: (key: string) => {
        delete store[key];
      },
      clear: () => {
        Object.keys(store).forEach((key) => delete store[key]);
      },
      get length(): number {
        return Object.keys(store).length;
      },
      key: (index: number) => Object.keys(store)[index] ?? null,
    }),
  });
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});