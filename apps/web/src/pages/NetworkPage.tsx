// Red: descubrimiento, invitaciones, contactos, presentaciones y bloqueos.

import { useState, type ReactNode } from "react";
import {
  aceptarContacto,
  bloquearContacto,
  capacidadesDe,
  crearInvitacion,
  crearPresentacion,
  descubrir,
  desbloquearContacto,
  eliminarContacto,
  listarInvitaciones,
  listarPresentaciones,
  listarRelaciones,
  rechazarContacto,
  responderPresentacion,
  revocarInvitacion,
  unirseConCodigo,
  listarContactos,
} from "../api/mur";
import type { Relacion } from "../api/types";
import {
  AreaTexto,
  Boton,
  BotonCopiar,
  Campo,
  EntradaTexto,
  EncabezadoPagina,
  NotaError,
  Seccion,
  Segmentos,
  Tarjeta,
  Vacio,
} from "../components/ui";
import { useAccion, usePolling } from "../hooks/usePolling";
import { clasesEstado, etiquetaEstado, fechaHora, idCorto, nombrePar, tiempoRelativo } from "../lib/format";

type Segmento = "descubrimiento" | "invitaciones" | "contactos" | "presentaciones" | "bloqueos";

const ESTADOS_FILTRO = ["", "DISCOVERED", "INVITED", "PENDING", "CONNECTED", "BLOCKED"];

