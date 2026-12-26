// Tipos del contrato API del nodo MUR (apps/node/mur_node/api).
// Reflejan las respuestas reales de los routers FastAPI.

/** GET /api/system/health (pública). */
export interface Salud {
  status: string;
  mur_id: string;
  name: string;
  identity_fingerprint: string;
  protocol_version: string;
  node_version: string;
  uptime_s: number;
}

/** Perfil público de un MUR (contrato de anuncio, protocolo 1.0). */
export interface PerfilPublico {
  mur_id: string;
  name: string;
  description: string;
  public_key: string;
  public_key_x25519?: string;
  capabilities: string[];
  interests: string[];
  availability: string;
  protocol_version?: string;
}

/** GET/PATCH /api/identity. */
export interface Identidad {
  profile: PerfilPublico;
  mur_id: string;
  fingerprint: string;
  ws_endpoint: string;
}

export interface CambioIdentidad {
  name?: string;
  description?: string;
  capabilities?: string[];
  interests?: string[];
  availability?: string;
}

/** GET /api/social/relationships y /contacts. */
export interface Relacion {
  id: string;
  peer_mur_id: string;
  state: string; // DISCOVERED | INVITED | PENDING | CONNECTED | BLOCKED
  profile: Partial<PerfilPublico> & Record<string, unknown>;
  peer_ed25519_pub: string;
  peer_x25519_pub: string;
  capabilities: string[];
  note: string;
  created_at: string;
  updated_at: string;
}

/** GET /api/social/invitations. */
export interface Invitacion {
  id: string;
  invite_id: string;
  code: string;
  target_mur_id: string;
  endpoint: string;
  state: string; // ACTIVE | REVOKED | EXPIRED
  uses: number;
  max_uses: number;
  created_at: string;
  expires_at: string;
}

export interface CrearInvitacion {
  endpoint?: string;
  expires_in_hours?: number;
  max_uses?: number;
  target_mur_id?: string;
}

/** GET /api/social/presentations. */
export interface Presentacion {
  id: string;
  role: string; // PRESENTER | RECIPIENT
  presenter_mur_id: string;
  counterpart_mur_id: string;
  counterpart_profile: Partial<PerfilPublico> & Record<string, unknown>;
  message: string;
  state: string; // PENDING | ACCEPTED | DECLINED
  created_at: string;
  expires_at: string;
}

/** GET /api/messages. */
export interface Mensaje {
  id: string;
  conv_id: string;
  peer_mur_id: string;
  direction: string; // "in" | "out"
  type: string;
  text: string;
  ts: string;
  delivered: boolean;
}

/** GET /api/messages/conversations. */
export interface Conversacion {
  conv_id: string;
  peer_mur_id: string;
  count: number;
  last_ts: string;
}

/** GET /api/sessions. */
export interface Sesion {
  peer_mur_id: string;
  state: string; // "established" | "closed"
  direction: string;
  cid: string;
  established_at: string;
  seq_send: number;
  seq_recv_last: number;
}

/** Objetivos (GET/POST /api/goals). */
export interface Objetivo {
  id: string;
  text: string;
  status: string; // CREATED | PLANNED | RUNNING | COMPLETED | FAILED | CANCELLED
  created_by: string;
  created_at: string;
  updated_at: string;
  result: {
    integrated?: string;
    subtasks?: Array<{
      task_id: string;
      title: string;
      status: string;
      assigned_mur_id: string;
      output_excerpt?: string;
      evidence_kind?: string;
    }>;
  };
  error: string;
}

export interface Subtarea {
  title: string;
  instruction: string;
  capability_hint?: string;
  budget_units?: number;
  kind?: string;
  expected_contains?: string;
}

/** Tareas (GET/POST /api/tasks). */
export interface Tarea {
  id: string;
  goal_id: string;
  collab_id: string;
  kind: string;
  title: string;
  instruction: string;
  capability_hint: string;
  expected_contains: string;
  status: string; // CREATED | PENDING | ACCEPTED | RUNNING | POSTPONED | COMPLETED | FAILED | CANCELLED | EXPIRED
  priority: number;
  owner_mur_id: string;
  assigned_mur_id: string;
  participants: string[];
  budget_units: number;
  spent_units: number;
  deadline: string;
  created_at: string;
  updated_at: string;
  result: { output?: string; ok?: boolean; error?: string; [clave: string]: unknown };
  error_log: Array<{ ts: string; error: string }>;
  attempt: number;
  max_attempts: number;
  delegation_depth: number;
  path: string[];
  evidence: Record<string, unknown>;
}

