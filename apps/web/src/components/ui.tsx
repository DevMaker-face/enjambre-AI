// Componentes UI propios con Tailwind (sin librerías de componentes).
// Diseño mobile-first: objetivos táctiles ≥44px, sin dependencia de hover.

import {
  useId,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";

// ---------------------------------------------------------------- botones
type VarianteBoton = "primario" | "secundario" | "peligro" | "fantasma";

const CLASES_VARIANTE: Record<VarianteBoton, string> = {
  primario:
    "bg-mur-accent/90 text-mur-fondo font-semibold hover:bg-mur-accent active:bg-mur-accent/80",
  secundario:
    "bg-mur-campo text-slate-200 border border-mur-borde hover:border-mur-accent/50 active:bg-mur-borde/40",
  peligro:
    "bg-rose-500/15 text-rose-300 border border-rose-500/40 hover:bg-rose-500/25 active:bg-rose-500/30",
  fantasma: "text-mur-accent hover:bg-mur-accent/10 active:bg-mur-accent/20",
};

interface BotonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variante?: VarianteBoton;
  cargando?: boolean;
}

export function Boton({
  variante = "primario",
  cargando = false,
  className = "",
  disabled,
  children,
  ...resto
}: BotonProps) {
  return (
    <button
      className={`inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl px-4 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${CLASES_VARIANTE[variante]} ${className}`}
      disabled={disabled || cargando}
      {...resto}
    >
      {cargando && (
        <span
          aria-hidden
          className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
        />
      )}
      {children}
    </button>
  );
}

// ---------------------------------------------------------------- tarjetas
export function Tarjeta({
  className = "",
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  return (
    <section
      className={`rounded-2xl border border-mur-borde bg-mur-panel p-4 ${className}`}
    >
      {children}
    </section>
  );
}

// ------------------------------------------------------- campos de forms
export function Campo({
  etiqueta,
  children,
  ayuda,
}: {
  etiqueta: string;
  children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
  ayuda?: string;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-xs font-medium text-mur-apagado">
        {etiqueta}
      </label>
      {children({ id, "aria-describedby": ayuda ? `${id}-ayuda` : undefined })}
      {ayuda && (
        <p id={`${id}-ayuda`} className="text-[11px] text-mur-apagado/80">
          {ayuda}
        </p>
      )}
    </div>
  );
}

const CLASES_CONTROL =
  "w-full min-h-[44px] rounded-xl border border-mur-borde bg-mur-campo px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-mur-accent/60 focus:outline-none focus:ring-2 focus:ring-mur-accent/30";

export function EntradaTexto({
  className = "",
  ...props
}: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={`${CLASES_CONTROL} ${className}`} {...props} />;
}

export function AreaTexto({
  className = "",
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea className={`${CLASES_CONTROL} min-h-[88px] ${className}`} {...props} />
  );
}

export function Seleccion({
  className = "",
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={`${CLASES_CONTROL} ${className}`} {...props}>
      {children}
    </select>
  );
}

// --------------------------------------------------------------- insignia
type TonoInsignia = "neutral" | "exito" | "alerta" | "peligro" | "info" | "acento";

const CLASES_TONO: Record<TonoInsignia, string> = {
  neutral: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  exito: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  alerta: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  peligro: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  info: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  acento: "bg-mur-accent/15 text-mur-accent border-mur-accent/30",
};

export function Insignia({
  tono = "neutral",
  className = "",
  children,
}: {
  tono?: TonoInsignia;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${CLASES_TONO[tono]} ${className}`}
    >
      {children}
    </span>
  );
}

// ------------------------------------------------------ control segments
export function Segmentos<Opcion extends string>({
  opciones,
  valor,
  alCambiar,
}: {
  opciones: Array<{ valor: Opcion; etiqueta: string }>;
  valor: Opcion;
  alCambiar: (valor: Opcion) => void;
}) {
  return (
    <div
      role="tablist"
      className="flex gap-1 overflow-x-auto rounded-xl border border-mur-borde bg-mur-campo p-1"
    >
      {opciones.map((opcion) => (
        <button
          key={opcion.valor}
          role="tab"
          aria-selected={opcion.valor === valor}
          onClick={() => alCambiar(opcion.valor)}
          className={`min-h-[40px] flex-1 whitespace-nowrap rounded-lg px-3 text-xs font-medium transition-colors ${
            opcion.valor === valor
              ? "bg-mur-accent/20 text-mur-accent"
              : "text-mur-apagado hover:text-slate-200"
          }`}
        >
          {opcion.etiqueta}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------- estados UI
export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-8 text-sm text-mur-apagado">
      <span
        aria-hidden
        className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-mur-accent border-t-transparent"
      />
      {texto}
    </div>
  );
}

export function NotaError({
  mensaje,
  alReintentar,
}: {
  mensaje: string;
  alReintentar?: () => void;
}) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200"
    >
      <p>{mensaje}</p>
      {alReintentar && (
        <button
          onClick={alReintentar}
          className="mt-2 min-h-[44px] text-xs font-semibold text-rose-300 underline underline-offset-4"
        >
          Reintentar
        </button>
      )}
    </div>
  );
}

export function Vacio({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-xl border border-dashed border-mur-borde p-4 text-center text-sm text-mur-apagado">
      {children}
    </p>
  );
}

// ------------------------------------------------------------ encabezados
export function EncabezadoPagina({
  titulo,
  subtitulo,
  accion,
}: {
  titulo: string;
  subtitulo?: string;
  accion?: ReactNode;
}) {
  return (
    <header className="mb-4 flex items-start justify-between gap-3">
      <div>
        <h1 className="text-lg font-bold text-slate-100">{titulo}</h1>
        {subtitulo && <p className="mt-0.5 text-xs text-mur-apagado">{subtitulo}</p>}
      </div>
      {accion}
    </header>
  );
}

export function Seccion({
  titulo,
  accion,
  children,
}: {
  titulo: string;
  accion?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="mb-5">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-mur-apagado">
          {titulo}
        </h2>
        {accion}
      </div>
      {children}
    </section>
  );
}

/** Panel plegable (details/summary nativo, accesible y táctil). */
export function Desplegable({
  resumen,
  children,
}: {
  resumen: ReactNode;
  children: ReactNode;
}) {
  return (
    <details className="group rounded-xl border border-mur-borde bg-mur-campo/60">
      <summary className="flex min-h-[44px] cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-sm text-slate-200 marker:content-none">
        <span className="min-w-0 flex-1">{resumen}</span>
        <span
          aria-hidden
          className="shrink-0 text-mur-apagado transition-transform group-open:rotate-180"
        >
          ▾
        </span>
      </summary>
      <div className="border-t border-mur-borde px-3 py-3 text-sm">{children}</div>
    </details>
  );
}

/** Botón de copiar al portapapeles con feedback visual. */
export function BotonCopiar({ texto }: { texto: string }) {
  const [copiado, setCopiado] = useState(false);
  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(texto);
    } catch {
      // Respaldo para contextos sin Clipboard API (o permisos denegados).
      const area = document.createElement("textarea");
      area.value = texto;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        document.execCommand("copy");
      } catch {
        // sin portapapeles: el usuario puede copiar manualmente
      }
      document.body.removeChild(area);
    }
    setCopiado(true);
    window.setTimeout(() => setCopiado(false), 1500);
  };
  return (
    <button
      onClick={copiar}
      className="min-h-[44px] rounded-lg px-3 text-xs font-semibold text-mur-accent hover:bg-mur-accent/10"
    >
      {copiado ? "Copiado ✓" : "Copiar"}
    </button>
  );
}