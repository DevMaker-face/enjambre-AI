// Escáner QR nativo (ML Kit) con superposición HUD.
// La cámara se dibuja DETRÁS del WebView (BarcodeScanner.startScan) y aquí solo
// pintamos el marco; para que se vea, ocultamos #root con la clase
// body.escaneando-qr mientras dura el escaneo (ver index.css).

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Capacitor } from "@capacitor/core";
import { BarcodeFormat, BarcodeScanner } from "@capacitor-mlkit/barcode-scanning";
import { mensajeError } from "../api/client";

interface EscanerQrProps {
  /** Devuelve true si el QR se acepta (el padre cierra el escáner). */
  alLeer: (texto: string) => boolean;
  alCerrar: () => void;
}

type Estado = "iniciando" | "activo" | "error";

export function EscanerQr({ alLeer, alCerrar }: EscanerQrProps) {
  const [estado, setEstado] = useState<Estado>("iniciando");
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const [linterna, setLinterna] = useState(false);
  const [intento, setIntento] = useState(0);
  const alLeerRef = useRef(alLeer);
  alLeerRef.current = alLeer;
  const linternaRef = useRef(false);
  linternaRef.current = linterna;

  useEffect(() => {
    if (!Capacitor.isNativePlatform()) {
      setEstado("error");
      setError(
        "El escáner QR está disponible en la app Android. En el navegador, escribe la URL y el token."
      );
      return;
    }

    let vivo = true;
    let oyente: { remove: () => Promise<void> } | null = null;
    document.body.classList.add("escaneando-qr");
    setEstado("iniciando");
    setError("");
    setAviso("");

    const detener = async () => {
      try {
        await oyente?.remove();
      } catch {
        // el oyente ya no existe
      }
      oyente = null;
      try {
        if (linternaRef.current) await BarcodeScanner.disableTorch();
      } catch {
        // sin linterna activa
      }
      try {
        await BarcodeScanner.stopScan();
      } catch {
        // ya detenido
      }
      try {
        await BarcodeScanner.removeAllListeners();
      } catch {
        // sin oyentes
      }
      document.body.classList.remove("escaneando-qr");
    };

    (async () => {
      try {
        let permiso = await BarcodeScanner.checkPermissions();
        if (permiso.camera !== "granted") {
          permiso = await BarcodeScanner.requestPermissions();
        }
        if (!vivo) return;
        if (permiso.camera !== "granted") {
          setEstado("error");
          setError(
            "Permiso de cámara denegado. Actívalo en los ajustes para escanear el QR del nodo."
          );
          return;
        }

        oyente = await BarcodeScanner.addListener("barcodesScanned", (evento) => {
          const codigo = evento.barcodes.find((b) => b.rawValue || b.displayValue);
          const valor = codigo?.rawValue ?? codigo?.displayValue ?? "";
          if (!valor) return;
          if (alLeerRef.current(valor)) return;
          setAviso("Este QR no es una configuración de nodo MUR. Prueba con el QR del nodo.");
        });

        await BarcodeScanner.startScan({ formats: [BarcodeFormat.QrCode] });
        if (!vivo) return;
        setEstado("activo");
      } catch (fallo) {
        if (!vivo) return;
        setEstado("error");
        setError(mensajeError(fallo));
      }
    })();

    return () => {
      vivo = false;
      void detener();
    };
  }, [intento]);

  const alternarLinterna = async () => {
    try {
      if (linterna) await BarcodeScanner.disableTorch();
      else await BarcodeScanner.enableTorch();
      setLinterna((v) => !v);
    } catch {
      setAviso("La linterna no está disponible en este dispositivo.");
    }
  };

  const abrirAjustes = async () => {
    try {
      await BarcodeScanner.openSettings();
    } catch {
      // el dispositivo no expone ajustes de la app
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[100] flex flex-col text-slate-100">
      {/* Oscurece alrededor del marco; el centro queda transparente para la cámara. */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(circle at 50% 45%, transparent 0, transparent 128px, rgba(2,6,23,0.84) 130px)",
        }}
      />

      <header className="relative z-10 flex items-center justify-between px-4 pt-5">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.3em] text-mur-accent">
            MUR · Enlace
          </p>
          <p className="text-sm font-semibold text-slate-100">Escanear QR del nodo</p>
        </div>
        <button
          type="button"
          onClick={alCerrar}
          aria-label="Cerrar escáner"
          className="flex h-11 w-11 items-center justify-center rounded-xl border border-mur-borde bg-mur-fondo/80 text-lg text-slate-200"
        >
          ✕
        </button>
      </header>

      {estado === "error" ? (
        <div className="relative z-10 mx-auto mt-16 w-[86%] max-w-sm rounded-2xl border border-rose-500/40 bg-mur-fondo/95 p-5 text-center shadow-[0_0_40px_rgba(0,0,0,0.6)]">
          <p className="text-sm text-rose-200">{error}</p>
          <div className="mt-4 flex flex-col gap-2">
            {Capacitor.isNativePlatform() && (
              <button
                type="button"
                onClick={() => setIntento((n) => n + 1)}
                className="min-h-[44px] rounded-xl bg-mur-accent/90 px-4 text-sm font-semibold text-mur-fondo"
              >
                Reintentar
              </button>
            )}
            {Capacitor.isNativePlatform() && (
              <button
                type="button"
                onClick={() => void abrirAjustes()}
                className="min-h-[44px] rounded-xl border border-mur-borde bg-mur-campo px-4 text-sm text-slate-200"
              >
                Abrir ajustes de permisos
              </button>
            )}
            <button
              type="button"
              onClick={alCerrar}
              className="min-h-[44px] rounded-xl border border-mur-borde bg-mur-campo px-4 text-sm text-slate-200"
            >
              Escribir los datos manualmente
            </button>
          </div>
        </div>
      ) : (
        <div className="relative z-10 flex flex-1 flex-col items-center justify-center px-6">
          <div className="relative h-64 w-64 max-w-[72vw]">
            <span className="absolute left-0 top-0 h-10 w-10 rounded-tl-2xl border-l-4 border-t-4 border-mur-accent shadow-[0_0_14px_rgba(34,211,238,0.7)]" />
            <span className="absolute right-0 top-0 h-10 w-10 rounded-tr-2xl border-r-4 border-t-4 border-mur-accent shadow-[0_0_14px_rgba(34,211,238,0.7)]" />
            <span className="absolute bottom-0 left-0 h-10 w-10 rounded-bl-2xl border-b-4 border-l-4 border-mur-accent shadow-[0_0_14px_rgba(34,211,238,0.7)]" />
            <span className="absolute bottom-0 right-0 h-10 w-10 rounded-br-2xl border-b-4 border-r-4 border-mur-accent shadow-[0_0_14px_rgba(34,211,238,0.7)]" />
            <span
              aria-hidden
              className="hud-scanline absolute left-3 right-3 h-0.5 rounded-full bg-mur-accent"
              style={{ boxShadow: "0 0 16px 4px rgba(34,211,238,0.65)" }}
            />
          </div>
          <p className="mt-6 text-sm text-slate-200">
            {estado === "iniciando" ? "Abriendo cámara…" : "Apunta al QR del nodo"}
          </p>
          <p className="mt-1 px-8 text-center text-xs text-mur-apagado">
            Es el QR de configuración que muestra el nodo; el móvil debe estar en la misma Wi-Fi.
          </p>
          {aviso && (
            <p className="mt-3 rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
              {aviso}
            </p>
          )}
        </div>
      )}

      <footer className="relative z-10 flex items-center justify-center gap-3 px-4 pb-8">
        {estado !== "error" && (
          <button
            type="button"
            onClick={() => void alternarLinterna()}
            disabled={estado !== "activo"}
            className={`min-h-[44px] rounded-xl border px-4 text-xs font-semibold disabled:opacity-50 ${
              linterna
                ? "border-amber-400/60 bg-amber-400/15 text-amber-200"
                : "border-mur-borde bg-mur-fondo/80 text-slate-200"
            }`}
          >
            {linterna ? "Apagar linterna" : "Encender linterna"}
          </button>
        )}
      </footer>
    </div>,
    document.body
  );
}