export interface CrearTarea {
  title: string;
  instruction: string;
  goal_id?: string;
  capability_hint?: string;
  budget_units?: number;
  deadline?: string;
  priority?: number;
  assigned_mur_id?: string;
  kind?: string;
  expected_contains?: string;
}

/** GET /api/collabs. */
export interface Colaboracion {
  id: string;
  goal_id: string;
  origin_mur_id: string;
  coordinator_mur_id: string;
  local_role: string; // COORDINATOR | EXECUTOR
  status: string; // ACTIVE | COMPLETED | FAILED | CANCELLED
  participants: string[];
  depth: number;
  created_at: string;
  updated_at: string;
  note: string;
  tasks?: Array<{
    id: string;
    title: string;
    status: string;
    assigned_mur_id: string;
  }>;
}

/** GET/POST /api/memory. */
export interface Recuerdo {
  id: string;
  category: string; // IDENTITY | SOCIAL | EPISODIC | OPERATIONAL | KNOWLEDGE
  kind: string;
  title: string;
  body: Record<string, unknown>;
  text: string;
  source_mur_id: string;
  privacy: string; // PRIVATE | SHARED | PUBLIC
  retention: string; // FOREVER | SESSION
  created_at: string;
  expires_at: string | null;
  pinned: boolean;
}

export interface CrearRecuerdo {
  category: string;
  title?: string;
  text?: string;
  body?: Record<string, unknown>;
  privacy?: string;
  retention?: string;
  kind?: string;
}

/** GET/POST /api/knowledge. */
export interface Conocimiento {
  id: string;
  title: string;
  body: string;
  author_mur_id: string;
  provenance: Record<string, unknown>;
  permissions: string[]; // use | revalidate | share
  tags: string[];
  source: string; // created | received
  created_at: string;
}

export interface CrearConocimiento {
  title: string;
  body: string;
  tags?: string[];
  permissions?: string[];
}

/** GET /api/providers. */
export interface ProveedorEstado {
  name: string;
  type: string;
  enabled: boolean;
  available: boolean;
  privacy_tier: string;
  priority: number;
  base_url: string;
  api_key: string; // enmascarado por el backend
  models: string[];
  error?: string;
}

export interface CrearProveedor {
  name: string;
  type: string;
  base_url?: string;
  api_key?: string;
  api_key_env?: string;
  /** Modelos configurados: [{ id: "modelo", tags?: string[] }]. */
  models?: Array<{ id: string; tags?: string[] }>;
  priority?: number;
  privacy_tier?: string;
  enabled?: boolean;
}

export interface ResultadoProbarProveedor {
  provider: string;
  ok: boolean;
  text: string;
  model: string;
  latency_ms: number;
  error: string;
  simulated: boolean;
  /** Modelos probados en orden (cuando la prueba recorrió varios). */
  models_tried?: string[];
  /** Nota legible cuando se probaron varios modelos. */
  note?: string;
}

/** GET /api/providers/usage. */
export interface UsoProveedor {
  ts: string;
  provider: string;
  model: string;
  task_id: string;
  units: number;
  ok: boolean;
  latency_ms: number;
  error: string;
}

/** Gobernanza. */
export type Politica = Record<string, unknown>;

export interface Herramienta {
  name: string;
  description: string;
  args: string[];
}

export interface DecisionGobernanza {
  allowed: boolean;
  requires_user: boolean;
  reason: string;
  rule: string;
}

/** Incidentes (GET /api/security/incidents y /api/system/incidents). */
export interface Incidente {
  id: string;
  ts: string;
  category: string;
  severity: string;
  actor: string;
  detail: Record<string, unknown>;
}

/** GET /api/system/activity. */
export interface EventoActividad {
  id: string;
  ts: string;
  kind: string;
  actor: string;
  peer: string;
  detail: Record<string, unknown>;
}

/** GET /api/system/metrics. */
export interface Metricas {
  counters: Record<string, number>;
  connections: Sesion[];
  budget: {
    daily_spent_units: number;
    daily_budget_units: number | null;
    task_budget_units: number | null;
  };
  provider_circuits: unknown;
}