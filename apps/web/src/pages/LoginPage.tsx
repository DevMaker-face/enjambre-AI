// Pantalla de login: escaneo del QR del nodo (escáner nativo) o entrada manual
// de URL + token, con prueba de conexión (GET health + identidad).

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
import { EscanerQr } from "../components/EscanerQr";
import { PanelHud } from "../components/Hud";
import { NodoLocalPanel } from "../components/NodoLocalPanel";
import { Boton, Campo, EntradaTexto, Tarjeta } from "../components/ui";
import { parsearConfigQr } from "../lib/qr";
import { nodoLocalDisponible } from "../api/nodoLocal";

function IconoCamaraQr() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className="h-5 w-5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8" />
      <path d="M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8" />
      <path d="M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16" />
      <path d="M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16" />
      <rect x="8" y="8" width="8" height="8" rx="1.5" />
    </svg>
  );
}

export function LoginPage({ alConectar }: { alConectar: () => void }) {
  const [token, setToken] = useState(obtenerToken);
  const [url, setUrl] = useState(baseUrl());
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState("");
  const [mostrarToken, setMostrarToken] = useState(false);
  const [escaneando, setEscaneando] = useState(false);

  const conectar = async (urlNodo: string, tokenNodo: string) => {
    const limpio = tokenNodo.trim();
    if (!limpio) {
      setError("Escribe el token del nodo o escanea su código QR.");
      return;
    }
    setCargando(true);
    setError("");
    try {
      guardarBaseUrl(urlNodo.trim());
      const salud = await obtenerSalud();
      if (salud.status !== "ok") {
        throw new ApiError(503, "SALUD", `El nodo respondió con estado: ${salud.status}`);
      }
      guardarToken(limpio);
      await obtenerIdentidad();
      alConectar();
    } catch (errorLogin) {
      guardarToken("");
      setError(mensajeError(errorLogin));
    } finally {
      setCargando(false);
    }
  };

  const probar = () => void conectar(url, token);

  // El escáner entrega el texto del QR; si es una configuración MUR válida se
  // aplica y se prueba la conexión. Devuelve false para seguir escaneando.
  const alLeerQr = (texto: string): boolean => {
    const config = parsearConfigQr(texto);
    if (!config) return false;
    setUrl(config.url);
    setToken(config.token);
    setEscaneando(false);
    void conectar(config.url, config.token);
    return true;
  };

  return (
    <div className="relative flex min-h-screen justify-center overflow-hidden bg-mur-exterior">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_0%,rgba(34,211,238,0.16),transparent_55%)]"
      />
      <div className="relative flex min-h-screen w-full max-w-[480px] flex-col justify-center bg-mur-fondo/70 px-5 py-10">
        <div className="mb-6 flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.25em] text-mur-apagado">
          <span>MUR · LINK</span>
          <span className="flex items-center gap-1.5">
            <span aria-hidden className="h-1.5 w-1.5 animate-pulse rounded-full bg-mur-accent" />
            esperando nodo
          </span>
        </div>

        <div className="mb-7 text-center">
          <div className="relative mx-auto mb-4 h-20 w-20">
            <span aria-hidden className="absolute -inset-2 rounded-[24px] border border-mur-accent/20" />
            <span
              aria-hidden
              className="absolute inset-0 animate-ping rounded-2xl border border-mur-accent/40"
              style={{ animationDuration: "2.4s" }}
            />
            <div className="relative flex h-20 w-20 items-center justify-center rounded-2xl bg-gradient-to-br from-mur-accent to-mur-violeta shadow-[0_0_36px_rgba(34,211,238,0.45)]">
              <svg
                viewBox="0 0 24 24"
                className="h-9 w-9 text-mur-fondo"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
              >
                <circle cx="12" cy="5" r="2.2" />
                <circle cx="5" cy="18" r="2.2" />
                <circle cx="19" cy="18" r="2.2" />
                <path d="M10.9 6.9 6.1 16.1M13.1 6.9l4.8 9.2M7.2 18h9.6" />
              </svg>
            </div>
          </div>
          <h1 className="text-3xl font-black tracking-[0.22em] text-slate-100">MUR</h1>
          <p className="mt-1 text-sm text-mur-apagado">Conectar con tu nodo</p>
        </div>

        <PanelHud titulo="Enlace rápido" className="mb-4">
          <p className="mb-3 text-xs text-mur-apagado">
            Escanea el QR que muestra el nodo para configurar la URL y el token sin escribirlos.
          </p>
          <Boton
            onClick={() => {
              setError("");
              setEscaneando(true);
            }}
            className="w-full gap-2"
          >
            <IconoCamaraQr />
            Escanear código QR
          </Boton>
        </PanelHud>

        {nodoLocalDisponible() && (
          <PanelHud titulo="Nodo en este móvil" className="mb-4">
            <NodoLocalPanel modo="login" alConectar={conectar} />
          </PanelHud>
        )}

        <div className="mb-4 flex items-center gap-3 text-[10px] uppercase tracking-[0.25em] text-mur-apagado/80">
          <span aria-hidden className="h-px flex-1 bg-mur-borde" />o manual
          <span aria-hidden className="h-px flex-1 bg-mur-borde" />
        </div>

        <Tarjeta className="flex flex-col gap-4">
          <Campo
            etiqueta="Token de acceso del nodo"
            ayuda="Lo muestra la terminal al iniciar el nodo (MUR_API_TOKEN)."
          >
            {(props) => (
              <div className="flex gap-2">
                <EntradaTexto
                  {...props}
                  type={mostrarToken ? "text" : "password"}
                  autoComplete="off"
                  placeholder="pega el token del nodo"
                  value={token}
                  onChange={(evento) => setToken(evento.target.value)}
                  onKeyDown={(evento) => {
                    if (evento.key === "Enter") probar();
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

          <Campo etiqueta="URL del nodo (API REST)" ayuda="Ejemplo: http://192.168.1.40:8101">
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

          {error && (
            <p
              role="alert"
              className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-sm text-rose-200"
            >
              {error}
            </p>
          )}

          <Boton onClick={probar} cargando={cargando} className="w-full">
            Probar conexión
          </Boton>
        </Tarjeta>

        <div className="mt-4 text-center text-xs text-mur-apagado/70">
          <p>El escaneo QR usa la cámara del móvil.</p>
          <p>El token solo se guarda en este dispositivo.</p>
        </div>
      </div>

      {escaneando && <EscanerQr alLeer={alLeerQr} alCerrar={() => setEscaneando(false)} />}
    </div>
  );
}
