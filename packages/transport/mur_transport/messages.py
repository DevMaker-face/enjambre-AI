"""Protocolo de mensajería de MUR: envelope versionado y esquemas de payload.

Cada mensaje lleva: versión, identificador único, emisor, destinatario,
tipo, marca temporal, identificador de conversación, carga útil e
información de autenticación (``auth``: la sesión AEAD que lo transporta,
cid + secuencia en la cabecera del frame).

Validación mediante esquemas Pydantic (``TYPE_SPECS``), límites de
tamaño, expiración e idempotencia por ``id``.
"""

from __future__ import annotations

from datetime import timedelta
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from mur_kernel.clock import iso, parse_iso, utcnow
from mur_kernel.errors import ProtocolError
from mur_kernel.ids import new_uuid

PROTOCOL_VERSION = "1.0"


class MessageType(str, Enum):
    # Sistema
    PING = "PING"
    PONG = "PONG"
    ACK = "ACK"
    ERROR = "ERROR"
    SESSION_CLOSE = "SESSION_CLOSE"
    # Social
    CONNECTION_REQUEST = "CONNECTION_REQUEST"
    CONNECTION_ACCEPT = "CONNECTION_ACCEPT"
    CONNECTION_REJECT = "CONNECTION_REJECT"
    PROFILE_UPDATE = "PROFILE_UPDATE"
    CAPABILITY_ANNOUNCE = "CAPABILITY_ANNOUNCE"
    PRESENTATION = "PRESENTATION"
    PRESENTATION_RESPONSE = "PRESENTATION_RESPONSE"
    # Conversación directa
    MESSAGE = "MESSAGE"
    # Apertura y cierre de conversaciones (bilateral)
    CONVERSATION_OPEN_REQUEST = "CONVERSATION_OPEN_REQUEST"
    CONVERSATION_OPEN_ACCEPT = "CONVERSATION_OPEN_ACCEPT"
    CONVERSATION_OPEN_REJECT = "CONVERSATION_OPEN_REJECT"
    CONVERSATION_CLOSE_REQUEST = "CONVERSATION_CLOSE_REQUEST"
    CONVERSATION_CLOSE_ACCEPT = "CONVERSATION_CLOSE_ACCEPT"
    # Solicitudes de comunicación
    COMMUNICATION_REQUEST = "COMMUNICATION_REQUEST"
    COMMUNICATION_RESPONSE = "COMMUNICATION_RESPONSE"
    # Cooperación
    COLLAB_REQUEST = "COLLAB_REQUEST"
    COLLAB_RESPONSE = "COLLAB_RESPONSE"
    TASK_DELIVERY = "TASK_DELIVERY"
    TASK_CANCEL = "TASK_CANCEL"
    TASK_STATUS = "TASK_STATUS"
    # Conocimiento
    KNOWLEDGE_SHARE = "KNOWLEDGE_SHARE"
    KNOWLEDGE_QUERY = "KNOWLEDGE_QUERY"
    KNOWLEDGE_RESPONSE = "KNOWLEDGE_RESPONSE"


SYSTEM_TYPES = frozenset(
    {
        MessageType.PING,
        MessageType.PONG,
        MessageType.ACK,
        MessageType.ERROR,
        MessageType.SESSION_CLOSE,
    }
)


# ---------------------------------------------------------------- payloads
class PingPayload(BaseModel):
    pass


class PongPayload(BaseModel):
    pass


class AckPayload(BaseModel):
    ref: str


class ErrorPayload(BaseModel):
    code: str
    message: str = ""
    ref: str | None = None


class SessionClosePayload(BaseModel):
    reason: str = ""


class ConnectionRequestPayload(BaseModel):
    profile: dict[str, Any]
    invite_id: str | None = None


class ConnectionAcceptPayload(BaseModel):
    profile: dict[str, Any]
    invite_id: str | None = None


class ConnectionRejectPayload(BaseModel):
    reason: str = ""


class ProfileUpdatePayload(BaseModel):
    profile: dict[str, Any]


class CapabilityAnnouncePayload(BaseModel):
    capabilities: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)


class PresentationPayload(BaseModel):
    presentation_id: str
    presenter_profile: dict[str, Any]
    counterpart_profile: dict[str, Any]
    message: str = ""


class PresentationResponsePayload(BaseModel):
    presentation_id: str
    accepted: bool


class MessagePayload(BaseModel):
    text: str = Field(min_length=1)


