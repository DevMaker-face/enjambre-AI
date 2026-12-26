// Componentes de interfaz tipo HUD: paneles con rejilla y esquinas, medidores
// radiales y barras segmentadas para el estado operativo del nodo.

import type { ReactNode } from "react";

export type TonoHud = "acento" | "exito" | "alerta" | "peligro" | "violeta";

const COLOR: Record<TonoHud, string> = {
  acento: "#22d3ee",
  exito: "#34d399",
  alerta: "#fbbf24",
  peligro: "#fb7185",
  violeta: "#a78bfa",
};

function limitar(valor: number, maximo: number): number {
  if (!Number.isFinite(valor) || !Number.isFinite(maximo) || maximo <= 0) return 0;
  return Math.max(0, Math.min(1, valor / maximo));
}

/** Panel con estética HUD: rejilla, esquinas marcadas y resplandor cian. */
export function PanelHud({
  titulo,
  insignia,
  className = "",
  children,
}: {
  titulo?: string;
  insignia?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section
      className={`relative overflow-hidden rounded-2xl border border-mur-accent/20 bg-gradient-to-b from-mur-panel to-mur-campo p-4 shadow-[0_0_36px_-14px_rgba(34,211,238,0.55)] ${className}`}
    >
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[linear-gradient(rgba(34,211,238,0.055)_1px,transparent_1px),linear-gradient(90deg,rgba(34,211,238,0.055)_1px,transparent_1px)] bg-[size:22px_22px]"
      />
      <span aria-hidden className="pointer-events-none absolute left-1.5 top-1.5 h-3.5 w-3.5 border-l-2 border-t-2 border-mur-accent/70" />
      <span aria-hidden className="pointer-events-none absolute right-1.5 top-1.5 h-3.5 w-3.5 border-r-2 border-t-2 border-mur-accent/70" />
      <span aria-hidden className="pointer-events-none absolute bottom-1.5 left-1.5 h-3.5 w-3.5 border-b-2 border-l-2 border-mur-accent/70" />
      <span aria-hidden className="pointer-events-none absolute bottom-1.5 right-1.5 h-3.5 w-3.5 border-b-2 border-r-2 border-mur-accent/70" />

      {titulo && (
        <div className="relative mb-3 flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.2em] text-mur-accent">
            <span aria-hidden className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-mur-accent" />
            {titulo}
          </h2>
          {insignia}
        </div>
      )}
      <div className="relative">{children}</div>
    </section>
  );
}

/** Medidor circular con anillo de progreso y valor central. */
export function MedidorRadial({
  valor,
  maximo = 1,
  etiqueta,
  texto,
  unidad,
  detalle,
  tono = "acento",
  tamano = 108,
}: {
  valor: number;
  maximo?: number;
  etiqueta: string;
  texto: string;
  unidad?: string;
  detalle?: string;
  tono?: TonoHud;
  tamano?: number;
}) {
  const pct = limitar(valor, maximo);
  const radio = 40;
  const circunferencia = 2 * Math.PI * radio;
  const color = COLOR[tono];
  return (
    <div className="flex min-w-0 flex-col items-center gap-1 text-center">
      <div className="relative" style={{ width: tamano, height: tamano }}>
        <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" aria-hidden>
          <circle cx="50" cy="50" r="47" fill="none" stroke="rgba(34,211,238,0.16)" strokeWidth="1.4" strokeDasharray="1.5 6" />
          <circle cx="50" cy="50" r={radio} fill="none" stroke="rgba(139,150,179,0.16)" strokeWidth="7" />
          <circle
            cx="50"
            cy="50"
            r={radio}
            fill="none"
            stroke={color}
            strokeWidth="7"
            strokeLinecap="round"
            strokeDasharray={`${circunferencia * pct} ${circunferencia}`}
            style={{ filter: `drop-shadow(0 0 5px ${color}aa)`, transition: "stroke-dasharray 600ms ease" }}
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="font-mono text-lg font-bold leading-none tabular-nums" style={{ color }}>
            {texto}
          </span>
          {unidad && (
            <span className="mt-1 text-[8px] uppercase tracking-[0.14em] text-mur-apagado">{unidad}</span>
          )}
        </div>
      </div>
      <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-300">{etiqueta}</p>
      {detalle && <p className="text-[10px] text-mur-apagado">{detalle}</p>}
    </div>
  );
}

/** Barra de progreso segmentada con etiqueta y valor. */
export function BarraHud({
  etiqueta,
  valor,
  maximo,
  texto,
  tono = "acento",
}: {
  etiqueta: string;
  valor: number;
  maximo: number;
  texto: string;
  tono?: TonoHud;
}) {
  const pct = limitar(valor, maximo);
  const color = COLOR[tono];
  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-2 text-[10px] uppercase tracking-[0.14em]">
        <span className="text-mur-apagado">{etiqueta}</span>
        <span className="font-mono text-slate-200">{texto}</span>
      </div>
      <div className="relative h-2 overflow-hidden rounded-full border border-mur-borde bg-mur-campo">
        <div
          className="h-full rounded-full"
          style={{
            width: `${pct * 100}%`,
            backgroundColor: color,
            boxShadow: `0 0 10px ${color}88`,
            transition: "width 600ms ease",
          }}
        />
        <div aria-hidden className="pointer-events-none absolute inset-0 flex justify-between">
          {Array.from({ length: 12 }).map((_, indice) => (
            <span key={indice} className="h-full w-px bg-mur-fondo/60" />
          ))}
        </div>
      </div>
    </div>
  );
}
