// Mensajes: conversaciones, hilo con el par seleccionado y estado de sesión.

import { useEffect, useRef, useState } from "react";
import {
  cerrarSesion,
  enviarMensaje,
  listarConversaciones,
  listarContactos,
  listarMensajes,
  listarSesiones,
} from "../api/mur";
import type { Mensaje } from "../api/types";
import {
  AreaTexto,
  Boton,
  EncabezadoPagina,
  Insignia,
  NotaError,
  Vacio,
} from "../components/ui";
import { useAccion, usePolling } from "../hooks/usePolling";
import { hora, idCorto, nombrePar, tiempoRelativo } from "../lib/format";

function Burbuja({ mensaje }: { mensaje: Mensaje }) {
  const envio = mensaje.direction === "out";
  return (
    <div className={`flex ${envio ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[80%] rounded-2xl px-3 py-2 text-sm ${
          envio
            ? "rounded-br-md bg-mur-accent/20 text-slate-100"
            : "rounded-bl-md bg-mur-campo text-slate-200"
        }`}
      >
        <p className="whitespace-pre-wrap break-words">{mensaje.text || "(sin texto)"}</p>
        <p className="mt-1 text-right text-[10px] text-mur-apagado">
          {hora(mensaje.ts)}
          {envio && (mensaje.delivered ? " ✓✓" : " ✓")}
        </p>
      </div>
    </div>
  );
}

