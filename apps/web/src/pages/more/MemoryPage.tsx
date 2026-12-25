// Memoria individual: lista por categoría, búsqueda, creación y borrado.

import { useState } from "react";
import { borrarMemoria, buscarMemoria, crearMemoria, listarMemoria } from "../../api/mur";
import type { Recuerdo } from "../../api/types";
import {
  AreaTexto,
  Boton,
  Campo,
  Desplegable,
  EntradaTexto,
  EncabezadoPagina,
  Insignia,
  NotaError,
  Seccion,
  Tarjeta,
  Vacio,
} from "../../components/ui";
import { useAccion, usePolling } from "../../hooks/usePolling";
import { fechaHora } from "../../lib/format";

const CATEGORIAS = ["IDENTITY", "SOCIAL", "EPISODIC", "OPERATIONAL", "KNOWLEDGE"];
const PRIVACIDADES = ["PRIVATE", "SHARED", "PUBLIC"];
const RETENCIONES = ["FOREVER", "SESSION"];

function FilaRecuerdo({ recuerdo, alBorrar }: { recuerdo: Recuerdo; alBorrar: () => void }) {
  return (
    <Desplegable
      resumen={
        <span className="flex items-center justify-between gap-2">
          <span className="min-w-0 truncate">{recuerdo.title || recuerdo.text.slice(0, 60) || "(sin título)"}</span>
          <Insignia tono={recuerdo.privacy === "PRIVATE" ? "neutral" : "info"}>
            {recuerdo.category}
          </Insignia>
        </span>
      }
    >
      <p className="mb-1 text-[11px] text-mur-apagado">
        {fechaHora(recuerdo.created_at)} · {recuerdo.privacy} · {recuerdo.retention} · tipo {recuerdo.kind}
      </p>
      {recuerdo.text && (
        <p className="mb-2 whitespace-pre-wrap text-xs text-slate-300">{recuerdo.text}</p>
      )}
      {Object.keys(recuerdo.body ?? {}).length > 0 && (
        <pre className="mb-2 max-h-32 overflow-auto rounded-lg bg-mur-campo p-2 text-[10px] text-slate-400">
          {JSON.stringify(recuerdo.body, null, 2)}
        </pre>
      )}
      <Boton
        variante="peligro"
        className="min-h-[40px] px-3 text-xs"
        onClick={() => {
          if (window.confirm("¿Borrar este recuerdo?")) void borrarMemoria(recuerdo.id).then(alBorrar);
        }}
      >
        Borrar
      </Boton>
    </Desplegable>
  );
}

