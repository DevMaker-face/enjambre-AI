// Hooks de datos: sondeo periódico y ejecución de acciones con estado.

import { useCallback, useEffect, useRef, useState } from "react";
import { mensajeError } from "../api/client";

interface EstadoSondeo<T> {
  datos: T | null;
  error: string;
  cargando: boolean;
}

/**
 * Sondea `cargar` cada `intervaloMs` (3-5 s en dashboard/actividad/tareas).
 * El primer intento es inmediato; los siguientes se encadenan con setTimeout
 * para no solapar peticiones lentas. `refrescar()` fuerza un intento nuevo.
 */
export function usePolling<T>(
  cargar: () => Promise<T>,
  intervaloMs: number,
  habilitado = true
): EstadoSondeo<T> & { refrescar: () => void } {
  const [estado, setEstado] = useState<EstadoSondeo<T>>({
    datos: null,
    error: "",
    cargando: habilitado,
  });
  const cargarRef = useRef(cargar);
  cargarRef.current = cargar;
  const [refresco, setRefresco] = useState(0);

  const refrescar = useCallback(() => setRefresco((n) => n + 1), []);

  useEffect(() => {
    if (!habilitado) {
      setEstado((prev) => ({ ...prev, cargando: false }));
      return;
    }
    let cancelado = false;
    let temporizador = 0;

    const ejecutar = async () => {
      try {
        const datos = await cargarRef.current();
        if (!cancelado) setEstado({ datos, error: "", cargando: false });
      } catch (error) {
        if (!cancelado) {
          setEstado((prev) => ({ ...prev, error: mensajeError(error), cargando: false }));
        }
      }
      if (!cancelado) temporizador = window.setTimeout(ejecutar, intervaloMs);
    };

    void ejecutar();
    return () => {
      cancelado = true;
      window.clearTimeout(temporizador);
    };
  }, [intervaloMs, habilitado, refresco]);

  return { ...estado, refrescar };
}

/** Ejecuta una acción puntual (formularios) gestionando cargando/error. */
export function useAccion(accion: () => Promise<unknown>) {
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState("");
  const accionRef = useRef(accion);
  accionRef.current = accion;

  const ejecutar = useCallback(async (): Promise<boolean> => {
    setCargando(true);
    setError("");
    try {
      await accionRef.current();
      return true;
    } catch (errorAccion) {
      setError(mensajeError(errorAccion));
      return false;
    } finally {
      setCargando(false);
    }
  }, []);

  return { cargando, error, ejecutar, setError };
}