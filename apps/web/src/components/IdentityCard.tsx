// Tarjeta de identidad del MUR (nombre, id, fingerprint, endpoint WS).

import { useState } from "react";
import type { Identidad } from "../api/types";
import { idCorto } from "../lib/format";
import { Boton, BotonCopiar, BotonCopiar as _noop, Campo, EntradaTexto, AreaTexto, Tarjeta } from "./ui";

interface IdentityCardProps {
  identidad: Identidad;
  /** Guardado del perfil (PATCH /api/identity); opcional. */
  alGuardar?: (cambios: {
    name: string;
    description: string;
    capabilities: string[];
    interests: string[];
  }) => Promise<void>;
}

function separarLista(valor: string): string[] {
  return valor
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function IdentityCard({ identidad, alGuardar }: IdentityCardProps) {
  const [editando, setEditando] = useState(false);
  const [nombre, setNombre] = useState(identidad.profile.name);
  const [descripcion, setDescripcion] = useState(identidad.profile.description);
  const [capacidades, setCapacidades] = useState(
    identidad.profile.capabilities.join(", ")
  );
  const [intereses, setIntereses] = useState(identidad.profile.interests.join(", "));
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");

  const guardar = async () => {
    if (!alGuardar) return;
    setGuardando(true);
    setError("");
    try {
      await alGuardar({
        name: nombre.trim(),
        description: descripcion.trim(),
        capabilities: separarLista(capacidades),
        interests: separarLista(intereses),
      });
      setEditando(false);
    } catch (errorGuardado) {
      setError(errorGuardado instanceof Error ? errorGuardado.message : "Error al guardar");
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Tarjeta className="border-mur-accent/25 bg-gradient-to-br from-mur-panel to-mur-campo">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="truncate text-lg font-bold text-slate-100" data-testid="nombre-mur">
            {identidad.profile.name || "MUR sin nombre"}
          </h2>
          <p className="mt-0.5 text-xs text-mur-apagado">
            {identidad.profile.description}
          </p>
        </div>
        {alGuardar && (
          <button
            onClick={() => setEditando((v) => !v)}
            className="min-h-[44px] shrink-0 rounded-lg px-3 text-xs font-semibold text-mur-accent hover:bg-mur-accent/10"
          >
            {editando ? "Cancelar" : "Editar"}
          </button>
        )}
      </div>

      <dl className="mt-3 grid grid-cols-1 gap-2 text-xs">
        <div className="flex items-center justify-between gap-2">
          <dt className="text-mur-apagado">MUR ID</dt>
          <dd className="flex items-center gap-1 font-mono text-slate-300">
            <span data-testid="mur-id">{idCorto(identidad.mur_id, 12)}</span>
            <BotonCopiar texto={identidad.mur_id} />
          </dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-mur-apagado">Fingerprint</dt>
          <dd className="flex items-center gap-1 font-mono text-slate-300">
            <span data-testid="fingerprint">{identidad.fingerprint}</span>
            <BotonCopiar texto={identidad.fingerprint} />
          </dd>
        </div>
        <div className="flex items-center justify-between gap-2">
          <dt className="text-mur-apagado">Endpoint WS</dt>
          <dd className="truncate font-mono text-slate-300" title={identidad.ws_endpoint}>
            {identidad.ws_endpoint || "—"}
          </dd>
        </div>
        {identidad.profile.capabilities.length > 0 && (
          <div className="flex items-start justify-between gap-2">
            <dt className="shrink-0 text-mur-apagado">Capacidades</dt>
            <dd className="flex flex-wrap justify-end gap-1">
              {identidad.profile.capabilities.map((capacidad) => (
                <span
                  key={capacidad}
                  className="rounded-full bg-mur-accent/10 px-2 py-0.5 text-[11px] text-mur-accent"
                >
                  {capacidad}
                </span>
              ))}
            </dd>
          </div>
        )}
      </dl>

      {editando && alGuardar && (
        <div className="mt-4 flex flex-col gap-3 border-t border-mur-borde pt-4">
          <Campo etiqueta="Nombre">
            {(props) => (
              <EntradaTexto
                {...props}
                value={nombre}
                onChange={(evento) => setNombre(evento.target.value)}
              />
            )}
          </Campo>
          <Campo etiqueta="Descripción">
            {(props) => (
              <AreaTexto
                {...props}
                value={descripcion}
                onChange={(evento) => setDescripcion(evento.target.value)}
              />
            )}
          </Campo>
          <Campo etiqueta="Capacidades" ayuda="Separadas por comas">
            {(props) => (
              <EntradaTexto
                {...props}
                value={capacidades}
                onChange={(evento) => setCapacidades(evento.target.value)}
              />
            )}
          </Campo>
          <Campo etiqueta="Intereses" ayuda="Separados por comas">
            {(props) => (
              <EntradaTexto
                {...props}
                value={intereses}
                onChange={(evento) => setIntereses(evento.target.value)}
              />
            )}
          </Campo>
          {error && <p className="text-xs text-rose-300">{error}</p>}
          <Boton onClick={guardar} cargando={guardando}>
            Guardar perfil
          </Boton>
        </div>
      )}
    </Tarjeta>
  );
}