// Proveedores: estado/enmascarado, creación, prueba, uso y presupuesto.

import { useState } from "react";
import {
  actualizarProveedor,
  borrarProveedor,
  crearProveedor,
  listarProveedores,
  probarProveedor,
  usoProveedores,
} from "../../api/mur";
import type { ProveedorEstado, ResultadoProbarProveedor } from "../../api/types";
import {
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
import { fechaHora, tiempoRelativo } from "../../lib/format";

const TIPOS = ["openai", "anthropic", "gemini", "ollama", "simulator"];
const NIVELES_PRIVACIDAD = ["local", "cloud"];

function TarjetaProveedor({
  proveedor,
  resultado,
  alProbar,
  probando,
  alAlternar,
  alBorrar,
}: {
  proveedor: ProveedorEstado;
  resultado: ResultadoProbarProveedor | null;
  probando: boolean;
  alProbar: () => void;
  alAlternar: () => void;
  alBorrar: () => void;
}) {
  return (
    <Tarjeta className="mb-2">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-100">{proveedor.name}</p>
          <p className="mt-0.5 text-[11px] text-mur-apagado">
            {proveedor.type} · prioridad {proveedor.priority} · {proveedor.privacy_tier}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <Insignia tono={proveedor.available ? "exito" : "peligro"}>
            {proveedor.available ? "disponible" : "no disponible"}
          </Insignia>
          <Insignia tono={proveedor.enabled ? "info" : "neutral"}>
            {proveedor.enabled ? "activo" : "inactivo"}
          </Insignia>
        </div>
      </div>

      <dl className="mt-2 grid grid-cols-1 gap-1 text-[11px]">
        {proveedor.base_url && (
          <div className="flex justify-between gap-2">
            <dt className="text-mur-apagado">Base URL</dt>
            <dd className="truncate font-mono text-slate-400">{proveedor.base_url}</dd>
          </div>
        )}
        <div className="flex justify-between gap-2">
          <dt className="text-mur-apagado">API key</dt>
          <dd className="font-mono text-slate-400">{proveedor.api_key || "(sin clave)"}</dd>
        </div>
        {proveedor.models.length > 0 && (
          <div className="flex justify-between gap-2">
            <dt className="text-mur-apagado">Modelos</dt>
            <dd className="truncate text-slate-400">{proveedor.models.join(", ")}</dd>
          </div>
        )}
        {proveedor.error && (
          <div className="rounded-lg bg-rose-500/10 p-2 text-rose-200">{proveedor.error}</div>
        )}
      </dl>

      <div className="mt-3 flex flex-wrap gap-2">
        <Boton
          variante="secundario"
          className="min-h-[40px] px-3 text-xs"
          cargando={probando}
          onClick={alProbar}
        >
          Probar
        </Boton>
        <Boton
          variante="secundario"
          className="min-h-[40px] px-3 text-xs"
          onClick={alAlternar}
        >
          {proveedor.enabled ? "Desactivar" : "Activar"}
        </Boton>
        <Boton
          variante="peligro"
          className="min-h-[40px] px-3 text-xs"
          onClick={() => {
            if (window.confirm(`¿Eliminar el proveedor ${proveedor.name}?`)) alBorrar();
          }}
        >
          Eliminar
        </Boton>
      </div>

      {resultado && (
        <div
          className={`mt-2 rounded-xl border p-2 text-xs ${
            resultado.ok
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
              : "border-rose-500/40 bg-rose-500/10 text-rose-200"
          }`}
        >
          <p className="font-semibold">
            {resultado.ok ? "Prueba ok" : "Prueba fallida"} · {resultado.latency_ms} ms
            {resultado.simulated && " · simulada"}
          </p>
          {resultado.model && <p className="mt-0.5 text-[11px]">modelo: {resultado.model}</p>}
          {resultado.text && (
            <p className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap text-[11px]">
              {resultado.text}
            </p>
          )}
          {resultado.error && <p className="mt-1 text-[11px]">{resultado.error}</p>}
          {resultado.note && (
            <p className="mt-1 text-[11px] opacity-80">
              {resultado.note}
              {resultado.models_tried && resultado.models_tried.length > 1
                ? `: ${resultado.models_tried.join(", ")}`
                : ""}
            </p>
          )}
          {!resultado.ok &&
            resultado.error &&
            /modelo|model/i.test(resultado.error) && (
              <p className="mt-1 text-[11px] opacity-80">
                El proveedor rechazó el modelo. Comprueba que el identificador exista y tu
                clave tenga acceso, o prueba con otro modelo configurado.
              </p>
            )}
        </div>
      )}
    </Tarjeta>
  );
}

export function ProvidersPage() {
  const proveedores = usePolling(listarProveedores, 10000);
  const uso = usePolling(() => usoProveedores(30), 15000);
  const [resultados, setResultados] = useState<Record<string, ResultadoProbarProveedor | null>>({});
  const [probando, setProbando] = useState<Record<string, boolean>>({});
  const [mostrarFormulario, setMostrarFormulario] = useState(false);
  const [nombre, setNombre] = useState("");
  const [tipo, setTipo] = useState("openai");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [apiKeyEnv, setApiKeyEnv] = useState("");
  const [modelos, setModelos] = useState("");
  const [prioridad, setPrioridad] = useState("100");
  const [nivelPrivacidad, setNivelPrivacidad] = useState("cloud");
  const crear = useAccion(async () => {
    const listaModelos = modelos
      .split(",")
      .map((texto) => texto.trim())
      .filter(Boolean)
      .map((id) => ({ id }));
    await crearProveedor({
      name: nombre.trim(),
      type: tipo,
      base_url: baseUrl.trim(),
      api_key: apiKey.trim() || undefined,
      api_key_env: apiKeyEnv.trim(),
      models: listaModelos.length > 0 ? listaModelos : undefined,
      priority: Number(prioridad) || 100,
      privacy_tier: nivelPrivacidad,
      enabled: true,
    });
    setNombre("");
    setBaseUrl("");
    setApiKey("");
    setApiKeyEnv("");
    setModelos("");
    setMostrarFormulario(false);
    proveedores.refrescar();
  });

  const probar = async (name: string) => {
    setProbando((prev) => ({ ...prev, [name]: true }));
    try {
      const resultado = await probarProveedor(name);
      setResultados((prev) => ({ ...prev, [name]: resultado }));
    } catch (error) {
      setResultados((prev) => ({
        ...prev,
        [name]: {
          provider: name,
          ok: false,
          text: "",
          model: "",
          latency_ms: 0,
          error: error instanceof Error ? error.message : "Error de prueba",
          simulated: false,
        },
      }));
    } finally {
      setProbando((prev) => ({ ...prev, [name]: false }));
    }
  };

  const lista = proveedores.datos?.providers ?? [];
  const registrosUso = uso.datos?.usage ?? [];

  return (
    <div>
      <EncabezadoPagina
        titulo="Proveedores"
        subtitulo="Modelos de lenguaje, pruebas y presupuesto"
      />

      <Tarjeta className="mb-4">
        {!mostrarFormulario ? (
          <Boton variante="secundario" onClick={() => setMostrarFormulario(true)}>
            + Nuevo proveedor
          </Boton>
        ) : (
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-semibold text-slate-200">Nuevo proveedor</h3>
            <div className="grid grid-cols-2 gap-3">
              <Campo etiqueta="Nombre">
                {(props) => (
                  <EntradaTexto {...props} value={nombre} onChange={(evento) => setNombre(evento.target.value)} />
                )}
              </Campo>
              <Campo etiqueta="Tipo">
                {(props) => (
                  <select
                    {...props}
                    value={tipo}
                    onChange={(evento) => setTipo(evento.target.value)}
                    className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                  >
                    {TIPOS.map((opcion) => (
                      <option key={opcion} value={opcion}>
                        {opcion}
                      </option>
                    ))}
                  </select>
                )}
              </Campo>
            </div>
            <Campo etiqueta="Base URL">
              {(props) => (
                <EntradaTexto
                  {...props}
                  placeholder="https://api.ejemplo.com/v1"
                  value={baseUrl}
                  onChange={(evento) => setBaseUrl(evento.target.value)}
                />
              )}
            </Campo>
            <Campo
              etiqueta="Modelos"
              ayuda="Separados por comas. La prueba usa el primero disponible; si ninguno existe el proveedor lo indicará."
            >
              {(props) => (
                <EntradaTexto
                  {...props}
                  placeholder="gpt-4o-mini, gpt-4o"
                  value={modelos}
                  onChange={(evento) => setModelos(evento.target.value)}
                />
              )}
            </Campo>
            <div className="grid grid-cols-2 gap-3">
              <Campo etiqueta="API key" ayuda="Se guarda cifrada en el nodo">
                {(props) => (
                  <EntradaTexto
                    {...props}
                    type="password"
                    autoComplete="off"
                    value={apiKey}
                    onChange={(evento) => setApiKey(evento.target.value)}
                  />
                )}
              </Campo>
              <Campo etiqueta="Variable de entorno" ayuda="Alternativa a la clave">
                {(props) => (
                  <EntradaTexto
                    {...props}
                    value={apiKeyEnv}
                    onChange={(evento) => setApiKeyEnv(evento.target.value)}
                  />
                )}
              </Campo>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Campo etiqueta="Prioridad">
                {(props) => (
                  <EntradaTexto
                    {...props}
                    type="number"
                    value={prioridad}
                    onChange={(evento) => setPrioridad(evento.target.value)}
                  />
                )}
              </Campo>
              <Campo etiqueta="Privacidad">
                {(props) => (
                  <select
                    {...props}
                    value={nivelPrivacidad}
                    onChange={(evento) => setNivelPrivacidad(evento.target.value)}
                    className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                  >
                    {NIVELES_PRIVACIDAD.map((opcion) => (
                      <option key={opcion} value={opcion}>
                        {opcion}
                      </option>
                    ))}
                  </select>
                )}
              </Campo>
            </div>
            {crear.error && <NotaError mensaje={crear.error} />}
            <div className="flex gap-2">
              <Boton
                cargando={crear.cargando}
                disabled={!nombre.trim()}
                onClick={() => void crear.ejecutar()}
              >
                Crear
              </Boton>
              <Boton variante="secundario" onClick={() => setMostrarFormulario(false)}>
                Cancelar
              </Boton>
            </div>
          </div>
        )}
      </Tarjeta>

      <Seccion titulo="Configurados">
        {proveedores.error && (
          <NotaError mensaje={proveedores.error} alReintentar={proveedores.refrescar} />
        )}
        {!proveedores.error && lista.length === 0 && (
          <Vacio>Sin proveedores configurados.</Vacio>
        )}
        {lista.map((proveedor) => (
          <TarjetaProveedor
            key={proveedor.name}
            proveedor={proveedor}
            resultado={resultados[proveedor.name] ?? null}
            probando={Boolean(probando[proveedor.name])}
            alProbar={() => void probar(proveedor.name)}
            alAlternar={() => {
              void actualizarProveedor(proveedor.name, { enabled: !proveedor.enabled }).then(() =>
                proveedores.refrescar()
              );
            }}
            alBorrar={() => {
              void borrarProveedor(proveedor.name).then(() => proveedores.refrescar());
            }}
          />
        ))}
      </Seccion>

      <Seccion titulo="Uso reciente">
        {uso.error && <NotaError mensaje={uso.error} alReintentar={uso.refrescar} />}
        {!uso.error && registrosUso.length === 0 && (
          <Vacio>Sin llamadas registradas todavía.</Vacio>
        )}
        <div className="flex flex-col gap-1.5">
          {registrosUso.map((registro, indice) => (
            <div
              key={`${registro.ts}-${indice}`}
              className="flex items-center justify-between gap-2 rounded-xl border border-mur-borde/60 bg-mur-campo/50 px-3 py-2 text-xs"
            >
              <span className="min-w-0 truncate text-slate-300">
                {registro.provider}
                {registro.model ? ` · ${registro.model}` : ""}
              </span>
              <span className="shrink-0 text-mur-apagado">
                {registro.units} u · {registro.latency_ms} ms ·{" "}
                {registro.ok ? "ok" : "error"} · {tiempoRelativo(registro.ts)}
              </span>
            </div>
          ))}
        </div>
      </Seccion>

      {registrosUso.length > 0 && (
        <p className="text-center text-[11px] text-mur-apagado/60">
          Última actividad: {fechaHora(registrosUso[0].ts)}
        </p>
      )}
    </div>
  );
}