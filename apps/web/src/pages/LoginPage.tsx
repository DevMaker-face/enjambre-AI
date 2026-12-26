// Pantalla de login: token del nodo + prueba de conexión (GET health + identidad).
// Incluye escaneo de código QR para configurar la app sin escribir el token.

import { useEffect, useRef, useState } from "react";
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
  const [escaneando, setEscaneando] = useState(false);
  const qrcodeRef = useRef<any>(null);

  const probar = async () => {
    const limpio = token.trim();
    if (!limpio) {
      setError("Escribe el token del nodo.");
      return;
    }
    setCargando(true);
    setError("");
    try {
      guardarBaseUrl(url);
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

  const aplicarConfigURl = (configUrl: string) => {
    try {
      const urlObj = new URL(configUrl.replace("mur://", "https://"));
      const urlNodo = urlObj.searchParams.get("url");
      const tokenNodo = urlObj.searchParams.get("token");
      const nameNodo = urlObj.searchParams.get("name");
      if (!urlNodo || !tokenNodo) {
        throw new Error("El QR no contiene URL ni token válidos.");
      }
      setUrl(urlNodo);
      setToken(tokenNodo);
      if (nameNodo) {
        // El nombre es solo informativo; no hay campo de nombre en el login.
      }
    } catch {
      throw new Error("No se pudo leer el código QR.");
    }
  };

  const iniciarEscaneo = async () => {
    setError("");
    setEscaneando(true);
    const Html5Qrcode: any = (window as any).Html5Qrcode;
    if (!Html5Qrcode) {
      throw new Error("La librería de escaneo QR no está disponible.");
    }
    try {
      const scanner = new Html5Qrcode("reader");
      qrcodeRef.current = scanner;
      await Html5Qrcode.getCameras().then((cameras: any) => {
        if (cameras && cameras.length) {
          return scanner.start(
            cameras[0].id,
            { fps: 10, qrbox: { width: 250, height: 250 } },
            escaneoExitoso,
            escaneoError
          );
        }
        throw new Error("No se encontró cámara en el dispositivo.");
      });
    } catch (err) {
      setEscaneando(false);
      setError(mensajeError(err));
    }
  };

  const detenerEscaneo = async () => {
    if (qrcodeRef.current) {
      try {
        await qrcodeRef.current.stop();
      } catch {
        // ignorar
      }
      qrcodeRef.current = null;
    }
    setEscaneando(false);
  };

  useEffect(() => {
    return () => {
      if (qrcodeRef.current) {
        qrcodeRef.current.stop().catch(() => {});
      }
    };
  }, []);

  const escaneoExitoso = (decodedText: string) => {
    detenerEscaneo();
    try {
      aplicarConfigURl(decodedText);
      // Probar conexión automáticamente con la configuración del QR
      void probar();
    } catch (err) {
      setError(mensajeError(err));
      setEscaneando(false);
    }
  };

  const escaneoError = (_errorMessage: string) => {
    // Se ignora: el escáner sigue intentando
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
          <div className="flex items-center gap-2">
            <Boton onClick={probar} cargando={cargando} className="flex-1">
              Probar conexión
            </Boton>
            <button
              onClick={iniciarEscaneo}
              disabled={escaneando || cargando}
              className="min-h-[44px] px-4 rounded-xl border border-mur-borde bg-mur-campo text-sm font-medium text-mur-accent disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {escaneando ? "Escaneando..." : "📷 Escanear QR"}
            </button>
          </div>

          {escaneando && (
            <div className="flex flex-col items-center gap-3">
              <div id="reader" className="w-full max-w-[320px] aspect-square bg-black rounded-lg overflow-hidden border border-mur-borde"></div>
              <p className="text-xs text-mur-apagado">
                Apunta la cámara al código QR del nodo.
              </p>
              <Boton onClick={detenerEscaneo} variante="secundario">
                Cancelar escaneo
              </Boton>
            </div>
          )}

          {!escaneando && (
            <>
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
            </>
          )}
        </Tarjeta>

        <p className="mt-6 text-center text-[11px] leading-relaxed text-mur-apagado/70">
          El token solo se guarda en este dispositivo. La gobernanza y la
          criptografía viven en el nodo, nunca en la app.
        </p>
      </div>
    </div>
  );
}