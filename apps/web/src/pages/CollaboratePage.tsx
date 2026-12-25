// Colaborar: objetivos, tareas y colaboraciones.

import { useState } from "react";
import {
  cancelarColaboracion,
  cancelarObjetivo,
  cancelarTarea,
  crearObjetivo,
  crearTarea,
  listarColaboraciones,
  listarObjetivos,
  listarTareas,
} from "../api/mur";
import type { Subtarea, Tarea } from "../api/types";
import {
  AreaTexto,
  Boton,
  Campo,
  Desplegable,
  EntradaTexto,
  EncabezadoPagina,
  NotaError,
  Seccion,
  Segmentos,
  Tarjeta,
  Vacio,
} from "../components/ui";
import { useAccion, usePolling } from "../hooks/usePolling";
import {
  clasesEstado,
  etiquetaEstado,
  esObjetivoTerminal,
  esTareaTerminal,
  fechaHora,
  idCorto,
} from "../lib/format";

// ----------------------------------------------------------------- objetivos
interface FilaSubtarea extends Subtarea {}

function Objetivos() {
  const objetivos = usePolling(listarObjetivos, 5000);
  const [abierto, setAbierto] = useState(false);
  const [texto, setTexto] = useState("");
  const [subtareas, setSubtareas] = useState<FilaSubtarea[]>([]);
  const crear = useAccion(async () => {
    await crearObjetivo(
      texto.trim(),
      subtareas.filter((sub) => sub.title.trim() && sub.instruction.trim())
    );
    setTexto("");
    setSubtareas([]);
    setAbierto(false);
    objetivos.refrescar();
  });

  const cambiarSubtarea = (indice: number, cambio: Partial<FilaSubtarea>) => {
    setSubtareas((prev) =>
      prev.map((sub, i) => (i === indice ? { ...sub, ...cambio } : sub))
    );
  };

  return (
    <div>
      <Tarjeta className="mb-4">
        {!abierto ? (
          <Boton variante="secundario" onClick={() => setAbierto(true)}>
            + Nuevo objetivo
          </Boton>
        ) : (
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-semibold text-slate-200">Nuevo objetivo</h3>
            <Campo etiqueta="Qué quieres lograr">
              {(props) => (
                <AreaTexto
                  {...props}
                  placeholder="Ej.: resumir los últimos incidentes y proponer mitigaciones"
                  value={texto}
                  onChange={(evento) => setTexto(evento.target.value)}
                />
              )}
            </Campo>

            <div className="flex flex-col gap-2">
              <p className="text-xs font-medium text-mur-apagado">
                Subtareas (opcional; si se omitten, el nodo las planifica)
              </p>
              {subtareas.map((sub, indice) => (
                <div key={indice} className="rounded-xl border border-mur-borde bg-mur-campo p-3">
                  <div className="flex flex-col gap-2">
                    <EntradaTexto
                      placeholder="Título de la subtarea"
                      value={sub.title}
                      onChange={(evento) => cambiarSubtarea(indice, { title: evento.target.value })}
                    />
                    <AreaTexto
                      placeholder="Instrucción para el ejecutor"
                      value={sub.instruction}
                      onChange={(evento) => cambiarSubtarea(indice, { instruction: evento.target.value })}
                      className="min-h-[64px]"
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <EntradaTexto
                        placeholder="capability_hint"
                        value={sub.capability_hint ?? ""}
                        onChange={(evento) => cambiarSubtarea(indice, { capability_hint: evento.target.value })}
                      />
                      <EntradaTexto
                        type="number"
                        min={1}
                        placeholder="unidades"
                        value={sub.budget_units ?? 1}
                        onChange={(evento) =>
                          cambiarSubtarea(indice, { budget_units: Number(evento.target.value) || 1 })
                        }
                      />
                    </div>
                    <Boton
                      variante="peligro"
                      className="min-h-[36px] self-start px-3 text-xs"
                      onClick={() =>
                        setSubtareas((prev) => prev.filter((_, i) => i !== indice))
                      }
                    >
                      Quitar subtarea
                    </Boton>
                  </div>
                </div>
              ))}
              <Boton
                variante="fantasma"
                className="self-start"
                onClick={() =>
                  setSubtareas((prev) => [
                    ...prev,
                    { title: "", instruction: "", capability_hint: "", budget_units: 1 },
                  ])
                }
              >
                + Añadir subtarea
              </Boton>
            </div>

            {crear.error && <NotaError mensaje={crear.error} />}
            <div className="flex gap-2">
              <Boton
                cargando={crear.cargando}
                disabled={!texto.trim()}
                onClick={() => void crear.ejecutar()}
              >
                Crear objetivo
              </Boton>
              <Boton variante="secundario" onClick={() => setAbierto(false)}>
                Cancelar
              </Boton>
            </div>
          </div>
        )}
      </Tarjeta>

      <Seccion titulo="Objetivos">
        {objetivos.error && (
          <NotaError mensaje={objetivos.error} alReintentar={objetivos.refrescar} />
        )}
        {!objetivos.error && (objetivos.datos?.goals ?? []).length === 0 && (
          <Vacio>Todavía no formulaste objetivos.</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {(objetivos.datos?.goals ?? []).map((objetivo) => (
            <Desplegable
              key={objetivo.id}
              resumen={
                <span className="flex items-center justify-between gap-2">
                  <span className="min-w-0 truncate">{objetivo.text}</span>
                  <span
                    className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesEstado(objetivo.status)}`}
                  >
                    {etiquetaEstado(objetivo.status)}
                  </span>
                </span>
              }
            >
              <p className="mb-2 text-[11px] text-mur-apagado">
                Creado {fechaHora(objetivo.created_at)} · actualizado {fechaHora(objetivo.updated_at)}
              </p>
              {objetivo.error && (
                <p className="mb-2 rounded-lg bg-rose-500/10 p-2 text-xs text-rose-200">
                  {objetivo.error}
                </p>
              )}
              {objetivo.result?.integrated && (
                <div className="mb-2">
                  <p className="mb-1 text-xs font-semibold text-mur-apagado">Resultado integrado</p>
                  <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-mur-campo p-2 text-xs text-slate-300">
                    {objetivo.result.integrated}
                  </pre>
                </div>
              )}
              {objetivo.result?.subtasks && objetivo.result.subtasks.length > 0 && (
                <div className="mb-2">
                  <p className="mb-1 text-xs font-semibold text-mur-apagado">Subtareas</p>
                  <ul className="flex flex-col gap-1">
                    {objetivo.result.subtasks.map((sub) => (
                      <li key={sub.task_id} className="flex items-center justify-between gap-2 text-xs">
                        <span className="min-w-0 truncate text-slate-300">{sub.title}</span>
                        <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${clasesEstado(sub.status)}`}>
                          {etiquetaEstado(sub.status)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {!esObjetivoTerminal(objetivo.status) && (
                <Boton
                  variante="peligro"
                  className="min-h-[40px] px-3 text-xs"
                  onClick={() => {
                    if (window.confirm("¿Cancelar este objetivo y sus tareas?")) {
                      void cancelarObjetivo(objetivo.id).then(() => objetivos.refrescar());
                    }
                  }}
                >
                  Cancelar objetivo
                </Boton>
              )}
            </Desplegable>
          ))}
        </div>
      </Seccion>
    </div>
  );
}

// -------------------------------------------------------------------- tareas
const FILTRO_ESTADOS_TAREA = [
  "",
  "RUNNING",
  "PENDING",
  "CREATED",
  "POSTPONED",
  "COMPLETED",
  "FAILED",
  "CANCELLED",
];

function DetalleTarea({ tarea, alRefrescar }: { tarea: Tarea; alRefrescar: () => void }) {
  return (
    <div>
      <p className="mb-2 text-[11px] text-mur-apagado">
        {tarea.instruction || "Sin instrucción"}
      </p>
      <dl className="mb-2 grid grid-cols-2 gap-2 text-xs">
        <div>
          <dt className="text-mur-apagado">Presupuesto</dt>
          <dd className="text-slate-300">
            {tarea.spent_units}/{tarea.budget_units} unidades
          </dd>
        </div>
        <div>
          <dt className="text-mur-apagado">Intentos</dt>
          <dd className="text-slate-300">
            {tarea.attempt}/{tarea.max_attempts}
          </dd>
        </div>
        <div>
          <dt className="text-mur-apagado">Asignada a</dt>
          <dd className="truncate font-mono text-slate-300">
            {tarea.assigned_mur_id ? idCorto(tarea.assigned_mur_id, 12) : "local"}
          </dd>
        </div>
        <div>
          <dt className="text-mur-apagado">Caducidad</dt>
          <dd className="text-slate-300">{tarea.deadline ? fechaHora(tarea.deadline) : "—"}</dd>
        </div>
        {tarea.capability_hint && (
          <div>
            <dt className="text-mur-apagado">Capability hint</dt>
            <dd className="text-slate-300">{tarea.capability_hint}</dd>
          </div>
        )}
        {tarea.goal_id && (
          <div>
            <dt className="text-mur-apagado">Objetivo</dt>
            <dd className="truncate font-mono text-slate-300">{idCorto(tarea.goal_id, 12)}</dd>
          </div>
        )}
      </dl>
      {tarea.result?.output && (
        <div className="mb-2">
          <p className="mb-1 text-xs font-semibold text-mur-apagado">Salida</p>
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-mur-campo p-2 text-xs text-slate-300">
            {tarea.result.output}
          </pre>
        </div>
      )}
      {tarea.error_log.length > 0 && (
        <div className="mb-2">
          <p className="mb-1 text-xs font-semibold text-mur-apagado">Errores</p>
          <ul className="flex flex-col gap-1">
            {tarea.error_log.slice(-3).map((entrada, indice) => (
              <li key={indice} className="rounded-lg bg-rose-500/10 p-2 text-xs text-rose-200">
                {horaCorta(entrada.ts)}: {entrada.error}
              </li>
            ))}
          </ul>
        </div>
      )}
      {Object.keys(tarea.evidence ?? {}).length > 0 && (
        <div className="mb-2">
          <p className="mb-1 text-xs font-semibold text-mur-apagado">Evidencia</p>
          <pre className="max-h-32 overflow-auto rounded-lg bg-mur-campo p-2 text-[10px] text-slate-400">
            {JSON.stringify(tarea.evidence, null, 2)}
          </pre>
        </div>
      )}
      {!esTareaTerminal(tarea.status) && (
        <Boton
          variante="peligro"
          className="min-h-[40px] px-3 text-xs"
          onClick={() => {
            if (window.confirm("¿Cancelar esta tarea?")) {
              void cancelarTarea(tarea.id).then(alRefrescar);
            }
          }}
        >
          Cancelar tarea
        </Boton>
      )}
    </div>
  );
}

function horaCorta(ts: string): string {
  return ts ? ts.replace("T", " ").slice(0, 16) : "—";
}

function Tareas() {
  const [filtro, setFiltro] = useState("");
  const tareas = usePolling(
    () => listarTareas({ status: filtro || undefined, limit: 50 }),
    4000
  );
  const [mostrarFormulario, setMostrarFormulario] = useState(false);
  const [titulo, setTitulo] = useState("");
  const [instruccion, setInstruccion] = useState("");
  const [goalId, setGoalId] = useState("");
  const [capability, setCapability] = useState("");
  const [presupuesto, setPresupuesto] = useState("1");
  const crear = useAccion(async () => {
    await crearTarea({
      title: titulo.trim(),
      instruction: instruccion.trim(),
      goal_id: goalId.trim(),
      capability_hint: capability.trim(),
      budget_units: Math.max(1, Number(presupuesto) || 1),
    });
    setTitulo("");
    setInstruccion("");
    setGoalId("");
    setCapability("");
    setPresupuesto("1");
    setMostrarFormulario(false);
    tareas.refrescar();
  });

  return (
    <div>
      <Tarjeta className="mb-4">
        {!mostrarFormulario ? (
          <Boton variante="secundario" onClick={() => setMostrarFormulario(true)}>
            + Tarea manual
          </Boton>
        ) : (
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-semibold text-slate-200">Tarea manual</h3>
            <Campo etiqueta="Título">
              {(props) => (
                <EntradaTexto {...props} value={titulo} onChange={(evento) => setTitulo(evento.target.value)} />
              )}
            </Campo>
            <Campo etiqueta="Instrucción">
              {(props) => (
                <AreaTexto {...props} value={instruccion} onChange={(evento) => setInstruccion(evento.target.value)} />
              )}
            </Campo>
            <div className="grid grid-cols-2 gap-3">
              <Campo etiqueta="Objetivo (id)" ayuda="Opcional">
                {(props) => (
                  <EntradaTexto {...props} value={goalId} onChange={(evento) => setGoalId(evento.target.value)} />
                )}
              </Campo>
              <Campo etiqueta="Capability hint">
                {(props) => (
                  <EntradaTexto {...props} value={capability} onChange={(evento) => setCapability(evento.target.value)} />
                )}
              </Campo>
            </div>
            <Campo etiqueta="Presupuesto (unidades)">
              {(props) => (
                <EntradaTexto
                  {...props}
                  type="number"
                  min={1}
                  value={presupuesto}
                  onChange={(evento) => setPresupuesto(evento.target.value)}
                />
              )}
            </Campo>
            {crear.error && <NotaError mensaje={crear.error} />}
            <div className="flex gap-2">
              <Boton
                cargando={crear.cargando}
                disabled={!titulo.trim() || !instruccion.trim()}
                onClick={() => void crear.ejecutar()}
              >
                Crear tarea
              </Boton>
              <Boton variante="secundario" onClick={() => setMostrarFormulario(false)}>
                Cancelar
              </Boton>
            </div>
          </div>
        )}
      </Tarjeta>

      <Seccion titulo="Tareas">
        <div className="mb-3">
          <Segmentos
            opciones={FILTRO_ESTADOS_TAREA.map((estado) => ({
              valor: estado,
              etiqueta: estado === "" ? "Todas" : etiquetaEstado(estado),
            }))}
            valor={filtro}
            alCambiar={setFiltro}
          />
        </div>
        {tareas.error && <NotaError mensaje={tareas.error} alReintentar={tareas.refrescar} />}
        {!tareas.error && (tareas.datos?.tasks ?? []).length === 0 && (
          <Vacio>No hay tareas con ese filtro.</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {(tareas.datos?.tasks ?? []).map((tarea) => (
            <Desplegable
              key={tarea.id}
              resumen={
                <span className="flex items-center justify-between gap-2">
                  <span className="min-w-0 truncate">{tarea.title}</span>
                  <span
                    className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesEstado(tarea.status)}`}
                  >
                    {etiquetaEstado(tarea.status)}
                  </span>
                </span>
              }
            >
              <DetalleTarea tarea={tarea} alRefrescar={tareas.refrescar} />
            </Desplegable>
          ))}
        </div>
      </Seccion>
    </div>
  );
}

// ------------------------------------------------------------- colaboraciones
function Colaboraciones() {
  const colaboraciones = usePolling(listarColaboraciones, 6000);
  return (
    <div>
      {colaboraciones.error && (
        <NotaError mensaje={colaboraciones.error} alReintentar={colaboraciones.refrescar} />
      )}
      {!colaboraciones.error && (colaboraciones.datos?.collabs ?? []).length === 0 && (
        <Vacio>No hay sesiones de colaboración.</Vacio>
      )}
      <div className="flex flex-col gap-2">
        {(colaboraciones.datos?.collabs ?? []).map((colaboracion) => (
          <Desplegable
            key={colaboracion.id}
            resumen={
              <span className="flex items-center justify-between gap-2">
                <span className="min-w-0 truncate font-mono text-xs">
                  {idCorto(colaboracion.id, 10)} · {colaboracion.local_role}
                </span>
                <span
                  className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesEstado(colaboracion.status)}`}
                >
                  {etiquetaEstado(colaboracion.status)}
                </span>
              </span>
            }
          >
            <dl className="mb-2 grid grid-cols-2 gap-2 text-xs">
              <div>
                <dt className="text-mur-apagado">Participantes</dt>
                <dd className="text-slate-300">
                  {colaboracion.participants.map((participant) => idCorto(participant, 8)).join(", ") || "—"}
                </dd>
              </div>
              <div>
                <dt className="text-mur-apagado">Objetivo</dt>
                <dd className="truncate font-mono text-slate-300">
                  {colaboracion.goal_id ? idCorto(colaboracion.goal_id, 10) : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-mur-apagado">Coordinador</dt>
                <dd className="truncate font-mono text-slate-300">
                  {idCorto(colaboracion.coordinator_mur_id, 10)}
                </dd>
              </div>
              <div>
                <dt className="text-mur-apagado">Profundidad</dt>
                <dd className="text-slate-300">{colaboracion.depth}</dd>
              </div>
            </dl>
            {colaboracion.note && (
              <p className="mb-2 text-xs text-slate-400">{colaboracion.note}</p>
            )}
            {(colaboracion.tasks ?? []).length > 0 && (
              <div className="mb-2">
                <p className="mb-1 text-xs font-semibold text-mur-apagado">Tareas</p>
                <ul className="flex flex-col gap-1">
                  {(colaboracion.tasks ?? []).map((tarea) => (
                    <li key={tarea.id} className="flex items-center justify-between gap-2 text-xs">
                      <span className="min-w-0 truncate text-slate-300">{tarea.title}</span>
                      <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${clasesEstado(tarea.status)}`}>
                        {etiquetaEstado(tarea.status)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {colaboracion.status === "ACTIVE" && (
              <Boton
                variante="peligro"
                className="min-h-[40px] px-3 text-xs"
                onClick={() => {
                  if (window.confirm("¿Cancelar esta colaboración?")) {
                    void cancelarColaboracion(colaboracion.id).then(() => colaboraciones.refrescar());
                  }
                }}
              >
                Cancelar colaboración
              </Boton>
            )}
          </Desplegable>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------- página
export function CollaboratePage() {
  const [segmento, setSegmento] = useState<"objetivos" | "tareas" | "colaboraciones">("objetivos");
  return (
    <div>
      <EncabezadoPagina
        titulo="Colaborar"
        subtitulo="Objetivos, tareas y cooperación entre MURs"
      />
      <div className="mb-4">
        <Segmentos
          opciones={[
            { valor: "objetivos", etiqueta: "Objetivos" },
            { valor: "tareas", etiqueta: "Tareas" },
            { valor: "colaboraciones", etiqueta: "Colaboraciones" },
          ]}
          valor={segmento}
          alCambiar={setSegmento}
        />
      </div>
      {segmento === "objetivos" && <Objetivos />}
      {segmento === "tareas" && <Tareas />}
      {segmento === "colaboraciones" && <Colaboraciones />}
    </div>
  );
}