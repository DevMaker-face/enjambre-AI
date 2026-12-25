// Pantalla de login: token del nodo + prueba de conexión (GET health + identidad).

import { useState } from "react";
import {
  ApiError,
  baseUrl,
  guardarBaseUrl,
  guardarToken,
  mensajeError,
  obtenerToken,
} from "../api/client";
import { obtenerIdentidad, obtenerSalud } from "../api/mur";
import { Boton, Campo, EntradaTexto, Tarjeta } from "../components/ui";

export function LoginPage({ alConectar }: { alConectar: () => void }) {
  const [token, setToken] = useState(obtenerToken);
  const [url, setUrl] = useState(baseUrl());
  const [avanzado, setAvanzado] = useState(false);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState("");
  const [mostrarToken, setMostrarToken] = useState(false);

  const probar = async () => {
    const limpio = token.trim();
    if (!limpio) {
      setError("Escribe el token del nodo.");
      return;
    }
    setCargando(true);
    setError("");
    try {
      // La URL base puede cambiarse antes de validar (se aplica de inmediato).
      guardarBaseUrl(url);
      // 1) Salud pública del nodo.
      const salud = await obtenerSalud();
      if (salud.status !== "ok") {
        throw new ApiError(503, "SALUD", `El nodo respondió con estado: ${salud.status}`);
      }
      // 2) Valida el token contra una ruta protegida.
      guardarToken(limpio);
      await obtenerIdentidad();
      alConectar();
    } catch (errorLogin) {
      // Si el token era inválido, no lo dejamos guardado.
      guardarToken("");
      setError(mensajeError(errorLogin));
    } finally {
      setCargando(false);
    }
  };

  return (
    <div className="flex min-h-screen justify-center bg-mur-exterior">
      <div className="flex min-h-screen w-full max-w-[480px] flex-col justify-center bg-mur-fondo px-5 py-10">
        <div className="mb-8 text-center">
          <div
            aria-hidden
            className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-mur-accent to-mur-violeta"
          >
            <svg viewBox="0 0 24 24" className="h-8 w-8 text-mur-fondo" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <circle cx="12" cy="5" r="2.2" />
              <circle cx="5" cy="18" r="2.2" />
              <circle cx="19" cy="18" r="2.2" />
              <path d="M10.9 6.9 6.1 16.1M13.1 6.9l4.8 9.2M7.2 18h9.6" />
            </svg>
          </div>
          <h1 className="text-2xl font-bold tracking-wide text-slate-100">MUR</h1>
          <p className="mt-1 text-sm text-mur-apagado">
            Conectar con tu nodo
          </p>
        </div>

        <Tarjeta className="flex flex-col gap-4">
          <Campo
            etiqueta="Token de acceso del nodo"
            ayuda="Lo muestra la terminal al iniciar el nodo (MUR_TOKEN)."
          >
            {(props) => (
              <div className="flex gap-2">
                <EntradaTexto
                  {...props}
                  type={mostrarToken ? "text" : "password"}
                  autoComplete="off"
                  placeholder="pegá el token del nodo"
                  value={token}
                  onChange={(evento) => setToken(evento.target.value)}
                  onKeyDown={(evento) => {
                    if (evento.key === "Enter") void probar();
                  }}
                />
                <button
                  type="button"
                  onClick={() => setMostrarToken((v) => !v)}
                  aria-label={mostrarToken ? "Ocultar token" : "Mostrar token"}
                  className="min-h-[44px] min-w-[44px] rounded-xl border border-mur-borde bg-mur-campo px-3 text-sm text-mur-apagado"
                >
                  {mostrarToken ? "🙈" : "👁"}
                </button>
              </div>
            )}
          </Campo>

          {error && (
            <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200">
              {error}
            </p>
          )}

          <Boton onClick={probar} cargando={cargando}>
            Probar conexión
          </Boton>

          <div className="border-t border-mur-borde pt-3">
            <button
              onClick={() => setAvanzado((v) => !v)}
              className="min-h-[44px] text-xs font-medium text-mur-apagado underline underline-offset-4"
            >
              {avanzado ? "Ocultar opciones" : "Opciones avanzadas"}
            </button>
            {avanzado && (
              <div className="mt-2">
                <Campo
                  etiqueta="URL del nodo (API REST)"
                  ayuda="Por defecto http://127.0.0.1:8101. En un teléfono, usa la IP LAN del nodo."
                >
                  {(props) => (
                    <EntradaTexto
                      {...props}
                      type="url"
                      inputMode="url"
                      placeholder="http://127.0.0.1:8101"
                      value={url}
                      onChange={(evento) => setUrl(evento.target.value)}
                    />
                  )}
                </Campo>
              </div>
            )}
          </div>
        </Tarjeta>

        <p className="mt-6 text-center text-[11px] leading-relaxed text-mur-apagado/70">
          El token solo se guarda en este dispositivo. La gobernanza y la
          criptografía viven en el nodo, nunca en la app.
        </p>
      </div>
    </div>
  );
}