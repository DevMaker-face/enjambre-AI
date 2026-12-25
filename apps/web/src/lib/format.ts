// Utilidades de formato: fechas, duraciones, identificadores y estados.

const FORMATO_FECHA = new Intl.DateTimeFormat("es", {
  day: "2-digit",
  month: "short",
  year: "numeric",
});

const FORMATO_HORA = new Intl.DateTimeFormat("es", {
  hour: "2-digit",
  minute: "2-digit",
});

/** Fecha corta legible ("24 dic 2026"); "—" si viene vacío o inválida. */
export function fechaCorta(valor: string | null | undefined): string {
  if (!valor) return "—";
  const fecha = new Date(valor);
  if (Number.isNaN(fecha.getTime())) return "—";
  return FORMATO_FECHA.format(fecha);
}

/** Fecha y hora ("24 dic 2026, 14:32"). */
export function fechaHora(valor: string | null | undefined): string {
  if (!valor) return "—";
  const fecha = new Date(valor);
  if (Number.isNaN(fecha.getTime())) return "—";
  return `${FORMATO_FECHA.format(fecha)}, ${FORMATO_HORA.format(fecha)}`;
}

/** Solo hora ("14:32"). */
export function hora(valor: string | null | undefined): string {
  if (!valor) return "—";
  const fecha = new Date(valor);
  if (Number.isNaN(fecha.getTime())) return "—";
  return FORMATO_HORA.format(fecha);
}

/** Tiempo relativo ("hace 3 min", "ahora"); `ahora` inyectable para pruebas. */
export function tiempoRelativo(valor: string | null | undefined, ahora = Date.now()): string {
  if (!valor) return "—";
  const fecha = new Date(valor);
  if (Number.isNaN(fecha.getTime())) return "—";
  const segundos = Math.round((ahora - fecha.getTime()) / 1000);
  if (segundos < 0) return "ahora";
  if (segundos < 10) return "ahora";
  if (segundos < 60) return `hace ${segundos} s`;
  const minutos = Math.round(segundos / 60);
  if (minutos < 60) return `hace ${minutos} min`;
  const horas = Math.round(minutos / 60);
  if (horas < 24) return `hace ${horas} h`;
  const dias = Math.round(horas / 24);
  if (dias < 30) return `hace ${dias} d`;
  return fechaCorta(valor);
}

/** Duración legible para uptime en segundos ("2 h 5 min", "45 s"). */
export function duracion(segundos: number): string {
  if (!Number.isFinite(segundos) || segundos < 0) return "—";
  const total = Math.round(segundos);
  if (total < 60) return `${total} s`;
  const minutos = Math.floor(total / 60);
  if (minutos < 60) {
    const resto = total % 60;
    return resto ? `${minutos} min ${resto} s` : `${minutos} min`;
  }
  const horas = Math.floor(minutos / 60);
  const restoMin = minutos % 60;
  if (horas < 24) return restoMin ? `${horas} h ${restoMin} min` : `${horas} h`;
  const dias = Math.floor(horas / 24);
  const restoHoras = horas % 24;
  return restoHoras ? `${dias} d ${restoHoras} h` : `${dias} d`;
}

/** Identificador abreviado para mostrar ("abc12345…"). */
export function idCorto(id: string | null | undefined, n = 8): string {
  if (!id) return "—";
  return id.length <= n ? id : `${id.slice(0, n)}…`;
}

const ETIQUETAS_ESTADO: Record<string, string> = {
  // Relaciones
  DISCOVERED: "Descubierto",
  INVITED: "Invitado",
  PENDING: "Pendiente",
  CONNECTED: "Conectado",
  BLOCKED: "Bloqueado",
  // Tareas y objetivos
  CREATED: "Creado",
  PLANNED: "Planificado",
  RUNNING: "En curso",
  COMPLETED: "Completado",
  FAILED: "Fallido",
  CANCELLED: "Cancelado",
  // Tareas concretas
  ACCEPTED: "Aceptada",
  POSTPONED: "Aplazada",
  EXPIRED: "Expirada",
  // Invitaciones
  ACTIVE: "Activa",
  REVOKED: "Revocada",
  // Presentaciones
  DECLINED: "Rechazada",
  // Sesiones
  established: "Establecida",
  closed: "Cerrada",
};

