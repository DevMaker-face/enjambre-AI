// Pruebas de utilidades de formato.

import { describe, expect, it } from "vitest";
import {
  duracion,
  esObjetivoTerminal,
  esTareaTerminal,
  etiquetaEstado,
  etiquetaEvento,
  fechaCorta,
  idCorto,
  nombrePar,
  tiempoRelativo,
} from "./format";

describe("fechas", () => {
  it("formatea fechas ISO en español", () => {
    expect(fechaCorta("2026-12-24T12:00:00Z")).toMatch(/dic/i);
    expect(fechaCorta("2026-12-24T12:00:00Z")).toMatch(/2026/);
  });

  it("devuelve guion para valores vacíos o inválidos", () => {
    expect(fechaCorta("")).toBe("—");
    expect(fechaCorta(null)).toBe("—");
    expect(fechaCorta("no-es-fecha")).toBe("—");
  });
});

describe("tiempo relativo", () => {
  const ahora = new Date("2026-12-24T12:00:00Z").getTime();

  it("calcula segundos, minutos y horas", () => {
    expect(tiempoRelativo("2026-12-24T11:59:30Z", ahora)).toBe("hace 30 s");
    expect(tiempoRelativo("2026-12-24T11:55:00Z", ahora)).toBe("hace 5 min");
    expect(tiempoRelativo("2026-12-24T10:00:00Z", ahora)).toBe("hace 2 h");
    expect(tiempoRelativo("2026-12-23T12:00:00Z", ahora)).toBe("hace 1 d");
  });

  it("el presente y el futuro se muestran como 'ahora'", () => {
    expect(tiempoRelativo("2026-12-24T11:59:55Z", ahora)).toBe("ahora");
    expect(tiempoRelativo("2026-12-24T12:05:00Z", ahora)).toBe("ahora");
  });
});

describe("duración", () => {
  it("formatea segundos, minutos, horas y días", () => {
    expect(duracion(45)).toBe("45 s");
    expect(duracion(125)).toBe("2 min 5 s");
    expect(duracion(120)).toBe("2 min");
    expect(duracion(7300)).toBe("2 h 1 min");
    expect(duracion(90000)).toBe("1 d 1 h");
  });

  it("valores no válidos devuelve guion", () => {
    expect(duracion(-1)).toBe("—");
    expect(duracion(Number.NaN)).toBe("—");
  });
});

describe("identificadores", () => {
  it("acorta ids largos y conserva los cortos", () => {
    expect(idCorto("abcdef123456")).toBe("abcdef12…");
    expect(idCorto("abc")).toBe("abc");
    expect(idCorto("")).toBe("—");
  });
});

describe("estados", () => {
  it("traduce estados conocidos al español", () => {
    expect(etiquetaEstado("CONNECTED")).toBe("Conectado");
    expect(etiquetaEstado("RUNNING")).toBe("En curso");
    expect(etiquetaEstado("established")).toBe("Establecida");
  });

  it("los estados desconocidos se muestran tal cual", () => {
    expect(etiquetaEstado("ESTADO_RARO")).toBe("ESTADO_RARO");
    expect(etiquetaEstado("")).toBe("—");
  });

  it("identifica estados terminales", () => {
    expect(esTareaTerminal("COMPLETED")).toBe(true);
    expect(esTareaTerminal("FAILED")).toBe(true);
    expect(esTareaTerminal("RUNNING")).toBe(false);
    expect(esObjetivoTerminal("CANCELLED")).toBe(true);
    expect(esObjetivoTerminal("RUNNING")).toBe(false);
  });
});

describe("eventos y pares", () => {
  it("etiqueta eventos conocidos y normaliza los desconocidos", () => {
    expect(etiquetaEvento("goal.created")).toBe("Objetivo creado");
    expect(etiquetaEvento("algo.nuevo")).toBe("algo nuevo");
  });

  it("nombrePar usa el perfil si existe", () => {
    expect(nombrePar("mur_123456789", { name: "Atlas" })).toBe("Atlas");
    expect(nombrePar("mur_123456789", null)).toBe("mur_1234…");
    expect(nombrePar("mur_123456789", { name: "  " })).toBe("mur_1234…");
  });
});