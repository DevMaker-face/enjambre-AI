// Enrutado mínimo basado en hash (#/ruta): funciona en el nodo estático,
// en cualquier hosting estático y dentro de Capacitor sin configuración.

import { useEffect, useState } from "react";

function rutaActual(): string {
  const hash = window.location.hash.replace(/^#/, "");
  return hash.startsWith("/") ? hash : "/";
}

/** Devuelve la ruta actual (siempre empieza por "/"). */
export function useHashRuta(): string {
  const [ruta, setRuta] = useState(rutaActual);
  useEffect(() => {
    const alCambiar = () => setRuta(rutaActual());
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);
  return ruta;
}

/** Navega a otra ruta (se escribe el hash). */
export function navegar(ruta: string): void {
  window.location.hash = ruta.startsWith("#") ? ruta : `#${ruta}`;
}

/** Primer segmento de la ruta: "" para "/", "red", "mas", etc. */
export function pestanaDe(ruta: string): string {
  const segmentos = ruta.split("/").filter(Boolean);
  return segmentos[0] ?? "";
}