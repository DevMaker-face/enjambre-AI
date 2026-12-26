// Funciones tipadas por dominio sobre el cliente API del nodo MUR.

import { descargar, peticion } from "./client";
import type {
  CambioIdentidad,
  Colaboracion,
  Conocimiento,
  Conversacion,
  CrearConocimiento,
  CrearInvitacion,
  CrearRecuerdo,
  CrearTarea,
  CrearProveedor,
  DecisionGobernanza,
  EventoActividad,
  Herramienta,
  Identidad,
  Incidente,
  Invitacion,
  Mensaje,
  Metricas,
  Objetivo,
  Politica,
  ProveedorEstado,
  Presentacion,
  Recuerdo,
  Relacion,
  ResultadoProbarProveedor,
  Salud,
  Sesion,
  Subtarea,
  Tarea,
  UsoProveedor,
} from "./types";

// ------------------------------------------------------------- sistema
export const obtenerSalud = (senal?: AbortSignal) =>
  peticion<Salud>("GET", "/api/system/health", { publica: true, senal });

export const obtenerMetricas = () => peticion<Metricas>("GET", "/api/system/metrics");

export const obtenerActividad = (limit = 20, senal?: AbortSignal) =>
  peticion<{ events: EventoActividad[] }>("GET", "/api/system/activity", {
    query: { limit },
    senal,
  });

export const obtenerIncidentesSistema = (limit = 20) =>
  peticion<{ incidents: Incidente[] }>("GET", "/api/system/incidents", {
    query: { limit },
  });

// ------------------------------------------------------------- identidad
export const obtenerIdentidad = () => peticion<Identidad>("GET", "/api/identity");

export const actualizarIdentidad = (cambios: CambioIdentidad) =>
  peticion<Identidad>("PATCH", "/api/identity", { cuerpo: cambios });

export const exportarIdentidad = (passphrase: string) =>
  descargar("POST", "/api/identity/export", { passphrase });

export const importarIdentidad = (archiveB64: string, passphrase: string) =>
  peticion<{ identity: unknown; note: string }>("POST", "/api/identity/import", {
    cuerpo: { archive_b64: archiveB64, passphrase },
  });

// ---------------------------------------------------------------- social
export const listarRelaciones = (state?: string, senal?: AbortSignal) =>
  peticion<{ relationships: Relacion[] }>("GET", "/api/social/relationships", {
    query: { state: state || undefined },
    senal,
  });

export const listarContactos = (senal?: AbortSignal) =>
  peticion<{ contacts: Relacion[] }>("GET", "/api/social/contacts", { senal });

export const descubrir = (murId: string, endpoint: string) =>
  peticion<{ relationship: Relacion }>("POST", "/api/social/discover", {
    cuerpo: { mur_id: murId, endpoint },
  });

export const listarInvitaciones = (includeExpired = false) =>
  peticion<{ invitations: Invitacion[] }>("GET", "/api/social/invitations", {
    query: { include_expired: includeExpired || undefined },
  });

export const crearInvitacion = (datos: CrearInvitacion) =>
  peticion<{ invitation: Invitacion; code: string }>("POST", "/api/social/invitations", {
    cuerpo: datos,
  });

export const revocarInvitacion = (inviteId: string) =>
  peticion<{ revoked: string }>("POST", `/api/social/invitations/${inviteId}/revoke`);

export const unirseConCodigo = (code: string) =>
  peticion<{ status: string; peer: string }>("POST", "/api/social/connections/join", {
    cuerpo: { code },
  });

export const aceptarContacto = (peer: string) =>
  peticion<{ status: string; peer: string }>("POST", `/api/social/connections/${peer}/accept`);

export const rechazarContacto = (peer: string, reason = "") =>
  peticion<{ status: string; peer: string }>("POST", `/api/social/connections/${peer}/reject`, {
    cuerpo: { reason },
  });

export const bloquearContacto = (peer: string) =>
  peticion<{ status: string; peer: string }>("POST", `/api/social/connections/${peer}/block`);

export const desbloquearContacto = (peer: string) =>
  peticion<{ status: string; peer: string }>("POST", `/api/social/connections/${peer}/unblock`);

export const eliminarContacto = (peer: string) =>
  peticion<{ removed: string }>("DELETE", `/api/social/connections/${peer}`);

export const capacidadesDe = (peer: string) =>
  peticion<{ peer: string; state: string; capabilities: string[] }>(
    "GET",
    `/api/social/capabilities/${peer}`
  );

export const listarPresentaciones = () =>
  peticion<{ presentations: Presentacion[] }>("GET", "/api/social/presentations");

export const crearPresentacion = (subjectA: string, subjectB: string, message: string) =>
  peticion<{ presentation: Presentacion; sent_to: string[] }>(
    "POST",
    "/api/social/presentations",
    { cuerpo: { subject_a: subjectA, subject_b: subjectB, message } }
  );

export const responderPresentacion = (presentationId: string, accept: boolean) =>
  peticion<{ presentation_id: string; state: string }>(
    "POST",
    `/api/social/presentations/${presentationId}/respond`,
    { cuerpo: { accept } }
  );

// ------------------------------------------------------------- mensajes
export const listarMensajes = (peer: string, limit = 100, senal?: AbortSignal) =>
  peticion<{ messages: Mensaje[] }>("GET", "/api/messages", {
    query: { peer, limit },
    senal,
  });

export const enviarMensaje = (to: string, text: string) =>
  peticion<{ message_id: string; to: string; status: string }>("POST", "/api/messages", {
    cuerpo: { to, text },
  });

export const listarConversaciones = () =>
  peticion<{ conversations: Conversacion[] }>("GET", "/api/messages/conversations");

export const listarSesiones = (senal?: AbortSignal) =>
  peticion<{ sessions: Sesion[] }>("GET", "/api/sessions", { senal });

