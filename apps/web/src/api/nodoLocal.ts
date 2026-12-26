// Puente con el plugin nativo "NodoLocal": nodo MUR embebido en la app Android
// (Python 3.13 vía Chaquopy). Permite que el móvil actúe como nodo real de la
// red además de ser cliente de la PWA.
import { Capacitor, registerPlugin } from "@capacitor/core";

export interface EstadoNodo {
  activo: boolean;
  estado: string; // "detenido" | "iniciando" | "activo" | "error"
  iniciando?: boolean;
  error?: string;
  host?: string;
  puerto?: number;
  ip?: string;
  /** URL para la propia app (http://127.0.0.1:8101). */
  url?: string;
  /** URL alcanzable desde la Wi-Fi local (http://<ip-lan>:8101). */
  lan_url?: string;
  ws_endpoint?: string;
  token?: string;
  mur_id?: string;
  nombre?: string;
  data_dir?: string;
}

export interface OpcionesNodoLocal {
  name?: string;
  capabilities?: string;
  token?: string;
  port?: number;
}

export interface ConfigQrNodo {
  mur_id: string;
  name: string;
  url: string;
  token: string;
  config_url: string;
  qr_base64: string;
}

interface PluginNodoLocal {
  estado(): Promise<EstadoNodo>;
  iniciar(opciones?: OpcionesNodoLocal): Promise<EstadoNodo>;
  detener(): Promise<EstadoNodo>;
}

const NodoLocal = registerPlugin<PluginNodoLocal>("NodoLocal");

/** True solo en la app Android (la PWA en navegador no tiene nodo embebido). */
export function nodoLocalDisponible(): boolean {
  return Capacitor.isNativePlatform() && Capacitor.getPlatform() === "android";
}

export function estaActivo(estado: EstadoNodo | null | undefined): boolean {
  return Boolean(estado && estado.activo);
}

/** URL base con la que la propia app se conecta al nodo embebido. */
export function urlNodoLocal(estado: EstadoNodo | null | undefined): string {
  return (estado?.url || "http://127.0.0.1:8101").replace(/\/+$/, "");
}

/** QR de configuración del nodo local (usa el token del nodo, no el de la sesión). */
export async function qrNodoLocal(estado: EstadoNodo): Promise<ConfigQrNodo> {
  const token = estado.token || "";
  if (!token) throw new Error("El nodo local no tiene token de acceso.");
  let respuesta: Response;
  try {
    respuesta = await fetch(`${urlNodoLocal(estado)}/api/system/qr-config`, {
      headers: { Accept: "application/json", Authorization: `Bearer ${token}` },
    });
  } catch {
    throw new Error("No se pudo consultar el QR del nodo local.");
  }
  if (!respuesta.ok) throw new Error(`El nodo local respondió HTTP ${respuesta.status}.`);
  return (await respuesta.json()) as ConfigQrNodo;
}

export async function estadoNodoLocal(): Promise<EstadoNodo> {
  return NodoLocal.estado();
}

export async function iniciarNodoLocal(
  opciones: OpcionesNodoLocal = {}
): Promise<EstadoNodo> {
  return NodoLocal.iniciar(opciones);
}

export async function detenerNodoLocal(): Promise<EstadoNodo> {
  return NodoLocal.detener();
}