# --- Apertura y cierre de conversaciones ---
class ConversationOpenRequestPayload(BaseModel):
    conversation_id: str
    channel_id: str
    peer_mur_id: str
    purpose: str = ""


class ConversationOpenAcceptPayload(BaseModel):
    conversation_id: str
    accepted: bool
    reason: str = ""


class ConversationOpenRejectPayload(BaseModel):
    conversation_id: str
    reason: str = ""


class ConversationCloseRequestPayload(BaseModel):
    conversation_id: str
    reason: str = ""


class ConversationCloseAcceptPayload(BaseModel):
    conversation_id: str
    acknowledged: bool


# --- Solicitudes de comunicación ---
class CommunicationRequestPayload(BaseModel):
    request_id: str
    peer_mur_id: str
    state: str  # NEW | PENDING | ACCEPTED | ACTIVE | DEFERRED | REJECTED | BLOCKED | EXPIRED
    purpose: str = ""
    expires_at: str = ""


class CommunicationResponsePayload(BaseModel):
    request_id: str
    decision: str  # ACCEPTED | REJECTED | DEFERRED
    reason: str = ""


class CollabRequestPayload(BaseModel):
    collab_id: str
    goal_id: str
    task_id: str
    title: str
    instruction: str
    capability_hint: str = ""
    budget_units: int = Field(default=1, ge=1)
    deadline: str = ""
    depth: int = Field(default=0, ge=0)
    path: list[str] = Field(default_factory=list)
    origin_mur_id: str = ""
    participants: list[str] = Field(default_factory=list)
    kind: str = "solve"  # solve | validate (validación cruzada)


class CollabResponsePayload(BaseModel):
    decision: str  # accept | reject | postpone
    collab_id: str
    task_id: str
    reason: str = ""
    proposed_deadline: str | None = None


class TaskEvidence(BaseModel):
    """Evidencia de ejecución real (no de una respuesta que 'afirma' ejecutarse)."""

    kind: str  # model_response | tool_output | composite
    provider: str = ""
    model: str = ""
    prompt_hash: str = ""
    response_hash: str = ""
    executed_at: str = ""
    simulated: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class TaskResult(BaseModel):
    ok: bool
    output: str = ""
    evidence: TaskEvidence | None = None
    error: str = ""


class TaskDeliveryPayload(BaseModel):
    collab_id: str
    task_id: str
    origin_mur_id: str
    result: TaskResult
    duration_ms: int = 0


class TaskCancelPayload(BaseModel):
    collab_id: str
    task_id: str
    reason: str = ""


class TaskStatusPayload(BaseModel):
    collab_id: str
    task_id: str
    state: str


class KnowledgeSharePayload(BaseModel):
    knowledge_id: str
    title: str
    body: str
    permissions: list[str] = Field(default_factory=lambda: ["use"])
    provenance: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    author_mur_id: str = ""


class KnowledgeQueryPayload(BaseModel):
    query: str
    limit: int = Field(default=10, ge=1, le=100)


class KnowledgeResponsePayload(BaseModel):
    items: list[dict[str, Any]] = Field(default_factory=list)


TYPE_SPECS: dict[MessageType, type[BaseModel]] = {
    MessageType.PING: PingPayload,
    MessageType.PONG: PongPayload,
    MessageType.ACK: AckPayload,
    MessageType.ERROR: ErrorPayload,
    MessageType.SESSION_CLOSE: SessionClosePayload,
    MessageType.CONNECTION_REQUEST: ConnectionRequestPayload,
    MessageType.CONNECTION_ACCEPT: ConnectionAcceptPayload,
    MessageType.CONNECTION_REJECT: ConnectionRejectPayload,
    MessageType.PROFILE_UPDATE: ProfileUpdatePayload,
    MessageType.CAPABILITY_ANNOUNCE: CapabilityAnnouncePayload,
    MessageType.PRESENTATION: PresentationPayload,
    MessageType.PRESENTATION_RESPONSE: PresentationResponsePayload,
    MessageType.MESSAGE: MessagePayload,
    MessageType.CONVERSATION_OPEN_REQUEST: ConversationOpenRequestPayload,
    MessageType.CONVERSATION_OPEN_ACCEPT: ConversationOpenAcceptPayload,
    MessageType.CONVERSATION_OPEN_REJECT: ConversationOpenRejectPayload,
    MessageType.CONVERSATION_CLOSE_REQUEST: ConversationCloseRequestPayload,
    MessageType.CONVERSATION_CLOSE_ACCEPT: ConversationCloseAcceptPayload,
    MessageType.COMMUNICATION_REQUEST: CommunicationRequestPayload,
    MessageType.COMMUNICATION_RESPONSE: CommunicationResponsePayload,
    MessageType.COLLAB_REQUEST: CollabRequestPayload,
    MessageType.COLLAB_RESPONSE: CollabResponsePayload,
    MessageType.TASK_DELIVERY: TaskDeliveryPayload,
    MessageType.TASK_CANCEL: TaskCancelPayload,
    MessageType.TASK_STATUS: TaskStatusPayload,
    MessageType.KNOWLEDGE_SHARE: KnowledgeSharePayload,
    MessageType.KNOWLEDGE_QUERY: KnowledgeQueryPayload,
    MessageType.KNOWLEDGE_RESPONSE: KnowledgeResponsePayload,
}


