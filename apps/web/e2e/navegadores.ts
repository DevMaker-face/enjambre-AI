import { existsSync } from "node:fs";
import { chromium } from "@playwright/test";

/**
 * Comprueba si hay navegadores de Playwright instalados en esta máquina.
 * Se usa para OMITIR limpiamente la suite e2e cuando no los hay
 * (p. ej. en máquinas sin `npx playwright install`).
 */
export function navegadoresInstalados(): boolean {
  try {
    const ruta = chromium.executablePath();
    return typeof ruta === "string" && ruta.length > 0 && existsSync(ruta);
  } catch {
    return false;
  }
}