function Hilo({
  peer,
  nombre,
  alVolver,
}: {
  peer: string;
  nombre: string;
  alVolver: () => void;
}) {
  const mensajes = usePolling(() => listarMensajes(peer, 100), 4000);
  const sesiones = usePolling(listarSesiones, 5000);
  const [texto, setTexto] = useState("");
  const fondoRef = useRef<HTMLDivElement>(null);

  const enviar = useAccion(async () => {
    const contenido = texto.trim();
    if (!contenido) return;
    await enviarMensaje(peer, contenido);
    setTexto("");
    mensajes.refrescar();
  });

  // Desplaza al final cuando llegan mensajes nuevos.
  const cantidad = mensajes.datos?.messages.length ?? 0;
  useEffect(() => {
    fondoRef.current?.scrollIntoView({ block: "nearest" });
  }, [cantidad]);

  const sesion = (sesiones.datos?.sessions ?? []).find(
    (item) => item.peer_mur_id === peer && item.state === "established"
  );
  const lista: Mensaje[] = mensajes.datos?.messages ?? [];

  return (
    <div className="flex min-h-[70vh] flex-col">
      <div className="mb-3 flex items-center gap-2">
        <button
          onClick={alVolver}
          aria-label="Volver a conversaciones"
          className="min-h-[44px] min-w-[44px] rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-300"
        >
          ←
        </button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-base font-bold text-slate-100">{nombre}</h2>
          <p className="truncate font-mono text-[11px] text-mur-apagado">{idCorto(peer, 16)}</p>
        </div>
        {sesion ? (
          <Insignia tono="exito">Sesión establecida</Insignia>
        ) : (
          <Insignia tono="neutral">Sin sesión</Insignia>
        )}
        {sesion && (
          <Boton
            variante="peligro"
            className="min-h-[40px] px-3 text-xs"
            onClick={() => {
              if (window.confirm(`¿Cerrar la sesión con ${nombre}?`)) {
                void cerrarSesion(peer).then(() => sesiones.refrescar());
              }
            }}
          >
            Cerrar
          </Boton>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-2 overflow-y-auto pb-3">
        {mensajes.error && <NotaError mensaje={mensajes.error} alReintentar={mensajes.refrescar} />}
        {!mensajes.error && lista.length === 0 && mensajes.datos && (
          <Vacio>Sin mensajes con este par. Escribe el primero.</Vacio>
        )}
        {lista.map((mensaje) => (
          <Burbuja key={mensaje.id} mensaje={mensaje} />
        ))}
        <div ref={fondoRef} />
      </div>

      <div className="sticky bottom-0 flex items-end gap-2 border-t border-mur-borde bg-mur-fondo pt-3">
        <AreaTexto
          rows={1}
          placeholder="Escribe un mensaje…"
          value={texto}
          onChange={(evento) => setTexto(evento.target.value)}
          onKeyDown={(evento) => {
            if (evento.key === "Enter" && !evento.shiftKey) {
              evento.preventDefault();
              void enviar.ejecutar();
            }
          }}
          className="min-h-[44px] flex-1"
        />
        <Boton
          cargando={enviar.cargando}
          disabled={!texto.trim()}
          onClick={() => void enviar.ejecutar()}
          className="min-w-[44px] px-4"
        >
          Enviar
        </Boton>
      </div>
      {enviar.error && (
        <p role="alert" className="mt-2 text-xs text-rose-300">
          {enviar.error}
        </p>
      )}
    </div>
  );
}

export function MessagesPage() {
  const conversaciones = usePolling(listarConversaciones, 6000);
  const contactos = usePolling(listarContactos, 15000);
  const [peer, setPeer] = useState<string | null>(null);
  const [nuevoPeer, setNuevoPeer] = useState("");

  const nombreDe = (peerMurId: string): string => {
    const contacto = (contactos.datos?.contacts ?? []).find(
      (item) => item.peer_mur_id === peerMurId
    );
    return nombrePar(peerMurId, contacto?.profile);
  };

  if (peer) {
    return (
      <div>
        <Hilo peer={peer} nombre={nombreDe(peer)} alVolver={() => setPeer(null)} />
      </div>
    );
  }

  const lista = conversaciones.datos?.conversations ?? [];
  const contactosDisponibles = (contactos.datos?.contacts ?? []).filter(
    (contacto) => !lista.some((item) => item.peer_mur_id === contacto.peer_mur_id)
  );

  return (
    <div>
      <EncabezadoPagina
        titulo="Mensajes"
        subtitulo="Conversaciones con otros MURs"
      />
      <h2 className="sr-only">Conversaciones</h2>

      {conversaciones.error && (
        <NotaError mensaje={conversaciones.error} alReintentar={conversaciones.refrescar} />
      )}
      {!conversaciones.error && lista.length === 0 && (
        <Vacio>Todavía no hay conversaciones.</Vacio>
      )}

      <ul className="mb-4 flex flex-col gap-2">
        {lista.map((item) => (
          <li key={item.conv_id || item.peer_mur_id}>
            <button
              onClick={() => setPeer(item.peer_mur_id)}
              className="flex min-h-[64px] w-full items-center justify-between gap-3 rounded-2xl border border-mur-borde bg-mur-panel p-3 text-left active:bg-mur-campo"
            >
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-200">
                  {nombreDe(item.peer_mur_id)}
                </p>
                <p className="mt-0.5 text-[11px] text-mur-apagado">
                  {item.count} mensajes · {tiempoRelativo(item.last_ts)}
                </p>
              </div>
              <span aria-hidden className="text-mur-apagado">
                ›
              </span>
            </button>
          </li>
        ))}
      </ul>

      {contactosDisponibles.length > 0 && (
        <div className="rounded-2xl border border-mur-borde bg-mur-panel p-3">
          <p className="mb-2 text-xs font-semibold text-mur-apagado">Iniciar conversación</p>
          <div className="flex gap-2">
            <select
              aria-label="Contacto"
              value={nuevoPeer}
              onChange={(evento) => setNuevoPeer(evento.target.value)}
              className="min-h-[44px] flex-1 rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-slate-100"
            >
              <option value="">— elegir contacto —</option>
              {contactosDisponibles.map((contacto) => (
                <option key={contacto.peer_mur_id} value={contacto.peer_mur_id}>
                  {nombrePar(contacto.peer_mur_id, contacto.profile)}
                </option>
              ))}
            </select>
            <Boton disabled={!nuevoPeer} onClick={() => setPeer(nuevoPeer)}>
              Abrir
            </Boton>
          </div>
        </div>
      )}
    </div>
  );
}