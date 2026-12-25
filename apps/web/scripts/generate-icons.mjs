#!/usr/bin/env node
/**
 * Genera los íconos PNG de la PWA (192×192, 512×512 y maskable 512×512)
 * sin dependencias externas: codifica el PNG a mano (zlib + CRC32).
 *
 * Diseño: fondo degradado cian→violeta con un motivo de red (tres nodos
 * unidos por aristas) en tinta oscura, coherente con el tema de la app.
 *
 * Uso: npm run icons
 */
import { deflateSync } from "node:zlib";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const aqui = dirname(fileURLToPath(import.meta.url));
const destino = join(aqui, "..", "public", "icons");

// ---------------------------------------------------------------- PNG
const TABLA_CRC = (() => {
  const tabla = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    tabla[n] = c >>> 0;
  }
  return tabla;
})();

function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) {
    c = TABLA_CRC[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}

function trozo(tipo, datos) {
  const cabecera = Buffer.alloc(8);
  cabecera.writeUInt32BE(datos.length, 0);
  cabecera.write(tipo, 4, "ascii");
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([Buffer.from(tipo, "ascii"), datos])), 0);
  return Buffer.concat([cabecera, datos, crc]);
}

function png(ancho, alto, rgba) {
  const firma = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(ancho, 0);
  ihdr.writeUInt32BE(alto, 4);
  ihdr[8] = 8; // profundidad de bits
  ihdr[9] = 6; // tipo de color: RGBA
  const filas = Buffer.alloc((ancho * 4 + 1) * alto);
  for (let y = 0; y < alto; y++) {
    const inicio = y * (ancho * 4 + 1);
    filas[inicio] = 0; // filtro: None
    rgba.copy(filas, inicio + 1, y * ancho * 4, (y + 1) * ancho * 4);
  }
  const idat = deflateSync(filas, { level: 9 });
  return Buffer.concat([
    firma,
    trozo("IHDR", ihdr),
    trozo("IDAT", idat),
    trozo("IEND", Buffer.alloc(0)),
  ]);
}

// ---------------------------------------------------------------- diseño
const CIAN = [34, 211, 238];
const VIOLETA = [139, 92, 246];
const TINTA = [11, 16, 32]; // #0b1020

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

function distanciaSegmento(px, py, ax, ay, bx, by) {
  const vx = bx - ax;
  const vy = by - ay;
  const wx = px - ax;
  const wy = py - ay;
  const largo2 = vx * vx + vy * vy;
  let t = largo2 > 0 ? (wx * vx + wy * vy) / largo2 : 0;
  t = clamp01(t);
  return Math.hypot(px - (ax + t * vx), py - (ay + t * vy));
}

function dibujar(tamano, { maskable = false } = {}) {
  const rgba = Buffer.alloc(tamano * tamano * 4);
  const radioEsquina = maskable ? 0 : tamano * 0.22;
  // Motivo de red: triángulo de tres nodos (fracciones del lienzo).
  const nodos = [
    [0.5, 0.3],
    [0.28, 0.66],
    [0.72, 0.66],
  ];
  const radioNodo = tamano * (maskable ? 0.06 : 0.075);
  const grosorLinea = tamano * (maskable ? 0.028 : 0.038);

  for (let y = 0; y < tamano; y++) {
    for (let x = 0; x < tamano; x++) {
      const px = x + 0.5;
      const py = y + 0.5;

      // Cobertura del fondo (rectángulo con esquinas redondeadas, con AA).
      let coberturaFondo = 1;
      if (radioEsquina > 0) {
        const qx = Math.max(Math.abs(px - tamano / 2) - (tamano / 2 - radioEsquina), 0);
        const qy = Math.max(Math.abs(py - tamano / 2) - (tamano / 2 - radioEsquina), 0);
        const d = Math.hypot(qx, qy) - radioEsquina;
        coberturaFondo = clamp01(0.5 - d);
      }
      if (coberturaFondo <= 0) continue;

      // Degradado diagonal cian → violeta.
      const t = clamp01((px / tamano + py / tamano) / 2);
      let r = CIAN[0] + (VIOLETA[0] - CIAN[0]) * t;
      let g = CIAN[1] + (VIOLETA[1] - CIAN[1]) * t;
      let b = CIAN[2] + (VIOLETA[2] - CIAN[2]) * t;

      // Motivo: nodos (círculos) y aristas (segmentos), en tinta.
      let coberturaMotivo = 0;
      for (const [fx, fy] of nodos) {
        const d = Math.hypot(px - fx * tamano, py - fy * tamano) - radioNodo;
        coberturaMotivo = Math.max(coberturaMotivo, clamp01(0.5 - d));
      }
      for (let i = 0; i < nodos.length; i++) {
        for (let j = i + 1; j < nodos.length; j++) {
          const [ax, ay] = nodos[i];
          const [bx, by] = nodos[j];
          const d =
            distanciaSegmento(px, py, ax * tamano, ay * tamano, bx * tamano, by * tamano) -
            grosorLinea / 2;
          coberturaMotivo = Math.max(coberturaMotivo, clamp01(0.5 - d));
        }
      }
      if (coberturaMotivo > 0) {
        const m = coberturaMotivo;
        r += (TINTA[0] - r) * m;
        g += (TINTA[1] - g) * m;
        b += (TINTA[2] - b) * m;
      }

      const off = (y * tamano + x) * 4;
      rgba[off] = Math.round(r);
      rgba[off + 1] = Math.round(g);
      rgba[off + 2] = Math.round(b);
      rgba[off + 3] = Math.round(255 * coberturaFondo);
    }
  }
  return png(tamano, tamano, rgba);
}

mkdirSync(destino, { recursive: true });
const archivos = [
  ["icon-192.png", dibujar(192)],
  ["icon-512.png", dibujar(512)],
  ["icon-512-maskable.png", dibujar(512, { maskable: true })],
];
for (const [nombre, datos] of archivos) {
  writeFileSync(join(destino, nombre), datos);
  console.log(`generado public/icons/${nombre} (${datos.length} bytes)`);
}