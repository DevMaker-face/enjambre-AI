// Gobernanza: editor de políticas, herramientas y chequeo seco (dry-run).

import { useEffect, useState } from "react";
import {
  actualizarPolitica,
  listarHerramientas,
  obtenerPolitica,
  verificarGobernanza,
} from "../../api/mur";
import type { Politica } from "../../api/types";
import {
  AreaTexto,
  Boton,
  Campo,
  EntradaTexto,
  EncabezadoPagina,
  Insignia,
  NotaError,
  Seccion,
  Tarjeta,
  Vacio,
} from "../../components/ui";
import { useAccion, usePolling } from "../../hooks/usePolling";

// Claves booleanas de la política (schema del backend).
const CLAVES_BOOL = [
  "auto_accept_connections",
  "auto_accept_collabs",
  "auto_accept_knowledge",
  "allow_tool_execution",
  "allow_presentations",
  "allow_mdns",
  "require_capability_match",
];

const CLAVES_INT = [
  "max_collab_participants",
  "max_delegation_depth",
  "task_budget_units",
  "daily_budget_units",
  "max_message_bytes",
  "rate_limit_messages_per_min",
];

const ETIQUETAS: Record<string, string> = {
  auto_accept_connections: "Aceptar conexiones automáticamente",
  auto_accept_collabs: "Aceptar colaboraciones automáticamente",
  auto_accept_knowledge: "Aceptar conocimiento automáticamente",
  allow_tool_execution: "Permitir ejecución de herramientas",
  allow_presentations: "Permitir presentaciones",
  allow_mdns: "Permitir descubrimiento mDNS",
  require_capability_match: "Exigir coincidencia de capacidades",
  max_collab_participants: "Máx. participantes por colaboración",
  max_delegation_depth: "Profundidad máxima de delegación",
  task_budget_units: "Presupuesto por tarea (unidades)",
  daily_budget_units: "Presupuesto diario (unidades)",
  max_message_bytes: "Tamaño máximo de mensaje (bytes)",
  rate_limit_messages_per_min: "Límite de mensajes por minuto",
  privacy_default: "Privacidad por defecto",
  allowed_tools: "Herramientas permitidas",
};

interface FormularioPolitica {
  bools: Record<string, boolean>;
  ints: Record<string, string>;
  privacidad: string;
  herramientas: string;
}

function formularioDe(politica: Politica): FormularioPolitica {
  const bools: Record<string, boolean> = {};
  for (const clave of CLAVES_BOOL) {
    bools[clave] = politica[clave] === true;
  }
  const ints: Record<string, string> = {};
  for (const clave of CLAVES_INT) {
    const valor = politica[clave];
    ints[clave] = valor === undefined || valor === null ? "" : String(valor);
  }
  return {
    bools,
    ints,
    privacidad: String(politica.privacy_default ?? "PRIVATE"),
    herramientas: Array.isArray(politica.allowed_tools)
      ? (politica.allowed_tools as string[]).join(", ")
      : "",
  };
}

