// Inicio (dashboard): identidad, estado operativo, actividad, tareas y contactos.

import { actualizarIdentidad, listarContactos, listarSesiones, listarTareas, obtenerActividad, obtenerIdentidad, obtenerSalud } from "../api/mur";
import type { Tarea } from "../api/types";
import { IdentityCard } from "../components/IdentityCard";
import { Insignia, NotaError, Seccion, Tarjeta, Vacio } from "../components/ui";
import { navegar } from "../hooks/useHashRuta";
import { usePolling } from "../hooks/usePolling";
import { duracion, esTareaTerminal, etiquetaEvento, idCorto, nombrePar, tiempoRelativo } from "../lib/format";

function Estadistica({ etiqueta, valor, tono }: { etiqueta: string; valor: string; tono?: "exito" | "alerta" | "peligro" }) {
  const color =
    tono === "exito" ? "text-emerald-300" : tono === "alerta" ? "text-amber-300" : tono === "peligro" ? "text-rose-300" : "text-slate-100";
  return (
    <div className="rounded-xl border border-mur-borde bg-mur-campo p-3">
      <p className="text-[11px] text-mur-apagado">{etiqueta}</p>
      <p className={`mt-1 truncate text-base font-bold ${color}`}>{valor}</p>
    </div>
  );
}

export function HomePage() {
  const salud = usePolling(obtenerSalud, 5000);
  const identidad = usePolling(obtenerIdentidad, 20000);
  const sesiones = usePolling(listarSesiones, 5000);
  const tareas = usePolling(() => listarTareas({ limit: 50 }), 4000);
  const actividad = usePolling(() => obtenerActividad(15), 4000);
  const contactos = usePolling(listarContactos, 10000);

  const tareasActivas: Tarea[] = (tareas.datos?.tasks ?? []).filter(
    (tarea) => !esTareaTerminal(tarea.status)
  );
  const sesionesEstablecidas = (sesiones.datos?.sessions ?? []).filter(
    (sesion) => sesion.state === "established"
  ).length;
  const listaContactos = contactos.datos?.contacts ?? [];

  return (
    <div>
      <IdentityCard
        identidad={
          identidad.datos ?? {
            profile: {
              mur_id: "",
              name: "Conectando…",
              description: "",
              public_key: "",
              capabilities: [],
              interests: [],
              availability: "OFFLINE",
            },
            mur_id: "",
            fingerprint: "…",
            ws_endpoint: "",
          }
        }
        alGuardar={async (cambios) => {
          await actualizarIdentidad(cambios);
          identidad.refrescar();
        }}
      />

      <div className="mt-5">
        <Seccion titulo="Estado operativo">
          {salud.error ? (
            <NotaError mensaje={salud.error} alReintentar={salud.refrescar} />
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <Estadistica
                etiqueta="Nodo"
                valor={salud.datos?.status === "ok" ? "En línea" : salud.datos ? salud.datos.status : "…"}
                tono={salud.datos?.status === "ok" ? "exito" : "alerta"}
              />
              <Estadistica
                etiqueta="Antigüedad"
                valor={salud.datos ? duracion(salud.datos.uptime_s) : "…"}
              />
              <Estadistica
                etiqueta="Sesiones activas"
                valor={sesiones.datos ? String(sesionesEstablecidas) : "…"}
                tono={sesionesEstablecidas > 0 ? "exito" : undefined}
              />
              <Estadistica
                etiqueta="Tareas activas"
                valor={tareas.datos ? String(tareasActivas.length) : "…"}
              />
              <Estadistica
                etiqueta="Contactos"
                valor={contactos.datos ? String(listaContactos.length) : "…"}
              />
              <Estadistica
                etiqueta="Versión nodo"
                valor={salud.datos?.node_version ?? "…"}
              />
            </div>
          )}
        </Seccion>
      </div>

      <Seccion
        titulo="Tareas activas"
        accion={
          <button
            onClick={() => navegar("/colaborar")}
            className="min-h-[44px] text-xs font-semibold text-mur-accent"
          >
            Ver todas
          </button>
        }
      >
        {tareas.error && <NotaError mensaje={tareas.error} alReintentar={tareas.refrescar} />}
        {!tareas.error && tareasActivas.length === 0 && tareas.datos && (
          <Vacio>No hay tareas en ejecución.</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {tareasActivas.slice(0, 5).map((tarea) => (
            <Tarjeta key={tarea.id} className="flex items-center justify-between gap-3 p-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-200">{tarea.title}</p>
                <p className="mt-0.5 text-[11px] text-mur-apagado">
                  {tarea.spent_units}/{tarea.budget_units} unidades · intento {tarea.attempt}/{tarea.max_attempts}
                </p>
              </div>
              <Insignia tono={tarea.status === "RUNNING" ? "acento" : "alerta"}>
                {tarea.status}
              </Insignia>
            </Tarjeta>
          ))}
        </div>
      </Seccion>

      <Seccion titulo="Actividad reciente">
        {actividad.error && (
          <NotaError mensaje={actividad.error} alReintentar={actividad.refrescar} />
        )}
        {!actividad.error && actividad.datos && actividad.datos.events.length === 0 && (
          <Vacio>Sin actividad todavía.</Vacio>
        )}
        <ul className="flex flex-col gap-1.5">
          {(actividad.datos?.events ?? []).map((evento) => (
            <li
              key={evento.id}
              className="flex items-baseline justify-between gap-3 rounded-xl border border-mur-borde/60 bg-mur-campo/50 px-3 py-2 text-sm"
            >
              <span className="min-w-0 truncate text-slate-300">
                {etiquetaEvento(evento.kind)}
                {evento.peer && (
                  <span className="text-mur-apagado"> · {nombrePar(evento.peer)}</span>
                )}
              </span>
              <span className="shrink-0 text-[11px] text-mur-apagado">
                {tiempoRelativo(evento.ts)}
              </span>
            </li>
          ))}
        </ul>
      </Seccion>

      <Seccion titulo="Contactos disponibles">
        {listaContactos.length === 0 ? (
          <Vacio>
            Sin contactos conectados.{" "}
            <button onClick={() => navegar("/red")} className="font-semibold text-mur-accent underline underline-offset-4">
              Ir a Red
            </button>
          </Vacio>
        ) : (
          <div className="flex flex-wrap gap-2">
            {listaContactos.map((contacto) => (
              <span
                key={contacto.peer_mur_id}
                title={idCorto(contacto.peer_mur_id, 16)}
                className="rounded-full border border-mur-borde bg-mur-campo px-3 py-1.5 text-xs text-slate-300"
              >
                {nombrePar(contacto.peer_mur_id, contacto.profile)}
              </span>
            ))}
          </div>
        )}
      </Seccion>
    </div>
  );
}