/** Etiqueta en español de un estado del dominio; si se desconoce, se muestra tal cual. */
export function etiquetaEstado(estado: string | null | undefined): string {
  if (!estado) return "—";
  return ETIQUETAS_ESTADO[estado] ?? estado;
}

/** Clases Tailwind según el estado (tono semántico). */
export function clasesEstado(estado: string | null | undefined): string {
  switch (estado) {
    case "CONNECTED":
    case "COMPLETED":
    case "ACTIVE":
    case "established":
    case "ACCEPTED":
      return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
    case "RUNNING":
    case "PENDING":
    case "INVITED":
    case "PLANNED":
    case "POSTPONED":
      return "bg-amber-500/15 text-amber-300 border-amber-500/30";
    case "FAILED":
    case "BLOCKED":
    case "CANCELLED":
    case "EXPIRED":
    case "REVOKED":
    case "DECLINED":
    case "closed":
      return "bg-rose-500/15 text-rose-300 border-rose-500/30";
    case "DISCOVERED":
    case "CREATED":
      return "bg-sky-500/15 text-sky-300 border-sky-500/30";
    default:
      return "bg-slate-500/15 text-slate-300 border-slate-500/30";
  }
}

const ESTADOS_TERMINALES_TAREA = new Set([
  "COMPLETED",
  "FAILED",
  "CANCELLED",
  "EXPIRED",
]);

export function esTareaTerminal(estado: string): boolean {
  return ESTADOS_TERMINALES_TAREA.has(estado);
}

const ESTADOS_TERMINALES_OBJETIVO = new Set(["COMPLETED", "FAILED", "CANCELLED"]);

export function esObjetivoTerminal(estado: string): boolean {
  return ESTADOS_TERMINALES_OBJETIVO.has(estado);
}

/** Nombre a mostrar de un par: perfil si existe, si no el id corto. */
export function nombrePar(
  peerMurId: string,
  perfil?: { name?: string } | null
): string {
  const nombre = perfil?.name?.trim();
  return nombre || idCorto(peerMurId);
}

const ETIQUETAS_EVENTO: Record<string, string> = {
  "identity.updated": "Identidad actualizada",
  "identity.exported": "Identidad exportada",
  "identity.imported": "Identidad importada",
  "goal.created": "Objetivo creado",
  "goal.completed": "Objetivo completado",
  "goal.failed": "Objetivo fallido",
  "connection.request_sent": "Solicitud de conexión enviada",
  "connection.accepted": "Conexión aceptada",
  "contact.blocked": "Contacto bloqueado",
  "relationship.blocked": "Relación bloqueada",
  "relationship.unblocked": "Relación desbloqueada",
  "relationship.removed": "Relación eliminada",
  "invitation.created": "Invitación creada",
  "invitation.revoked": "Invitación revocada",
  "presentation.received": "Presentación recibida",
  "presentation.responded": "Presentación respondida",
  "knowledge.published": "Conocimiento publicado",
  "knowledge.shared": "Conocimiento compartido",
  "knowledge.received": "Conocimiento recibido",
  "message.sent": "Mensaje enviado",
  "message.received": "Mensaje recibido",
  "session.established": "Sesión establecida",
  "session.closed": "Sesión cerrada",
  "task.state": "Cambio de estado de tarea",
  "collab.created": "Colaboración creada",
  "collab.cancelled": "Colaboración cancelada",
};

/** Etiqueta legible de un evento de actividad; fallback: el tipo tal cual. */
export function etiquetaEvento(tipo: string): string {
  return ETIQUETAS_EVENTO[tipo] ?? tipo.replace(/[._]/g, " ");
}

/** Severidad de incidente → clases de insignia. */
export function clasesSeveridad(severidad: string): string {
  switch (severidad.toUpperCase()) {
    case "HIGH":
    case "CRITICAL":
      return "bg-rose-500/15 text-rose-300 border-rose-500/30";
    case "MEDIUM":
    case "WARNING":
      return "bg-amber-500/15 text-amber-300 border-amber-500/30";
    default:
      return "bg-sky-500/15 text-sky-300 border-sky-500/30";
  }
}