function FilaRelacion({
  relacion,
  children,
}: {
  relacion: Relacion;
  children?: ReactNode;
}) {
  return (
    <Tarjeta className="mb-2 p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-slate-200">
            {nombrePar(relacion.peer_mur_id, relacion.profile)}
          </p>
          <p className="mt-0.5 font-mono text-[11px] text-mur-apagado">
            {idCorto(relacion.peer_mur_id, 14)} · actualizado {tiempoRelativo(relacion.updated_at)}
          </p>
        </div>
        <span
          className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesEstado(relacion.state)}`}
        >
          {etiquetaEstado(relacion.state)}
        </span>
      </div>
      {relacion.capabilities.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {relacion.capabilities.slice(0, 4).map((capacidad) => (
            <span key={capacidad} className="rounded-full bg-mur-campo px-2 py-0.5 text-[11px] text-mur-apagado">
              {capacidad}
            </span>
          ))}
        </div>
      )}
      {children && <div className="mt-2 flex flex-wrap gap-2">{children}</div>}
    </Tarjeta>
  );
}

// ------------------------------------------------------------- descubrimiento
function Descubrimiento() {
  const [filtro, setFiltro] = useState("");
  const relaciones = usePolling(() => listarRelaciones(filtro || undefined), 8000);
  const [murId, setMurId] = useState("");
  const [endpoint, setEndpoint] = useState("");
  const descubrirAccion = useAccion(async () => {
    await descubrir(murId.trim(), endpoint.trim());
    setMurId("");
    setEndpoint("");
    relaciones.refrescar();
  });

  return (
    <div>
      <Tarjeta className="mb-4">
        <h3 className="mb-3 text-sm font-semibold text-slate-200">Descubrir MUR manualmente</h3>
        <div className="flex flex-col gap-3">
          <Campo etiqueta="MUR ID del par">
            {(props) => (
              <EntradaTexto
                {...props}
                placeholder="mur_…"
                value={murId}
                onChange={(evento) => setMurId(evento.target.value)}
              />
            )}
          </Campo>
          <Campo etiqueta="Endpoint (opcional)" ayuda="ws://ip:puerto/ws/node del otro nodo">
            {(props) => (
              <EntradaTexto
                {...props}
                placeholder="ws://192.168.1.50:8101/ws/node"
                value={endpoint}
                onChange={(evento) => setEndpoint(evento.target.value)}
              />
            )}
          </Campo>
          {descubrirAccion.error && <NotaError mensaje={descubrirAccion.error} />}
          <Boton
            variante="secundario"
            cargando={descubrirAccion.cargando}
            disabled={!murId.trim()}
            onClick={() => void descubrirAccion.ejecutar()}
          >
            Descubrir
          </Boton>
        </div>
      </Tarjeta>

      <Seccion titulo="Relaciones conocidas">
        <div className="mb-3">
          <Segmentos
            opciones={ESTADOS_FILTRO.map((estado) => ({
              valor: estado,
              etiqueta: estado === "" ? "Todas" : etiquetaEstado(estado),
            }))}
            valor={filtro}
            alCambiar={setFiltro}
          />
        </div>
        {relaciones.error && <NotaError mensaje={relaciones.error} alReintentar={relaciones.refrescar} />}
        {!relaciones.error && (relaciones.datos?.relationships ?? []).length === 0 && (
          <Vacio>No hay relaciones con ese estado.</Vacio>
        )}
        {(relaciones.datos?.relationships ?? []).map((relacion) => (
          <FilaRelacion key={relacion.id} relacion={relacion} />
        ))}
      </Seccion>
    </div>
  );
}

// --------------------------------------------------------------- invitaciones
function Invitaciones() {
  const invitaciones = usePolling(() => listarInvitaciones(true), 8000);
  const [endpoint, setEndpoint] = useState("");
  const [horas, setHoras] = useState("24");
  const [usos, setUsos] = useState("1");
  const [objetivo, setObjetivo] = useState("");
  const [codigoCreado, setCodigoCreado] = useState("");
  const crear = useAccion(async () => {
    const resultado = await crearInvitacion({
      endpoint: endpoint.trim(),
      expires_in_hours: Math.max(1, Number(horas) || 24),
      max_uses: Math.max(1, Number(usos) || 1),
      target_mur_id: objetivo.trim(),
    });
    setCodigoCreado(resultado.code);
    invitaciones.refrescar();
  });
  const [codigo, setCodigo] = useState("");
  const unirse = useAccion(async () => {
    await unirseConCodigo(codigo.trim());
    setCodigo("");
  });

  return (
    <div>
      <Tarjeta className="mb-4">
        <h3 className="mb-3 text-sm font-semibold text-slate-200">Crear invitación</h3>
        <div className="flex flex-col gap-3">
          <Campo etiqueta="Endpoint propio" ayuda="Vacío = el endpoint WS configurado en el nodo">
            {(props) => (
              <EntradaTexto
                {...props}
                placeholder="ws://…"
                value={endpoint}
                onChange={(evento) => setEndpoint(evento.target.value)}
              />
            )}
          </Campo>
          <div className="grid grid-cols-2 gap-3">
            <Campo etiqueta="Caducidad (horas)">
              {(props) => (
                <EntradaTexto
                  {...props}
                  type="number"
                  min={1}
                  value={horas}
                  onChange={(evento) => setHoras(evento.target.value)}
                />
              )}
            </Campo>
            <Campo etiqueta="Usos máximos">
              {(props) => (
                <EntradaTexto
                  {...props}
                  type="number"
                  min={1}
                  value={usos}
                  onChange={(evento) => setUsos(evento.target.value)}
                />
              )}
            </Campo>
          </div>
          <Campo etiqueta="MUR ID destino" ayuda="Opcional: restringe la invitación a un MUR concreto">
            {(props) => (
              <EntradaTexto
                {...props}
                placeholder="mur_…"
                value={objetivo}
                onChange={(evento) => setObjetivo(evento.target.value)}
              />
            )}
          </Campo>
          {crear.error && <NotaError mensaje={crear.error} />}
          <Boton cargando={crear.cargando} onClick={() => void crear.ejecutar()}>
            Generar código
          </Boton>
          {codigoCreado && (
            <div className="rounded-xl border border-mur-accent/40 bg-mur-accent/10 p-3">
              <p className="mb-1 text-xs font-semibold text-mur-accent">Código de invitación:</p>
              <p className="break-all font-mono text-[11px] text-slate-200">{codigoCreado}</p>
              <BotonCopiar texto={codigoCreado} />
            </div>
          )}
        </div>
      </Tarjeta>

      <Tarjeta className="mb-4">
        <h3 className="mb-3 text-sm font-semibold text-slate-200">Unirse con código</h3>
        <div className="flex flex-col gap-3">
          <AreaTexto
            placeholder="Pegá aquí el código de invitación recibido de otro MUR"
            value={codigo}
            onChange={(evento) => setCodigo(evento.target.value)}
          />
          {unirse.error && <NotaError mensaje={unirse.error} />}
          <p className="text-[11px] text-mur-apagado">
            Se verificará la firma y se enviará una solicitud de conexión al emisor.
          </p>
          <Boton
            variante="secundario"
            cargando={unirse.cargando}
            disabled={!codigo.trim()}
            onClick={() => void unirse.ejecutar()}
          >
            Unirse
          </Boton>
        </div>
      </Tarjeta>

      <Seccion titulo="Invitaciones">
        {invitaciones.error && (
          <NotaError mensaje={invitaciones.error} alReintentar={invitaciones.refrescar} />
        )}
        {!invitaciones.error && (invitaciones.datos?.invitations ?? []).length === 0 && (
          <Vacio>Todavía no generaste invitaciones.</Vacio>
        )}
        {(invitaciones.datos?.invitations ?? []).map((invitacion) => (
          <Tarjeta key={invitacion.id} className="mb-2 p-3">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-sm font-medium text-slate-200">
                  {invitacion.target_mur_id
                    ? `Para ${idCorto(invitacion.target_mur_id, 14)}`
                    : "Invitación abierta"}
                </p>
                <p className="mt-0.5 text-[11px] text-mur-apagado">
                  Usos {invitacion.uses}/{invitacion.max_uses} · caduca {fechaHora(invitacion.expires_at)}
                </p>
              </div>
              <span className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesEstado(invitacion.state)}`}>
                {etiquetaEstado(invitacion.state)}
              </span>
            </div>
            <p className="mt-2 break-all font-mono text-[10px] text-mur-apagado">
              {invitacion.code.slice(0, 48)}…
            </p>
            <div className="mt-1 flex gap-2">
              <BotonCopiar texto={invitacion.code} />
              {invitacion.state === "ACTIVE" && (
                <Boton
                  variante="peligro"
                  className="min-h-[36px] px-3 text-xs"
                  onClick={() => {
                    if (window.confirm("¿Revocar esta invitación?")) {
                      void revocarInvitacion(invitacion.invite_id).then(() => invitaciones.refrescar());
                    }
                  }}
                >
                  Revocar
                </Boton>
              )}
            </div>
          </Tarjeta>
        ))}
      </Seccion>
    </div>
  );
}

