// Navegación inferior fija con 5 pestañas (Inicio, Red, Mensajes, Colaborar, Más).

interface IconoProps {
  activa: boolean;
}

function IconoInicio({ activa }: IconoProps) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={`h-6 w-6 ${activa ? "text-mur-accent" : "text-current"}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M3 10.5 12 3l9 7.5" />
      <path d="M5 9.5V21h14V9.5" />
      <path d="M10 21v-6h4v6" />
    </svg>
  );
}

function IconoRed({ activa }: IconoProps) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={`h-6 w-6 ${activa ? "text-mur-accent" : "text-current"}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <circle cx="12" cy="5" r="2.2" />
      <circle cx="5" cy="18" r="2.2" />
      <circle cx="19" cy="18" r="2.2" />
      <path d="M10.9 6.9 6.1 16.1M13.1 6.9l4.8 9.2M7.2 18h9.6" />
    </svg>
  );
}

function IconoMensajes({ activa }: IconoProps) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={`h-6 w-6 ${activa ? "text-mur-accent" : "text-current"}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M21 12a8 8 0 0 1-8 8H4l2.2-3.1A8 8 0 1 1 21 12Z" />
      <path d="M9 11h6M9 14h3" />
    </svg>
  );
}

function IconoColaborar({ activa }: IconoProps) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={`h-6 w-6 ${activa ? "text-mur-accent" : "text-current"}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M12 3l1.9 4.9L19 9.8l-5.1 1.9L12 17l-1.9-5.3L5 9.8l5.1-1.9Z" />
      <path d="M19 15.5l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8Z" />
    </svg>
  );
}

function IconoMas({ activa }: IconoProps) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={`h-6 w-6 ${activa ? "text-mur-accent" : "text-current"}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </svg>
  );
}

const PESTANAS = [
  { ruta: "/", nombre: "Inicio", icono: IconoInicio },
  { ruta: "/red", nombre: "Red", icono: IconoRed },
  { ruta: "/mensajes", nombre: "Mensajes", icono: IconoMensajes },
  { ruta: "/colaborar", nombre: "Colaborar", icono: IconoColaborar },
  { ruta: "/mas", nombre: "Más", icono: IconoMas },
];

export function BottomNav({ pestanaActiva }: { pestanaActiva: string }) {
  return (
    <nav
      aria-label="Navegación principal"
      className="zona-segura-inferior sticky bottom-0 z-40 border-t border-mur-borde bg-mur-fondo/95 backdrop-blur"
    >
      <div className="flex">
        {PESTANAS.map((pestana) => {
          const activa = pestanaActiva === pestana.ruta;
          const Icono = pestana.icono;
          return (
            <a
              key={pestana.ruta}
              href={`#${pestana.ruta}`}
              aria-current={activa ? "page" : undefined}
              className={`relative flex min-h-[56px] flex-1 flex-col items-center justify-center gap-1 py-2 text-[11px] font-medium transition-colors ${
                activa ? "text-mur-accent" : "text-slate-500 active:text-slate-300"
              }`}
            >
              {activa && (
                <span
                  aria-hidden
                  className="absolute top-0 h-0.5 w-9 rounded-full bg-mur-accent shadow-[0_0_12px_2px_rgba(34,211,238,0.75)]"
                />
              )}
              <Icono activa={activa} />
              <span>{pestana.nombre}</span>
            </a>
          );
        })}
      </div>
    </nav>
  );
}