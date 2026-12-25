// Conocimiento compartido: publicar, buscar y compartir con contactos.

import { useState } from "react";
import {
  buscarConocimiento,
  listarConocimiento,
  listarContactos,
  publicarConocimiento,
  compartirConocimiento,
} from "../../api/mur";
import type { Conocimiento } from "../../api/types";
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
import { fechaHora, idCorto, nombrePar } from "../../lib/format";

const PERMISOS = ["use", "revalidate", "share"];

export function KnowledgePage() {
  const [consulta, setConsulta] = useState("");
  const conocimiento = usePolling<{ knowledge?: Conocimiento[]; results?: Conocimiento[] }>(
    () =>
      consulta.trim()
        ? buscarConocimiento(consulta.trim())
        : listarConocimiento(),
    10000
  );
  const contactos = usePolling(listarContactos, 20000);
  const [mostrarFormulario, setMostrarFormulario] = useState(false);
  const [titulo, setTitulo] = useState("");
  const [cuerpo, setCuerpo] = useState("");
  const [etiquetas, setEtiquetas] = useState("");
  const [permisos, setPermisos] = useState<string[]>(["use"]);
  const [compartirCon, setCompartirCon] = useState<Record<string, string>>({});
  const [avisos, setAvisos] = useState<Record<string, string>>({});

  const publicar = useAccion(async () => {
    await publicarConocimiento({
      title: titulo.trim(),
      body: cuerpo.trim(),
      tags: etiquetas
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean),
      permissions: permisos.length ? permisos : ["use"],
    });
    setTitulo("");
    setCuerpo("");
    setEtiquetas("");
    setMostrarFormulario(false);
    conocimiento.refrescar();
  });

  const compartir = async (id: string) => {
    const peer = compartirCon[id];
    if (!peer) return;
    try {
      await compartirConocimiento(id, peer);
      setAvisos((prev) => ({ ...prev, [id]: `Compartido con ${idCorto(peer, 10)} ✓` }));
      conocimiento.refrescar();
    } catch (error) {
      setAvisos((prev) => ({
        ...prev,
        [id]: error instanceof Error ? error.message : "Error al compartir",
      }));
    }
  };

  const datos = conocimiento.datos;
  const lista: Conocimiento[] = datos
    ? datos.results ?? datos.knowledge ?? []
    : [];
  const listaContactos = contactos.datos?.contacts ?? [];

  return (
    <div>
      <EncabezadoPagina
        titulo="Conocimiento"
        subtitulo="Elementos compartibles con procedencia y permisos"
      />

      <div className="mb-4">
        <EntradaTexto
          placeholder="Buscar conocimiento…"
          value={consulta}
          onChange={(evento) => setConsulta(evento.target.value)}
          aria-label="Buscar conocimiento"
        />
      </div>

      <Tarjeta className="mb-4">
        {!mostrarFormulario ? (
          <Boton variante="secundario" onClick={() => setMostrarFormulario(true)}>
            + Publicar conocimiento
          </Boton>
        ) : (
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-semibold text-slate-200">Publicar</h3>
            <Campo etiqueta="Título">
              {(props) => (
                <EntradaTexto {...props} value={titulo} onChange={(evento) => setTitulo(evento.target.value)} />
              )}
            </Campo>
            <Campo etiqueta="Cuerpo">
              {(props) => (
                <AreaTexto
                  {...props}
                  rows={5}
                  value={cuerpo}
                  onChange={(evento) => setCuerpo(evento.target.value)}
                />
              )}
            </Campo>
            <Campo etiqueta="Etiquetas" ayuda="Separadas por comas">
              {(props) => (
                <EntradaTexto {...props} value={etiquetas} onChange={(evento) => setEtiquetas(evento.target.value)} />
              )}
            </Campo>
            <fieldset className="flex flex-col gap-1.5">
              <legend className="text-xs font-medium text-mur-apagado">Permisos</legend>
              {PERMISOS.map((permiso) => (
                <label key={permiso} className="flex min-h-[44px] items-center gap-2 text-sm text-slate-300">
                  <input
                    type="checkbox"
                    className="h-5 w-5 accent-cyan-400"
                    checked={permisos.includes(permiso)}
                    onChange={(evento) =>
                      setPermisos((prev) =>
                        evento.target.checked
                          ? [...prev, permiso]
                          : prev.filter((item) => item !== permiso)
                      )
                    }
                  />
                  {permiso}
                </label>
              ))}
            </fieldset>
            {publicar.error && <NotaError mensaje={publicar.error} />}
            <div className="flex gap-2">
              <Boton
                cargando={publicar.cargando}
                disabled={!titulo.trim() || !cuerpo.trim()}
                onClick={() => void publicar.ejecutar()}
              >
                Publicar
              </Boton>
              <Boton variante="secundario" onClick={() => setMostrarFormulario(false)}>
                Cancelar
              </Boton>
            </div>
          </div>
        )}
      </Tarjeta>

      <Seccion titulo={consulta ? `Resultados para “${consulta}”` : "Publicados"}>
        {conocimiento.error && (
          <NotaError mensaje={conocimiento.error} alReintentar={conocimiento.refrescar} />
        )}
        {!conocimiento.error && lista.length === 0 && (
          <Vacio>Sin conocimiento todavía.</Vacio>
        )}
        <div className="flex flex-col gap-2">
          {lista.map((item) => (
            <Desplegable
              key={item.id}
              resumen={
                <span className="flex items-center justify-between gap-2">
                  <span className="min-w-0 truncate">{item.title}</span>
                  <Insignia tono={item.source === "created" ? "acento" : "info"}>
                    {item.source === "created" ? "propio" : "recibido"}
                  </Insignia>
                </span>
              }
            >
              <p className="mb-2 text-[11px] text-mur-apagado">
                {fechaHora(item.created_at)} · autor {idCorto(item.author_mur_id, 10)} · permisos:{" "}
                {item.permissions.join(", ") || "—"}
              </p>
              <p className="mb-2 whitespace-pre-wrap text-xs text-slate-300">{item.body}</p>
              {item.tags.length > 0 && (
                <div className="mb-2 flex flex-wrap gap-1">
                  {item.tags.map((tag) => (
                    <span key={tag} className="rounded-full bg-mur-campo px-2 py-0.5 text-[10px] text-mur-apagado">
                      #{tag}
                    </span>
                  ))}
                </div>
              )}
              {item.permissions.includes("share") && listaContactos.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 border-t border-mur-borde pt-2">
                  <select
                    aria-label="Compartir con"
                    value={compartirCon[item.id] ?? ""}
                    onChange={(evento) =>
                      setCompartirCon((prev) => ({ ...prev, [item.id]: evento.target.value }))
                    }
                    className="min-h-[40px] flex-1 rounded-xl border border-mur-borde bg-mur-campo px-2 text-xs text-slate-100"
                  >
                    <option value="">— elegir contacto —</option>
                    {listaContactos.map((contacto) => (
                      <option key={contacto.peer_mur_id} value={contacto.peer_mur_id}>
                        {nombrePar(contacto.peer_mur_id, contacto.profile)}
                      </option>
                    ))}
                  </select>
                  <Boton
                    variante="secundario"
                    className="min-h-[40px] px-3 text-xs"
                    disabled={!compartirCon[item.id]}
                    onClick={() => void compartir(item.id)}
                  >
                    Compartir
                  </Boton>
                  {avisos[item.id] && (
                    <p className="w-full text-[11px] text-mur-apagado">{avisos[item.id]}</p>
                  )}
                </div>
              )}
            </Desplegable>
          ))}
        </div>
      </Seccion>
      {consulta && (
        <p className="mt-2 text-center text-[11px] text-mur-apagado">
          Búsqueda en el nodo · {lista.length} resultado{lista.length === 1 ? "" : "s"}
        </p>
      )}
    </div>
  );
}