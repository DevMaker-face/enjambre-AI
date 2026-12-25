// Cliente API del nodo MUR: wrapper fetch tipado con token Bearer,
// manejo de errores legible y URL base configurable.
//
// El token se guarda en localStorage y NUNCA se registra en la consola.

export class ApiError extends Error {
  readonly status: number;
  readonly codigo: string;

  constructor(status: number, codigo: string, mensaje: string) {
    super(mensaje);
    this.name = "ApiError";
    this.status = status;
    this.codigo = codigo;
  }
}

const CLAVE_TOKEN = "mur.token";
const CLAVE_BASE = "mur.api_base";
const BASE_PREDETERMINADA = "http://127.0.0.1:8101";

/** URL base de la API: localStorage > VITE_API_BASE > http://127.0.0.1:8101. */
export function baseUrl(): string {
  let guardada = "";
  try {
    guardada = localStorage.getItem(CLAVE_BASE) ?? "";
  } catch {
    guardada = "";
  }
  const valor = guardada.trim() || import.meta.env.VITE_API_BASE || BASE_PREDETERMINADA;
  return String(valor).trim().replace(/\/+$/, "");
}

export function guardarBaseUrl(url: string): void {
  try {
    if (url.trim()) localStorage.setItem(CLAVE_BASE, url.trim());
    else localStorage.removeItem(CLAVE_BASE);
  } catch {
    // almacenamiento no disponible: se ignora (la app sigue con la base por defecto)
  }
}

export function obtenerToken(): string {
  try {
    return localStorage.getItem(CLAVE_TOKEN) ?? "";
  } catch {
    return "";
  }
}

export function guardarToken(token: string): void {
  try {
    localStorage.setItem(CLAVE_TOKEN, token);
  } catch {
    // sin persistencia: la sesión vivirá solo en memoria
  }
}

export function borrarToken(): void {
  try {
    localStorage.removeItem(CLAVE_TOKEN);
    localStorage.removeItem(CLAVE_BASE);
  } catch {
    // nada que limpiar
  }
}

/** Convierte un error cualquiera (ApiError, Error, otro) en texto legible. */
export function mensajeError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return "Error inesperado";
}

type ValorQuery = string | number | boolean | undefined;

interface Opciones {
  query?: Record<string, ValorQuery>;
  cuerpo?: unknown;
  senal?: AbortSignal;
  /** Rutas públicas (health): no envían Authorization. */
  publica?: boolean;
}

function construirUrl(ruta: string, query?: Record<string, ValorQuery>): string {
  let url = `${baseUrl()}${ruta}`;
  if (query) {
    const params = new URLSearchParams();
    for (const [clave, valor] of Object.entries(query)) {
      if (valor === undefined || valor === "") continue;
      params.set(clave, String(valor));
    }
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }
  return url;
}

const MENSAJES_HTTP: Record<number, string> = {
  400: "Solicitud inválida",
  401: "No autorizado: token del nodo inválido o ausente",
  402: "Presupuesto agotado",
  403: "Acción denegada por gobernanza o bloqueo",
  404: "No encontrado",
  409: "Conflicto de estado",
  502: "El nodo no pudo entregar el mensaje al par",
  503: "Servicio no disponible",
};

/** Extrae {error, detail} (MurError) o {detail} (HTTPException) del cuerpo. */
function errorDesde(respuesta: Response, datos: unknown): ApiError {
  let detalle = "";
  let codigo = "";
  if (datos && typeof datos === "object") {
    const obj = datos as Record<string, unknown>;
    if (typeof obj.detail === "string") {
      detalle = obj.detail;
    } else if (Array.isArray(obj.detail)) {
      // Errores de validación de FastAPI: [{msg, loc, ...}, ...]
      detalle = obj.detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return String(item);
        })
        .join("; ");
    }
    if (typeof obj.error === "string") codigo = obj.error;
  }
  const estado = respuesta.status;
  if (estado === 401) {
    return new ApiError(
      401,
      codigo || "Unauthorized",
      detalle ? `No autorizado: ${detalle}` : MENSAJES_HTTP[401]
    );
  }
  const mensaje = detalle || MENSAJES_HTTP[estado] || `Error HTTP ${estado}`;
  return new ApiError(estado, codigo || `HTTP_${estado}`, mensaje);
}

/**
 * Realiza una petición JSON a la API del nodo.
 * Lanza ApiError con mensaje legible en cualquier fallo (red, HTTP, formato).
 */
export async function peticion<T>(
  metodo: string,
  ruta: string,
  opciones: Opciones = {}
): Promise<T> {
  const url = construirUrl(ruta, opciones.query);
  const cabeceras: Record<string, string> = { Accept: "application/json" };
  if (opciones.cuerpo !== undefined) {
    cabeceras["Content-Type"] = "application/json";
  }
  const token = obtenerToken();
  if (token && !opciones.publica) {
    cabeceras.Authorization = `Bearer ${token}`;
  }

  let respuesta: Response;
  try {
    respuesta = await fetch(url, {
      method: metodo,
      headers: cabeceras,
      body:
        opciones.cuerpo !== undefined ? JSON.stringify(opciones.cuerpo) : undefined,
      signal: opciones.senal,
    });
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw error;
    throw new ApiError(
      0,
      "RED",
      `No se pudo contactar con el nodo (${baseUrl()}). ¿Está en marcha?`
    );
  }

  if (respuesta.status === 204) return undefined as T;

  const texto = await respuesta.text();
  let datos: unknown = null;
  if (texto) {
    try {
      datos = JSON.parse(texto);
    } catch {
      datos = null;
    }
  }
  if (!respuesta.ok) throw errorDesde(respuesta, datos);
  return datos as T;
}

/** Descarga binaria (exportación de identidad cifrada). */
export async function descargar(metodo: string, ruta: string, cuerpo: unknown): Promise<Blob> {
  const cabeceras: Record<string, string> = { "Content-Type": "application/json" };
  const token = obtenerToken();
  if (token) cabeceras.Authorization = `Bearer ${token}`;
  let respuesta: Response;
  try {
    respuesta = await fetch(`${baseUrl()}${ruta}`, {
      method: metodo,
      headers: cabeceras,
      body: JSON.stringify(cuerpo),
    });
  } catch {
    throw new ApiError(
      0,
      "RED",
      `No se pudo contactar con el nodo (${baseUrl()}). ¿Está en marcha?`
    );
  }
  if (!respuesta.ok) {
    const datos = await respuesta.json().catch(() => null);
    throw errorDesde(respuesta, datos);
  }
  return respuesta.blob();
}