// Más (ajustes): menú y subrutas de memoria, conocimiento, proveedores,
// gobernanza y seguridad.

import { Boton, Tarjeta } from "../components/ui";
import { PanelHud } from "../components/Hud";
import { NodoLocalPanel } from "../components/NodoLocalPanel";
import { nodoLocalDisponible } from "../api/nodoLocal";
import { MemoryPage } from "./more/MemoryPage";
import { KnowledgePage } from "./more/KnowledgePage";
import { ProvidersPage } from "./more/ProvidersPage";
import { GovernancePage } from "./more/GovernancePage";
import { SecurityPage } from "./more/SecurityPage";

const ENTRADAS = [
  {
    ruta: "/mas/memoria",
    titulo: "Memoria",
    descripcion: "Recuerdos del MUR por categoría, búsqueda y borrado",
    icono: "🧠",
  },
  {
    ruta: "/mas/conocimiento",
    titulo: "Conocimiento",
    descripcion: "Publicar, buscar y compartir conocimiento",
    icono: "📚",
  },
  {
    ruta: "/mas/proveedores",
    titulo: "Proveedores",
    descripcion: "Modelos/LLMs, pruebas y presupuesto de uso",
    icono: "🔌",
  },
  {
    ruta: "/mas/gobernanza",
    titulo: "Gobernanza",
    descripcion: "Políticas, herramientas y chequeos",
    icono: "⚖️",
  },
  {
    ruta: "/mas/seguridad",
    titulo: "Seguridad",
    descripcion: "Incidentes, exportar e importar identidad",
    icono: "🛡️",
  },
];

export function MorePage({
  ruta,
  alDesconectar,
}: {
  ruta: string;
  alDesconectar: () => void;
}) {
  if (ruta === "/mas/memoria") return <MemoryPage />;
  if (ruta === "/mas/conocimiento") return <KnowledgePage />;
  if (ruta === "/mas/proveedores") return <ProvidersPage />;
  if (ruta === "/mas/gobernanza") return <GovernancePage />;
  if (ruta === "/mas/seguridad") return <SecurityPage />;

  return (
    <div>
      <header className="mb-4">
        <h1 className="text-lg font-bold text-slate-100">Más</h1>
        <p className="mt-0.5 text-xs text-mur-apagado">Ajustes del nodo y la identidad</p>
      </header>

      <nav className="flex flex-col gap-2">
        {ENTRADAS.map((entrada) => (
          <a
            key={entrada.ruta}
            href={`#${entrada.ruta}`}
            className="flex min-h-[64px] items-center gap-3 rounded-2xl border border-mur-borde bg-mur-panel p-3 active:bg-mur-campo"
          >
            <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-mur-campo text-lg">
              {entrada.icono}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium text-slate-200">{entrada.titulo}</span>
              <span className="block truncate text-[11px] text-mur-apagado">
                {entrada.descripcion}
              </span>
            </span>
            <span aria-hidden className="text-mur-apagado">
              ›
            </span>
          </a>
        ))}
      </nav>

      {nodoLocalDisponible() && (
        <PanelHud titulo="Nodo en este móvil" className="mt-5">
          <NodoLocalPanel modo="ajustes" />
        </PanelHud>
      )}

      <Tarjeta className="mt-5">
        <p className="mb-3 text-xs text-mur-apagado">
          La sesión se cierra en este dispositivo. El nodo y sus claves no se ven afectados.
        </p>
        <Boton variante="peligro" onClick={alDesconectar} className="w-full">
          Cerrar sesión
        </Boton>
      </Tarjeta>

      <p className="mt-6 text-center text-[11px] text-mur-apagado/60">
        MUR Web 0.1.0 · PWA para nodos MUR
      </p>
    </div>
  );
}