// ------------------------------------------------------------------ contactos
function Contactos() {
  const contactos = usePolling(listarContactos, 8000);
  const relaciones = usePolling(() => listarRelaciones(), 8000);
  const [capacidades, setCapacidades] = useState<Record<string, string[]>>({});

  const pendientes = (relaciones.datos?.relationships ?? []).filter(
    (relacion) => relacion.state === "PENDING"
  );
  const conectados = contactos.datos?.contacts ?? [];

  const verCapacidades = async (peer: string) => {
    try {
      const datos = await capacidadesDe(peer);
      setCapacidades((prev) => ({ ...prev, [peer]: datos.capabilities }));
    } catch {
      // sin capacidades visible en este momento
    }
  };

  return (
    <div>
      <Seccion titulo="Solicitudes pendientes">
        {pendientes.length === 0 ? (
          <Vacio>No hay solicitudes de conexión pendientes.</Vacio>
        ) : (
          pendientes.map((solicitud) => (
            <FilaRelacion key={solicitud.id} relacion={solicitud}>
              <Boton
                className="min-h-[40px] px-3 text-xs"
                onClick={() => {
                  void aceptarContacto(solicitud.peer_mur_id).then(() => {
                    contactos.refrescar();
                    relaciones.refrescar();
                  });
                }}
              >
                Aceptar
              </Boton>
              <Boton
                variante="peligro"
                className="min-h-[40px] px-3 text-xs"
                onClick={() => {
                  void rechazarContacto(solicitud.peer_mur_id).then(() => relaciones.refrescar());
                }}
              >
                Rechazar
              </Boton>
            </FilaRelacion>
          ))
        )}
      </Seccion>

      <Seccion titulo="Contactos conectados">
        {contactos.error && (
          <NotaError mensaje={contactos.error} alReintentar={contactos.refrescar} />
        )}
        {!contactos.error && conectados.length === 0 && (
          <Vacio>Sin contactos conectados todavía.</Vacio>
        )}
        {conectados.map((contacto) => (
          <FilaRelacion key={contacto.peer_mur_id} relacion={contacto}>
            <Boton
              variante="secundario"
              className="min-h-[40px] px-3 text-xs"
              onClick={() => void verCapacidades(contacto.peer_mur_id)}
            >
              Capacidades
            </Boton>
            <Boton
              variante="peligro"
              className="min-h-[40px] px-3 text-xs"
              onClick={() => {
                if (window.confirm(`¿Bloquear a ${nombrePar(contacto.peer_mur_id, contacto.profile)}?`)) {
                  void bloquearContacto(contacto.peer_mur_id).then(() => {
                    contactos.refrescar();
                    relaciones.refrescar();
                  });
                }
              }}
            >
              Bloquear
            </Boton>
            {capacidades[contacto.peer_mur_id] && (
              <p className="w-full text-[11px] text-mur-apagado">
                Capacidades: {capacidades[contacto.peer_mur_id].join(", ") || "ninguna declarada"}
              </p>
            )}
          </FilaRelacion>
        ))}
      </Seccion>
    </div>
  );
}