export const cerrarSesion = (peer: string) =>
  peticion<{ closed: string }>("POST", `/api/sessions/${peer}/close`);

// ----------------------------------------------------------- cognición
export const crearObjetivo = (text: string, subtasks?: Subtarea[]) =>
  peticion<{ goal: Objetivo; tasks: Tarea[] }>("POST", "/api/goals", {
    cuerpo: { text, subtasks: subtasks && subtasks.length ? subtasks : undefined },
  });

export const listarObjetivos = (senal?: AbortSignal) =>
  peticion<{ goals: Objetivo[] }>("GET", "/api/goals", { senal });

export const obtenerObjetivo = (id: string) =>
  peticion<{ goal: Objetivo; tasks: Tarea[] }>("GET", `/api/goals/${id}`);

export const cancelarObjetivo = (id: string) =>
  peticion<{ goal: Objetivo }>("POST", `/api/goals/${id}/cancel`);

export const listarTareas = (
  filtro: { status?: string; goal_id?: string; limit?: number } = {},
  senal?: AbortSignal
) =>
  peticion<{ tasks: Tarea[] }>("GET", "/api/tasks", {
    query: { status: filtro.status || undefined, goal_id: filtro.goal_id || undefined, limit: filtro.limit },
    senal,
  });

export const obtenerTarea = (id: string) => peticion<Tarea>("GET", `/api/tasks/${id}`);

export const crearTarea = (datos: CrearTarea) =>
  peticion<Tarea>("POST", "/api/tasks", { cuerpo: datos });

export const cancelarTarea = (id: string) =>
  peticion<Tarea>("POST", `/api/tasks/${id}/cancel`);

// --------------------------------------------------------- cooperación
export const listarColaboraciones = (senal?: AbortSignal) =>
  peticion<{ collabs: Colaboracion[] }>("GET", "/api/collabs", { senal });

export const cancelarColaboracion = (id: string) =>
  peticion<{ cancelled: string }>("POST", `/api/collabs/${id}/cancel`);

// --------------------------------------------------- memoria/conocimiento
export const listarMemoria = (
  filtro: { category?: string; privacy?: string; limit?: number } = {},
  senal?: AbortSignal
) =>
  peticion<{ memories: Recuerdo[] }>("GET", "/api/memory", {
    query: {
      category: filtro.category || undefined,
      privacy: filtro.privacy || undefined,
      limit: filtro.limit,
    },
    senal,
  });

export const crearMemoria = (datos: CrearRecuerdo) =>
  peticion<Recuerdo>("POST", "/api/memory", { cuerpo: datos });

export const borrarMemoria = (id: string) =>
  peticion<{ deleted: string }>("DELETE", `/api/memory/${id}`);

export const buscarMemoria = (q: string, senal?: AbortSignal) =>
  peticion<{ results: Recuerdo[] }>("GET", "/api/memory/search", {
    query: { q },
    senal,
  });

export const listarConocimiento = (senal?: AbortSignal) =>
  peticion<{ knowledge: Conocimiento[] }>("GET", "/api/knowledge", { senal });

export const publicarConocimiento = (datos: CrearConocimiento) =>
  peticion<Conocimiento>("POST", "/api/knowledge", { cuerpo: datos });

export const buscarConocimiento = (q: string) =>
  peticion<{ results: Conocimiento[] }>("GET", "/api/knowledge/search", { query: { q } });

export const compartirConocimiento = (id: string, peerMurId: string) =>
  peticion<{ shared: string; to: string }>("POST", `/api/knowledge/${id}/share`, {
    cuerpo: { peer_mur_id: peerMurId },
  });

// ----------------------------------------------------------- proveedores
export const listarProveedores = (senal?: AbortSignal) =>
  peticion<{ providers: ProveedorEstado[]; circuits: unknown }>("GET", "/api/providers", {
    senal,
  });

export const crearProveedor = (datos: CrearProveedor) =>
  peticion<Record<string, unknown>>("POST", "/api/providers", { cuerpo: datos });

export const actualizarProveedor = (name: string, cambios: Record<string, unknown>) =>
  peticion<Record<string, unknown>>("PATCH", `/api/providers/${name}`, { cuerpo: cambios });

export const borrarProveedor = (name: string) =>
  peticion<{ deleted: string }>("DELETE", `/api/providers/${name}`);

export const probarProveedor = (name: string, prompt?: string, model?: string) => {
  const cuerpo: Record<string, string> = {};
  if (prompt) cuerpo.prompt = prompt;
  if (model) cuerpo.model = model;
  return peticion<ResultadoProbarProveedor>("POST", `/api/providers/${name}/test`, {
    cuerpo,
  });
};

export const usoProveedores = (limit = 50) =>
  peticion<{ usage: UsoProveedor[] }>("GET", "/api/providers/usage", { query: { limit } });

// ------------------------------------------------------------ gobernanza
export const obtenerPolitica = () => peticion<{ policy: Politica }>("GET", "/api/governance/policy");

export const actualizarPolitica = (changes: Record<string, unknown>) =>
  peticion<{ policy: Politica }>("PUT", "/api/governance/policy", { cuerpo: { changes } });

export const listarHerramientas = () =>
  peticion<{ tools: Herramienta[] }>("GET", "/api/governance/tools");

export const verificarGobernanza = (action: string, context: Record<string, unknown> = {}) =>
  peticion<DecisionGobernanza>("POST", "/api/governance/check", {
    cuerpo: { action, context },
  });

// -------------------------------------------------------------- seguridad
export const obtenerIncidentesSeguridad = (limit = 100) =>
  peticion<{ incidents: Incidente[] }>("GET", "/api/security/incidents", {
    query: { limit },
  });