// Lectura de la configuración del nodo desde el texto de un código QR.
// Formato generado por el nodo (GET /api/system/qr-config):
//   mur://config?url=http%3A%2F%2F192.168.1.40%3A8101&token=...&name=MUR-7FE2A1

export interface ConfigQr {
  url: string;
  token: string;
  nombre: string;
}

/** Extrae {url, token, nombre} de un enlace mur://config; null si no es válido. */
export function parsearConfigQr(texto: string): ConfigQr | null {
  const valor = texto.trim();
  if (!valor || !/^mur:\/\/config(?:[/?#]|$)/i.test(valor)) return null;
  try {
    // new URL solo entiende http(s); el host "config" y la query se conservan.
    const enlace = new URL(valor.replace(/^mur:/i, "https:"));
    const url = (enlace.searchParams.get("url") ?? "").trim();
    const token = (enlace.searchParams.get("token") ?? "").trim();
    const nombre = (enlace.searchParams.get("name") ?? "").trim();
    if (!/^https?:\/\/[^/\s]+/i.test(url) || token.length < 8) return null;
    return { url: url.replace(/\/+$/, ""), token, nombre };
  } catch {
    return null;
  }
}