# ---------------------------------------------------------------- envelope
class Envelope(BaseModel):
    """Envelope de protocolo; la forma canónica sobre el cable."""

    model_config = ConfigDict(populate_by_name=True)

    v: str = PROTOCOL_VERSION
    id: str
    from_: str = Field(alias="from")
    to: str
    type: MessageType
    ts: str
    conv_id: str | None = None
    expires_at: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    auth: dict[str, Any] = Field(default_factory=dict)


def build_envelope(
    from_mur_id: str,
    to_mur_id: str,
    msg_type: MessageType,
    payload: BaseModel | dict[str, Any],
    conv_id: str | None = None,
    ttl_seconds: float | None = None,
) -> Envelope:
    """Construye y valida un envelope saliente."""
    spec = TYPE_SPECS.get(msg_type)
    if spec is None:
        raise ProtocolError(f"tipo de mensaje desconocido: {msg_type}")
    if isinstance(payload, BaseModel):
        payload_dict = payload.model_dump(mode="json")
    else:
        try:
            payload_dict = spec.model_validate(payload).model_dump(mode="json")
        except ValidationError as exc:
            raise ProtocolError(f"payload inválido para {msg_type}: {exc}") from exc
    envelope = Envelope(
        id=new_uuid(),
        from_=from_mur_id,
        to=to_mur_id,
        type=msg_type,
        ts=iso(utcnow()),
        conv_id=conv_id,
        payload=payload_dict,
        auth={"mode": "session"},
    )
    if ttl_seconds is not None:
        envelope.expires_at = iso(utcnow() + timedelta(seconds=ttl_seconds))
    return envelope


def parse_envelope(data: dict[str, Any], local_mur_id: str, max_bytes: int) -> Envelope:
    """Valida un envelope entrante de forma exhaustiva.

    Comprueba versión, campos obligatorios, destinatario, expiración,
    tamaño y esquema del payload. Lanza ProtocolError en cualquier
    incumplimiento.
    """
    if not isinstance(data, dict):
        raise ProtocolError("envelope no es un objeto")
    import json as _json

    if len(_json.dumps(data, ensure_ascii=False)) > max_bytes:
        raise ProtocolError("envelope excede el límite de tamaño")
    if data.get("v") != PROTOCOL_VERSION:
        raise ProtocolError(f"versión de protocolo no soportada: {data.get('v')!r}")
    for field_name in ("id", "from", "to", "type", "ts"):
        if not isinstance(data.get(field_name), str) or not data[field_name]:
            raise ProtocolError(f"envelope sin el campo obligatorio '{field_name}'")
    if data["to"] != local_mur_id:
        raise ProtocolError("el envelope no está dirigido a este MUR")
    try:
        msg_type = MessageType(data["type"])
    except ValueError as exc:
        raise ProtocolError(f"tipo de mensaje desconocido: {data['type']}") from exc
    spec = TYPE_SPECS.get(msg_type)
    if spec is None:
        raise ProtocolError(f"esquema ausente para el tipo {msg_type}")
    try:
        spec.model_validate(data.get("payload") or {})
    except ValidationError as exc:
        raise ProtocolError(f"payload inválido para {msg_type}: {exc}") from exc
    expires_at = data.get("expires_at")
    if expires_at:
        try:
            if parse_iso(expires_at) < utcnow():
                raise ProtocolError("envelope caducado")
        except ValueError as exc:
            raise ProtocolError("envelope con fecha de expiración inválida") from exc
    try:
        return Envelope.model_validate(data)
    except ValidationError as exc:
        raise ProtocolError(f"envelope inválido: {exc}") from exc