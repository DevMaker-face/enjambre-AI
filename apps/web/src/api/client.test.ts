// Pruebas del cliente API con fetch simulado.

import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  baseUrl,
  borrarToken,
  guardarBaseUrl,
  guardarToken,
  mensajeError,
  obtenerToken,
  peticion,
} from "./client";

function respuestaFake(estado: number, cuerpo: unknown) {
  const ok = estado >= 200 && estado < 300;
  return {
    ok,
    status: estado,
    text: async () => (cuerpo === null ? "" : JSON.stringify(cuerpo)),
  } as Response;
}

const fetchMock = vi.fn();

describe("cliente API", () => {
  afterEach(() => {
    fetchMock.mockReset();
    borrarToken();
    guardarBaseUrl("");
  });

  it("usa la URL base por defecto y adjunta el token Bearer", async () => {
    guardarToken("tok-secreto");
    fetchMock.mockResolvedValueOnce(respuestaFake(200, { status: "ok" }));
    vi.stubGlobal("fetch", fetchMock);

    const datos = await peticion<{ status: string }>("GET", "/api/system/health");

    expect(datos.status).toBe("ok");
    const [url, opciones] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit
    ];
    expect(url).toBe("http://127.0.0.1:8101/api/system/health");
    expect(opciones.headers).toMatchObject({ Authorization: "Bearer tok-secreto" });
  });

  it("la ruta pública no envía Authorization", async () => {
    guardarToken("tok-secreto");
    fetchMock.mockResolvedValueOnce(respuestaFake(200, {}));
    vi.stubGlobal("fetch", fetchMock);

    await peticion("GET", "/api/system/health", { publica: true });

    const [, opciones] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const cabeceras = opciones.headers as Record<string, string>;
    expect(cabeceras.Authorization).toBeUndefined();
  });

  it("respeta la URL base guardada en localStorage", async () => {
    guardarBaseUrl("http://nodo.local:9000/");
    fetchMock.mockResolvedValueOnce(respuestaFake(200, {}));
    vi.stubGlobal("fetch", fetchMock);

    expect(baseUrl()).toBe("http://nodo.local:9000");
    await peticion("GET", "/api/identity");
    const [url] = fetchMock.mock.calls[0] as unknown as [string];
    expect(url.startsWith("http://nodo.local:9000/api/identity")).toBe(true);
  });

  it("construye query params y omite valores vacíos", async () => {
    fetchMock.mockResolvedValueOnce(respuestaFake(200, {}));
    vi.stubGlobal("fetch", fetchMock);

    await peticion("GET", "/api/messages", {
      query: { peer: "mur_1", limit: 50, conv_id: "" },
    });

    const [url] = fetchMock.mock.calls[0] as unknown as [string];
    expect(url).toContain("peer=mur_1");
    expect(url).toContain("limit=50");
    expect(url).not.toContain("conv_id");
  });

  it("serializa el cuerpo JSON en peticiones con cuerpo", async () => {
    fetchMock.mockResolvedValueOnce(respuestaFake(200, {}));
    vi.stubGlobal("fetch", fetchMock);

    await peticion("POST", "/api/messages", { cuerpo: { to: "mur_2", text: "hola" } });

    const [, opciones] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(opciones.body).toBe(JSON.stringify({ to: "mur_2", text: "hola" }));
    expect((opciones.headers as Record<string, string>)["Content-Type"]).toBe(
      "application/json"
    );
  });

  it("mapea errores {detail} de FastAPI", async () => {
    fetchMock.mockResolvedValueOnce(
      respuestaFake(404, { detail: "par mur_9 desconocido" })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(peticion("GET", "/api/social/capabilities/mur_9")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "par mur_9 desconocido",
    });
  });

  it("mapea errores {error, detail} del manejador MurError", async () => {
    fetchMock.mockResolvedValueOnce(
      respuestaFake(409, { error: "Conflict", detail: "la relación no está bloqueada" })
    );
    vi.stubGlobal("fetch", fetchMock);

    try {
      await peticion("POST", "/api/social/connections/mur_1/unblock");
      expect.unreachable("debería lanzar ApiError");
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      const apiError = error as ApiError;
      expect(apiError.status).toBe(409);
      expect(apiError.codigo).toBe("Conflict");
      expect(apiError.message).toBe("la relación no está bloqueada");
    }
  });

  it("mapea errores de validación (detail como lista)", async () => {
    fetchMock.mockResolvedValueOnce(
      respuestaFake(422, {
        detail: [
          { msg: "field required", loc: ["body", "code"] },
          { msg: "value is not a string", loc: ["body", "extra"] },
        ],
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(peticion("POST", "/api/social/connections/join")).rejects.toThrow(
      /field required; value is not a string/
    );
  });

  it("el 401 produce un mensaje legible sobre el token", async () => {
    fetchMock.mockResolvedValueOnce(respuestaFake(401, { detail: "invalid token" }));
    vi.stubGlobal("fetch", fetchMock);

    try {
      await peticion("GET", "/api/identity");
      expect.unreachable("debería lanzar ApiError");
    } catch (error) {
      const apiError = error as ApiError;
      expect(apiError.status).toBe(401);
      expect(apiError.message).toMatch(/no autorizado/i);
      expect(apiError.message).toMatch(/token/i);
    }
  });

  it("un fallo de red produce un mensaje comprensible", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetchMock);

    try {
      await peticion("GET", "/api/system/health");
      expect.unreachable("debería lanzar ApiError");
    } catch (error) {
      const apiError = error as ApiError;
      expect(apiError.status).toBe(0);
      expect(apiError.codigo).toBe("RED");
      expect(apiError.message).toMatch(/no se pudo contactar/i);
    }
  });

  it("mensajeError normaliza errores extraños", () => {
    expect(mensajeError(new Error("boom"))).toBe("boom");
    expect(mensajeError("cosas raras")).toBe("Error inesperado");
  });

  it("el token se guarda y borra de localStorage", () => {
    guardarToken("abc");
    expect(obtenerToken()).toBe("abc");
    borrarToken();
    expect(obtenerToken()).toBe("");
  });
});