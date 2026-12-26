// Inicio (dashboard HUD): identidad, estado operativo con medidores, actividad,
// tareas y contactos.

import {
  actualizarIdentidad,
  listarContactos,
  listarSesiones,
  listarTareas,
  obtenerActividad,
  obtenerIdentidad,
  obtenerSalud,
} from "../api/mur";
import type { Tarea } from "../api/types";
import { MedidorRadial, PanelHud } from "../components/Hud";
import { IdentityCard } from "../components/IdentityCard";
import { Insignia, NotaError, Seccion, Tarjeta, Vacio } from "../components/ui";
import { navegar } from "../hooks/useHashRuta";
import { usePolling } from "../hooks/usePolling";
import { duracion, esTareaTerminal, etiquetaEvento, idCorto, nombrePar, tiempoRelativo } from "../lib/format";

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
  const eventos = actividad.datos?.events ?? [];
  const enLinea = salud.datos?.status === "ok";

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
        <PanelHud
          titulo="Estado operativo"
          insignia={
            salud.datos ? (
              <Insignia tono={enLinea ? "exito" : "peligro"}>
                {enLinea ? "EN LÍNEA" : `ESTADO ${salud.datos.status.toUpperCase()}`}
              </Insignia>
            ) : undefined
          }
        >
          {salud.error ? (
            <NotaError mensaje={salud.error} alReintentar={salud.refrescar} />
          ) : (
            <div className="flex flex-col gap-4">
              <div className="flex justify-center pt-1">
                <MedidorRadial
                  tamano={150}
                  valor={enLinea ? 100 : 0}
                  maximo={100}
                  texto={enLinea ? "100" : "0"}
                  unidad="% salud"
                  etiqueta={salud.datos?.name ?? "Conectando…"}
                  detalle={salud.datos ? `activo hace ${duracion(salud.datos.uptime_s)}` : undefined}
                  tono={enLinea ? "exito" : salud.datos ? "peligro" : "alerta"}
                />
              </div>

              <div className="grid grid-cols-3 gap-2">
                <MedidorRadial
                  tamano={94}
                  valor={sesionesEstablecidas}
                  maximo={8}
                  texto={sesiones.datos ? String(sesionesEstablecidas) : "…"}
                  etiqueta="Sesiones"
                  detalle="activas"
                  tono={sesionesEstablecidas > 0 ? "exito" : "acento"}
                />
                <MedidorRadial
                  tamano={94}
                  valor={tareasActivas.length}
                  maximo={8}
                  texto={tareas.datos ? String(tareasActivas.length) : "…"}
                  etiqueta="Tareas"
                  detalle="en curso"
                  tono={tareasActivas.length > 0 ? "violeta" : "acento"}
                />
                <MedidorRadial
                  tamano={94}
                  valor={listaContactos.length}
                  maximo={12}
                  texto={contactos.datos ? String(listaContactos.length) : "…"}
                  etiqueta="Contactos"
                  detalle="conectados"
                  tono="acento"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-mur-borde/70 pt-3 font-mono text-[10px] uppercase tracking-[0.12em] text-mur-apagado">
                <span>
                  versión nodo{" "}
                  <span className="text-slate-200">{salud.datos?.node_version ?? "…"}</span>
                </span>
                <span>
                  protocolo{" "}
                  <span className="text-slate-200">{salud.datos?.protocol_version ?? "…"}</span>
                </span>
                <span>
                  fp <span className="text-slate-200">{salud.datos?.identity_fingerprint ?? "…"}</span>
                </span>
                <span>
                  eventos{" "}
                  <span className="text-slate-200">
                    {actividad.datos ? eventos.length : "…"}
                  </span>
                </span>
              </div>
            </div>
          )}
        </PanelHud>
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
        {!actividad.error && actividad.datos && eventos.length === 0 && (
          <Vacio>Sin actividad todavía.</Vacio>
        )}
        <ul className="flex flex-col gap-1.5">
          {eventos.map((evento) => (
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
