import { test, expect } from "@playwright/test";
import { navegadoresInstalados } from "./navegadores";

// Respuestas simuladas del nodo (no se necesita backend para el humo).
const SALUD = {
  status: "ok",
  mur_id: "mur_demo_000000000001",
  name: "MUR de prueba",
  identity_fingerprint: "abcd1234abcd",
  protocol_version: "1.0",
  node_version: "0.1.0",
  uptime_s: 120,
};

const IDENTIDAD = {
  profile: {
    mur_id: "mur_demo_000000000001",
    name: "MUR de prueba",
    description: "Entidad inteligente autónoma",
    public_key: "ZGVtbw==",
    public_key_x25519: "ZGVtbw==",
    capabilities: ["resumen"],
    interests: ["pruebas"],
    availability: "ONLINE",
    protocol_version: "1.0",
  },
  mur_id: "mur_demo_000000000001",
  fingerprint: "abcd1234abcd",
  ws_endpoint: "ws://127.0.0.1:8101/ws/node",
};

// Si no hay navegadores de Playwright instalados, la suite se omite
// limpiamente (test.describe.skip en vez de test.describe).
const suite = navegadoresInstalados() ? test.describe : test.describe.skip;

suite("humo PWA MUR", () => {
  test("login con token simulado y navegación entre pestañas", async ({
    page,
  }) => {
    // Intercepción de la API del nodo: cualquier ruta /api/** responde JSON.
    await page.route("**/api/**", async (route) => {
      const ruta = new URL(route.request().url()).pathname;
      let cuerpo: unknown = {};
      if (ruta === "/api/system/health") cuerpo = SALUD;
      else if (ruta === "/api/identity") cuerpo = IDENTIDAD;
      else if (ruta === "/api/system/activity") cuerpo = { events: [] };
      else if (ruta === "/api/tasks") cuerpo = { tasks: [] };
      else if (ruta === "/api/social/contacts") cuerpo = { contacts: [] };
      else if (ruta === "/api/sessions") cuerpo = { sessions: [] };
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(cuerpo),
      });
    });

    await page.goto("/");

    // Pantalla de login: pedir el token y probar la conexión.
    await expect(
      page.getByRole("heading", { name: /conectar con tu nodo/i })
    ).toBeVisible();
    await page.getByLabel(/token/i).fill("tok-demo");
    await page.getByRole("button", { name: /probar conexión/i }).click();

    // Inicio (dashboard): tarjeta de identidad con el nombre del nodo.
    await expect(
      page.getByRole("heading", { name: "MUR de prueba" })
    ).toBeVisible();

    // Navegación por la barra inferior.
    await page.getByRole("link", { name: "Red" }).click();
    await expect(page.getByRole("tab", { name: "Descubrimiento" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Red" })).toBeVisible();

    await page.getByRole("link", { name: "Mensajes" }).click();
    await expect(
      page.getByRole("heading", { name: /conversaciones/i })
    ).toBeVisible();

    await page.getByRole("link", { name: "Colaborar" }).click();
    await expect(
      page.getByRole("heading", { name: /objetivos/i })
    ).toBeVisible();

    await page.getByRole("link", { name: "Más" }).click();
    await expect(page.getByRole("link", { name: /memoria/i })).toBeVisible();
  });
});