export function GovernancePage() {
  const politica = usePolling(obtenerPolitica, 20000);
  const herramientas = usePolling(listarHerramientas, 30000);
  const [formulario, setFormulario] = useState<FormularioPolitica | null>(null);
  const [guardado, setGuardado] = useState("");

  useEffect(() => {
    if (politica.datos && !formulario) {
      setFormulario(formularioDe(politica.datos.policy));
    }
  }, [politica.datos, formulario]);

  const guardar = useAccion(async () => {
    if (!politica.datos || !formulario) return;
    const original = politica.datos.policy;
    const cambios: Record<string, unknown> = {};
    for (const clave of CLAVES_BOOL) {
      if (formulario.bools[clave] !== (original[clave] === true)) {
        cambios[clave] = formulario.bools[clave];
      }
    }
    for (const clave of CLAVES_INT) {
      const texto = formulario.ints[clave].trim();
      if (!texto) continue;
      const numero = Number(texto);
      if (!Number.isFinite(numero)) continue;
      if (numero !== original[clave]) cambios[clave] = Math.trunc(numero);
    }
    if (formulario.privacidad !== original.privacy_default) {
      cambios.privacy_default = formulario.privacidad;
    }
    const herramientasNuevas = formulario.herramientas
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    const actuales = Array.isArray(original.allowed_tools)
      ? (original.allowed_tools as string[])
      : [];
    if (herramientasNuevas.join(",") !== actuales.join(",")) {
      cambios.allowed_tools = herramientasNuevas;
    }
    if (Object.keys(cambios).length === 0) {
      setGuardado("No hay cambios que guardar.");
      return;
    }
    await actualizarPolitica(cambios);
    setGuardado("Política actualizada ✓");
    politica.refrescar();
  });

  // Chequeo seco de gobernanza.
  const [accion, setAccion] = useState("share_data");
  const [contexto, setContexto] = useState('{\n  "privacy": "SHARED"\n}');
  const [decision, setDecision] = useState<Awaited<ReturnType<typeof verificarGobernanza>> | null>(null);
  const chequear = useAccion(async () => {
    let contextoJson: Record<string, unknown> = {};
    try {
      contextoJson = contexto.trim() ? JSON.parse(contexto) : {};
    } catch {
      throw new Error("El contexto debe ser JSON válido");
    }
    const resultado = await verificarGobernanza(accion.trim(), contextoJson);
    setDecision(resultado);
  });

  return (
    <div>
      <EncabezadoPagina
        titulo="Gobernanza"
        subtitulo="Políticas del MUR (la gobernanza vive en el nodo)"
      />

      <Seccion titulo="Política">
        {politica.error && (
          <NotaError mensaje={politica.error} alReintentar={politica.refrescar} />
        )}
        {!politica.error && !formulario && (
          <Vacio>Cargando política…</Vacio>
        )}
        {formulario && (
          <Tarjeta className="flex flex-col gap-4">
            <div className="flex flex-col gap-1">
              <p className="mb-1 text-xs font-semibold text-mur-apagado">Automatismos</p>
              {CLAVES_BOOL.slice(0, 3).map((clave) => (
                <label
                  key={clave}
                  className="flex min-h-[44px] items-center gap-2 text-sm text-slate-300"
                >
                  <input
                    type="checkbox"
                    className="h-5 w-5 accent-cyan-400"
                    checked={formulario.bools[clave]}
                    onChange={(evento) =>
                      setFormulario((prev) =>
                        prev
                          ? { ...prev, bools: { ...prev.bools, [clave]: evento.target.checked } }
                          : prev
                      )
                    }
                  />
                  {ETIQUETAS[clave]}
                </label>
              ))}
            </div>

            <div className="grid grid-cols-2 gap-3">
              {CLAVES_INT.map((clave) => (
                <Campo key={clave} etiqueta={ETIQUETAS[clave] ?? clave}>
                  {(props) => (
                    <EntradaTexto
                      {...props}
                      type="number"
                      value={formulario.ints[clave]}
                      onChange={(evento) =>
                        setFormulario((prev) =>
                          prev
                            ? { ...prev, ints: { ...prev.ints, [clave]: evento.target.value } }
                            : prev
                        )
                      }
                    />
                  )}
                </Campo>
              ))}
            </div>

            <Campo etiqueta="Privacidad por defecto">
              {(props) => (
                <select
                  {...props}
                  value={formulario.privacidad}
                  onChange={(evento) =>
                    setFormulario((prev) => (prev ? { ...prev, privacidad: evento.target.value } : prev))
                  }
                  className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                >
                  {["PRIVATE", "SHARED", "PUBLIC"].map((opcion) => (
                    <option key={opcion} value={opcion}>
                      {opcion}
                    </option>
                  ))}
                </select>
              )}
            </Campo>

            <Campo etiqueta="Herramientas permitidas" ayuda="Separadas por comas">
              {(props) => (
                <EntradaTexto
                  {...props}
                  value={formulario.herramientas}
                  onChange={(evento) =>
                    setFormulario((prev) =>
                      prev ? { ...prev, herramientas: evento.target.value } : prev
                    )
                  }
                />
              )}
            </Campo>

            <div className="flex flex-col gap-1">
              <p className="mb-1 text-xs font-semibold text-mur-apagado">Más interruptores</p>
              {CLAVES_BOOL.slice(3).map((clave) => (
                <label
                  key={clave}
                  className="flex min-h-[44px] items-center gap-2 text-sm text-slate-300"
                >
                  <input
                    type="checkbox"
                    className="h-5 w-5 accent-cyan-400"
                    checked={formulario.bools[clave]}
                    onChange={(evento) =>
                      setFormulario((prev) =>
                        prev
                          ? { ...prev, bools: { ...prev.bools, [clave]: evento.target.checked } }
                          : prev
                      )
                    }
                  />
                  {ETIQUETAS[clave]}
                </label>
              ))}
            </div>

            {guardar.error && <NotaError mensaje={guardar.error} />}
            {guardado && <p className="text-xs text-emerald-300">{guardado}</p>}
            <Boton cargando={guardar.cargando} onClick={() => void guardar.ejecutar()}>
              Guardar cambios
            </Boton>
          </Tarjeta>
        )}
      </Seccion>

      <Seccion titulo="Herramientas">
        {herramientas.error && <NotaError mensaje={herramientas.error} />}
        {!herramientas.error && (herramientas.datos?.tools ?? []).length === 0 && (
          <Vacio>Sin herramientas declaradas.</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {(herramientas.datos?.tools ?? []).map((herramienta) => (
            <Tarjeta key={herramienta.name} className="p-3">
              <p className="text-sm font-medium text-slate-200">{herramienta.name}</p>
              <p className="mt-0.5 text-xs text-mur-apagado">{herramienta.description}</p>
              <p className="mt-1 font-mono text-[11px] text-mur-apagado">
                args: {herramienta.args.join(", ") || "—"}
              </p>
            </Tarjeta>
          ))}
        </div>
      </Seccion>

      <Seccion titulo="Chequeo seco">
        <Tarjeta className="flex flex-col gap-3">
          <p className="text-xs text-mur-apagado">
            Evalúa una acción contra la política sin ejecutarla (útil para depurar
            denegaciones).
          </p>
          <Campo etiqueta="Acción" ayuda="p. ej. share_data, publish_knowledge, delegate_task">
            {(props) => (
              <EntradaTexto {...props} value={accion} onChange={(evento) => setAccion(evento.target.value)} />
            )}
          </Campo>
          <Campo etiqueta="Contexto (JSON)">
            {(props) => (
              <AreaTexto {...props} value={contexto} onChange={(evento) => setContexto(evento.target.value)} />
            )}
          </Campo>
          {chequear.error && <NotaError mensaje={chequear.error} />}
          <Boton variante="secundario" cargando={chequear.cargando} onClick={() => void chequear.ejecutar()}>
            Evaluar
          </Boton>
          {decision && (
            <div className="rounded-xl border border-mur-borde bg-mur-campo p-3 text-xs">
              <div className="mb-2 flex flex-wrap gap-2">
                <Insignia tono={decision.allowed ? "exito" : "peligro"}>
                  {decision.allowed ? "permitido" : "denegado"}
                </Insignia>
                {decision.requires_user && <Insignia tono="alerta">requiere usuario</Insignia>}
                {decision.rule && <Insignia tono="neutral">regla: {decision.rule}</Insignia>}
              </div>
              <p className="text-slate-300">{decision.reason || "(sin motivo)"}</p>
            </div>
          )}
        </Tarjeta>
      </Seccion>
    </div>
  );
}