export function MemoryPage() {
  const [consulta, setConsulta] = useState("");
  const [categoria, setCategoria] = useState("");
  const recuerdos = usePolling<{ memories?: Recuerdo[]; results?: Recuerdo[] }>(
    () =>
      consulta.trim()
        ? buscarMemoria(consulta.trim())
        : listarMemoria({ category: categoria || undefined, limit: 100 }),
    8000
  );
  const [mostrarFormulario, setMostrarFormulario] = useState(false);
  const [nuevaCategoria, setNuevaCategoria] = useState("EPISODIC");
  const [titulo, setTitulo] = useState("");
  const [texto, setTexto] = useState("");
  const [privacidad, setPrivacidad] = useState("PRIVATE");
  const [retencion, setRetencion] = useState("FOREVER");
  const crear = useAccion(async () => {
    await crearMemoria({
      category: nuevaCategoria,
      title: titulo.trim(),
      text: texto.trim(),
      privacy: privacidad,
      retention: retencion,
    });
    setTitulo("");
    setTexto("");
    setMostrarFormulario(false);
    recuerdos.refrescar();
  });

  const lista = recuerdos.datos
    ? recuerdos.datos.results ?? recuerdos.datos.memories ?? []
    : [];

  return (
    <div>
      <EncabezadoPagina titulo="Memoria" subtitulo="Recuerdos individuales del MUR" />

      <div className="mb-3 flex gap-2">
        <EntradaTexto
          placeholder="Buscar en memoria…"
          value={consulta}
          onChange={(evento) => setConsulta(evento.target.value)}
          aria-label="Buscar en memoria"
        />
        {consulta && (
          <Boton variante="secundario" onClick={() => setConsulta("")}>
            Limpiar
          </Boton>
        )}
      </div>

      {!consulta && (
        <div className="mb-4 flex flex-wrap gap-1.5">
          {["", ...CATEGORIAS].map((opcion) => (
            <button
              key={opcion || "todas"}
              onClick={() => setCategoria(opcion)}
              className={`min-h-[36px] rounded-full border px-3 text-[11px] font-medium ${
                categoria === opcion
                  ? "border-mur-accent/50 bg-mur-accent/15 text-mur-accent"
                  : "border-mur-borde bg-mur-campo text-mur-apagado"
              }`}
            >
              {opcion || "Todas"}
            </button>
          ))}
        </div>
      )}

      <Tarjeta className="mb-4">
        {!mostrarFormulario ? (
          <Boton variante="secundario" onClick={() => setMostrarFormulario(true)}>
            + Nuevo recuerdo
          </Boton>
        ) : (
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-semibold text-slate-200">Nuevo recuerdo</h3>
            <div className="grid grid-cols-2 gap-3">
              <Campo etiqueta="Categoría">
                {(props) => (
                  <select
                    {...props}
                    value={nuevaCategoria}
                    onChange={(evento) => setNuevaCategoria(evento.target.value)}
                    className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                  >
                    {CATEGORIAS.map((opcion) => (
                      <option key={opcion} value={opcion}>
                        {opcion}
                      </option>
                    ))}
                  </select>
                )}
              </Campo>
              <Campo etiqueta="Privacidad">
                {(props) => (
                  <select
                    {...props}
                    value={privacidad}
                    onChange={(evento) => setPrivacidad(evento.target.value)}
                    className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                  >
                    {PRIVACIDADES.map((opcion) => (
                      <option key={opcion} value={opcion}>
                        {opcion}
                      </option>
                    ))}
                  </select>
                )}
              </Campo>
            </div>
            <Campo etiqueta="Título">
              {(props) => (
                <EntradaTexto {...props} value={titulo} onChange={(evento) => setTitulo(evento.target.value)} />
              )}
            </Campo>
            <Campo etiqueta="Texto">
              {(props) => (
                <AreaTexto {...props} value={texto} onChange={(evento) => setTexto(evento.target.value)} />
              )}
            </Campo>
            <Campo etiqueta="Retención">
              {(props) => (
                <select
                  {...props}
                  value={retencion}
                  onChange={(evento) => setRetencion(evento.target.value)}
                  className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                >
                  {RETENCIONES.map((opcion) => (
                    <option key={opcion} value={opcion}>
                      {opcion}
                    </option>
                  ))}
                </select>
              )}
            </Campo>
            {crear.error && <NotaError mensaje={crear.error} />}
            <div className="flex gap-2">
              <Boton
                cargando={crear.cargando}
                disabled={!nuevaCategoria || (!titulo.trim() && !texto.trim())}
                onClick={() => void crear.ejecutar()}
              >
                Guardar
              </Boton>
              <Boton variante="secundario" onClick={() => setMostrarFormulario(false)}>
                Cancelar
              </Boton>
            </div>
          </div>
        )}
      </Tarjeta>

      <Seccion titulo={consulta ? `Resultados para “${consulta}”` : "Recuerdos"}>
        {recuerdos.error && (
          <NotaError mensaje={recuerdos.error} alReintentar={recuerdos.refrescar} />
        )}
        {!recuerdos.error && lista.length === 0 && (
          <Vacio>No hay recuerdos que coincidan.</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {lista.map((recuerdo) => (
            <FilaRecuerdo
              key={recuerdo.id}
              recuerdo={recuerdo}
              alBorrar={recuerdos.refrescar}
            />
          ))}
        </div>
      </Seccion>
    </div>
  );
}