// -------------------------------------------------------------- presentaciones
function Presentaciones() {
  const presentaciones = usePolling(listarPresentaciones, 8000);
  const contactos = usePolling(listarContactos, 15000);
  const [sujetoA, setSujetoA] = useState("");
  const [sujetoB, setSujetoB] = useState("");
  const [mensaje, setMensaje] = useState("");
  const crear = useAccion(async () => {
    await crearPresentacion(sujetoA, sujetoB, mensaje.trim());
    setSujetoA("");
    setSujetoB("");
    setMensaje("");
    presentaciones.refrescar();
  });
  const listaContactos = contactos.datos?.contacts ?? [];

  return (
    <div>
      <Tarjeta className="mb-4">
        <h3 className="mb-3 text-sm font-semibold text-slate-200">Presentar dos contactos</h3>
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-3">
            <Campo etiqueta="MUR A">
              {(props) => (
                <select
                  {...props}
                  value={sujetoA}
                  onChange={(evento) => setSujetoA(evento.target.value)}
                  className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                >
                  <option value="">— elegir —</option>
                  {listaContactos.map((contacto) => (
                    <option key={contacto.peer_mur_id} value={contacto.peer_mur_id}>
                      {nombrePar(contacto.peer_mur_id, contacto.profile)}
                    </option>
                  ))}
                </select>
              )}
            </Campo>
            <Campo etiqueta="MUR B">
              {(props) => (
                <select
                  {...props}
                  value={sujetoB}
                  onChange={(evento) => setSujetoB(evento.target.value)}
                  className="min-h-[44px] w-full rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
                >
                  <option value="">— elegir —</option>
                  {listaContactos.map((contacto) => (
                    <option key={contacto.peer_mur_id} value={contacto.peer_mur_id}>
                      {nombrePar(contacto.peer_mur_id, contacto.profile)}
                    </option>
                  ))}
                </select>
              )}
            </Campo>
          </div>
          <Campo etiqueta="Mensaje" ayuda="Opcional: contexto para la presentación">
            {(props) => (
              <AreaTexto {...props} value={mensaje} onChange={(evento) => setMensaje(evento.target.value)} />
            )}
          </Campo>
          {crear.error && <NotaError mensaje={crear.error} />}
          <Boton
            cargando={crear.cargando}
            disabled={!sujetoA || !sujetoB || sujetoA === sujetoB}
            onClick={() => void crear.ejecutar()}
          >
            Presentar
          </Boton>
        </div>
      </Tarjeta>

      <Seccion titulo="Presentaciones">
        {presentaciones.error && (
          <NotaError mensaje={presentaciones.error} alReintentar={presentaciones.refrescar} />
        )}
        {!presentaciones.error && (presentaciones.datos?.presentations ?? []).length === 0 && (
          <Vacio>Sin presentaciones.</Vacio>
        )}
        {(presentaciones.datos?.presentations ?? []).map((presentacion) => (
          <Tarjeta key={presentacion.id} className="mb-2 p-3">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-200">
                  {nombrePar(presentacion.counterpart_mur_id, presentacion.counterpart_profile)}
                </p>
                <p className="mt-0.5 text-[11px] text-mur-apagado">
                  {presentacion.role === "PRESENTER" ? "Presentaste a" : "Presentado por"}{" "}
                  {idCorto(presentacion.presenter_mur_id, 10)} · {tiempoRelativo(presentacion.created_at)}
                </p>
                {presentacion.message && (
                  <p className="mt-1 text-xs text-slate-400">“{presentacion.message}”</p>
                )}
              </div>
              <span className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${clasesEstado(presentacion.state)}`}>
                {etiquetaEstado(presentacion.state)}
              </span>
            </div>
            {presentacion.state === "PENDING" && (
              <div className="mt-2 flex gap-2">
                <Boton
                  className="min-h-[40px] px-3 text-xs"
                  onClick={() => {
                    void responderPresentacion(presentacion.id, true).then(() => presentaciones.refrescar());
                  }}
                >
                  Aceptar
                </Boton>
                <Boton
                  variante="peligro"
                  className="min-h-[40px] px-3 text-xs"
                  onClick={() => {
                    void responderPresentacion(presentacion.id, false).then(() => presentaciones.refrescar());
                  }}
                >
                  Rechazar
                </Boton>
              </div>
            )}
          </Tarjeta>
        ))}
      </Seccion>
    </div>
  );
}

// ------------------------------------------------------------------- bloqueos
function Bloqueos() {
  const bloqueados = usePolling(() => listarRelaciones("BLOCKED"), 8000);
  return (
    <div>
      {bloqueados.error && (
        <NotaError mensaje={bloqueados.error} alReintentar={bloqueados.refrescar} />
      )}
      {!bloqueados.error && (bloqueados.datos?.relationships ?? []).length === 0 && (
        <Vacio>No hay contactos bloqueados.</Vacio>
      )}
      {(bloqueados.datos?.relationships ?? []).map((relacion) => (
        <FilaRelacion key={relacion.id} relacion={relacion}>
          <Boton
            variante="secundario"
            className="min-h-[40px] px-3 text-xs"
            onClick={() => {
              void desbloquearContacto(relacion.peer_mur_id).then(() => bloqueados.refrescar());
            }}
          >
            Desbloquear
          </Boton>
          <Boton
            variante="peligro"
            className="min-h-[40px] px-3 text-xs"
            onClick={() => {
              if (window.confirm(`¿Eliminar la relación con ${nombrePar(relacion.peer_mur_id, relacion.profile)}?`)) {
                void eliminarContacto(relacion.peer_mur_id).then(() => bloqueados.refrescar());
              }
            }}
          >
            Eliminar relación
          </Boton>
        </FilaRelacion>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------- página
export function NetworkPage() {
  const [segmento, setSegmento] = useState<Segmento>("descubrimiento");
  return (
    <div>
      <EncabezadoPagina titulo="Red" subtitulo="Relaciones, invitaciones y presentaciones" />
      <div className="mb-4">
        <Segmentos
          opciones={[
            { valor: "descubrimiento", etiqueta: "Descubrimiento" },
            { valor: "invitaciones", etiqueta: "Invitaciones" },
            { valor: "contactos", etiqueta: "Contactos" },
            { valor: "presentaciones", etiqueta: "Presentaciones" },
            { valor: "bloqueos", etiqueta: "Bloqueos" },
          ]}
          valor={segmento}
          alCambiar={setSegmento}
        />
      </div>
      {segmento === "descubrimiento" && <Descubrimiento />}
      {segmento === "invitaciones" && <Invitaciones />}
      {segmento === "contactos" && <Contactos />}
      {segmento === "presentaciones" && <Presentaciones />}
      {segmento === "bloqueos" && <Bloqueos />}
    </div>
  );
}