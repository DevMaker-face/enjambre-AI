// Pruebas de los helpers del puente con el nodo MUR embebido (NodoLocal).

import { describe, expect, it } from "vitest";
import { estaActivo, nodoLocalDisponible, urlNodoLocal } from "./nodoLocal";

describe("nodoLocal", () => {
  it("detecta el estado activo del nodo local", () => {
    expect(estaActivo(null)).toBe(false);
    expect(estaActivo(undefined)).toBe(false);
    expect(estaActivo({ activo: false, estado: "detenido" })).toBe(false);
    expect(estaActivo({ activo: true, estado: "activo" })).toBe(true);
  });

  it("normaliza la URL del nodo local", () => {
    expect(urlNodoLocal(null)).toBe("http://127.0.0.1:8101");
    expect(urlNodoLocal({ activo: true, estado: "activo" })).toBe("http://127.0.0.1:8101");
    expect(
      urlNodoLocal({ activo: true, estado: "activo", url: "http://127.0.0.1:9000/" })
    ).toBe("http://127.0.0.1:9000");
  });

  it("no está disponible fuera de la app Android", () => {
    expect(nodoLocalDisponible()).toBe(false);
  });
});
