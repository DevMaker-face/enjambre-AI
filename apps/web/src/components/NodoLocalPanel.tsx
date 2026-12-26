// Panel "Nodo en este móvil": arranca/para el nodo MUR embebido en la app
// Android. En modo login permite conectar la app a este nodo; en ajustes
// muestra el estado y el QR para que otros dispositivos se conecten a él.

import { useCallback, useEffect, useState } from "react";
import { mensajeError } from "../api/client";
import {
  detenerNodoLocal,
  estadoNodoLocal,
  estaActivo,
  iniciarNodoLocal,
  nodoLocalDisponible,
  qrNodoLocal,
  urlNodoLocal,
  type EstadoNodo,
} from "../api/nodoLocal";
import { Boton, NotaError } from "./ui";

export function NodoLocalPanel({
  modo,
  alConectar,
}: {
  modo: "login" | "ajustes";
  alConectar?: (url: string, token: string) => void | Promise<void>;
}) {
  const [estado, setEstado] = useState<EstadoNodo | null>(null);
  const [qr, setQr] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState("");

  const cargarQr = useCallback(
    async (actual: EstadoNodo) => {
      if (!estaActivo(actual)) {
        setQr("");
        return;
      }
      try {
        const datos = await qrNodoLocal(actual);
        setQr(datos.qr_base64 || "");
      } catch (fallo) {
        setQr("");
        if (modo === "ajustes") setError(mensajeError(fallo));
      }
    },
    [modo]
  );

  useEffect(() => {
    if (!nodoLocalDisponible()) return;
    let vivo = true;
    void estadoNodoLocal()
      .then((res) => {
        if (!vivo) return;
        setEstado(res);
        if (modo === "ajustes") void cargarQr(res);
      })
      .catch(() => {
        // plugin no disponible en este entorno
      });
    return () => {
      vivo = false;
    };
  }, [modo, cargarQr]);

  if (!nodoLocalDisponible()) return null;

  const activo = estaActivo(estado);

  const activar = async () => {
    setOcupado(true);
    setError("");
    try {
      const res = await iniciarNodoLocal();
      setEstado(res);
      if (!res.activo) {
        throw new Error(res.error || "El nodo local no pudo iniciar.");
      }
      if (alConectar) {
        await alConectar(urlNodoLocal(res), res.token || "");
      } else if (modo === "ajustes") {
        await cargarQr(res);
      }
    } catch (fallo) {
      setError(mensajeError(fallo));
    } finally {
      setOcupado(false);
    }
  };

  const desactivar = async () => {
    setOcupado(true);
    setError("");
    try {
      const res = await detenerNodoLocal();
      setEstado(res);
      setQr("");
    } catch (fallo) {
      setError(mensajeError(fallo));
    } finally {
      setOcupado(false);
    }
  };

  if (modo === "login") {
    return (
      <div className="flex flex-col gap-3">
        <p className="text-xs text-mur-apagado">
          Este móvil puede ser también un nodo de la red MUR: arranca el nodo en el
          dispositivo y conecta la app a él sin salir de aquí.
        </p>
        {error && <NotaError mensaje={error} />}
        {estado?.error && <NotaError mensaje={estado.error} />}
        {activo ? (
          <Boton onClick={() => void activar()} cargando={ocupado} className="w-full">
            Conectar con el nodo de este móvil
          </Boton>
        ) : (
          <Boton onClick={() => void activar()} cargando={ocupado} className="w-full">
            Activar nodo en este móvil
          </Boton>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <span
          className={`text-sm font-medium ${
            activo
              ? "text-emerald-300"
              : estado?.estado === "error"
                ? "text-rose-300"
                : "text-slate-300"
          }`}
        >
          {activo
            ? "Nodo local activo"
            : estado?.estado === "error"
              ? "Error al iniciar"
              : "Nodo local detenido"}
        </span>
        {estado?.nombre && <span className="text-xs text-mur-apagado">{estado.nombre}</span>}
      </div>
      {estado?.mur_id && (
        <p className="break-all font-mono text-[11px] text-mur-apagado">{estado.mur_id}</p>
      )}
      {error && <NotaError mensaje={error} />}
      {estado?.error && <NotaError mensaje={estado.error} />}
      {activo && (
        <div className="rounded-xl border border-mur-borde bg-mur-campo p-3 text-xs text-slate-300">
          <p className="flex justify-between gap-2">
            <span className="text-mur-apagado">LAN</span>
            <span className="truncate font-mono">{estado?.lan_url}</span>
          </p>
          <p className="mt-1 flex justify-between gap-2">
            <span className="text-mur-apagado">Nodo</span>
            <span className="truncate font-mono">{estado?.ws_endpoint}</span>
          </p>
        </div>
      )}
      {activo && qr && (
        <figure className="flex flex-col items-center gap-2">
          <img
            src={qr}
            alt="Código QR del nodo en este móvil"
            className="w-56 max-w-full rounded-xl bg-white p-2"
          />
          <figcaption className="text-center text-[11px] text-mur-apagado">
            Escanea este QR desde otro móvil o desde la PC para conectarse a este nodo.
          </figcaption>
        </figure>
      )}
      <div className="flex gap-2">
        {activo ? (
          <>
            <Boton
              variante="secundario"
              onClick={() => void cargarQr(estado as EstadoNodo)}
              className="flex-1"
            >
              Ver QR
            </Boton>
            <Boton
              variante="peligro"
              onClick={() => void desactivar()}
              cargando={ocupado}
              className="flex-1"
            >
              Detener nodo
            </Boton>
          </>
        ) : (
          <Boton onClick={() => void activar()} cargando={ocupado} className="w-full">
            Activar nodo en este móvil
          </Boton>
        )}
      </div>
    </div>
  );
}
