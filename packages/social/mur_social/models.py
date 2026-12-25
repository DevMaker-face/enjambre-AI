"""Modelos del grafo social de un MUR.

Cada MUR mantiene su propio registro social; las relaciones son
independientes de las relaciones humanas de sus usuarios.
"""

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

# ============================================================================
# ESTADOS DE RELACIÓN SOCIAL (vínculo persistente entre MURs)
# ============================================================================
STATE_DISCOVERED = "DISCOVERED"
STATE_INVITED = "INVITED"
STATE_PENDING = "PENDING"
STATE_CONNECTED = "CONNECTED"
STATE_BLOCKED = "BLOCKED"
RELATION_STATES = (
    STATE_DISCOVERED,
    STATE_INVITED,
    STATE_PENDING,
    STATE_CONNECTED,
    STATE_BLOCKED,
)

# Transiciones permitidas de relación. BLOCKED solo se sale por desbloqueo explícito.
ALLOWED_TRANSITIONS: dict[str | None, set[str]] = {
    None: set(RELATION_STATES),
    STATE_DISCOVERED: {STATE_INVITED, STATE_PENDING, STATE_CONNECTED, STATE_BLOCKED},
    STATE_INVITED: {STATE_PENDING, STATE_CONNECTED, STATE_DISCOVERED, STATE_BLOCKED},
    STATE_PENDING: {STATE_CONNECTED, STATE_INVITED, STATE_DISCOVERED, STATE_BLOCKED},
    STATE_CONNECTED: {STATE_DISCOVERED, STATE_BLOCKED},
    STATE_BLOCKED: {STATE_DISCOVERED},
}

# Invitaciones
INVITE_ACTIVE = "ACTIVE"
INVITE_USED = "USED"
INVITE_REVOKED = "REVOKED"
INVITE_EXPIRED = "EXPIRED"

# Presentaciones
PRESENTATION_PENDING = "PENDING"
PRESENTATION_ACCEPTED = "ACCEPTED"
PRESENTATION_DECLINED = "DECLINED"
PRESENTATION_SENT = "SENT"


# ============================================================================
# ESTADOS DE CONEXIÓN (canal de comunicación entre dos MURs)
# Descubierto -> Identificado -> Solicitud enviada -> Validación pendiente ->
# Validado bilateralmente -> Vinculado -> Canal establecido -> Canal operativo ->
# Conexión interrumpida -> Conexión revocada
# ============================================================================
CONN_STATE_DISCOVERED = "DISCOVERED"
CONN_STATE_IDENTIFIED = "IDENTIFIED"
CONN_STATE_REQUEST_SENT = "REQUEST_SENT"
CONN_STATE_VALIDATION_PENDING = "VALIDATION_PENDING"
CONN_STATE_VALIDATED_BILATERALLY = "VALIDATED_BILATERALLY"
CONN_STATE_LINKED = "LINKED"
CONN_STATE_CHANNEL_ESTABLISHED = "CHANNEL_ESTABLISHED"
CONN_STATE_CHANNEL_OPERATIONAL = "CHANNEL_OPERATIONAL"
CONN_STATE_CONNECTION_INTERRUPTED = "CONNECTION_INTERRUPTED"
CONN_STATE_CONNECTION_REVOKED = "CONNECTION_REVOKED"
CONN_STATES = (
    CONN_STATE_DISCOVERED,
    CONN_STATE_IDENTIFIED,
    CONN_STATE_REQUEST_SENT,
    CONN_STATE_VALIDATION_PENDING,
    CONN_STATE_VALIDATED_BILATERALLY,
    CONN_STATE_LINKED,
    CONN_STATE_CHANNEL_ESTABLISHED,
    CONN_STATE_CHANNEL_OPERATIONAL,
    CONN_STATE_CONNECTION_INTERRUPTED,
    CONN_STATE_CONNECTION_REVOKED,
)

# Transiciones permitidas de conexión
ALLOWED_CONN_TRANSITIONS: dict[str | None, set[str]] = {
    None: {CONN_STATE_DISCOVERED},
    CONN_STATE_DISCOVERED: {CONN_STATE_IDENTIFIED},
    CONN_STATE_IDENTIFIED: {CONN_STATE_REQUEST_SENT},
    CONN_STATE_REQUEST_SENT: {CONN_STATE_VALIDATION_PENDING},
    CONN_STATE_VALIDATION_PENDING: {CONN_STATE_VALIDATED_BILATERALLY},
    CONN_STATE_VALIDATED_BILATERALLY: {CONN_STATE_LINKED},
    CONN_STATE_LINKED: {CONN_STATE_CHANNEL_ESTABLISHED},
    CONN_STATE_CHANNEL_ESTABLISHED: {CONN_STATE_CHANNEL_OPERATIONAL},
    CONN_STATE_CHANNEL_OPERATIONAL: {
        CONN_STATE_CONNECTION_INTERRUPTED,
        CONN_STATE_CONNECTION_REVOKED,
    },
    CONN_STATE_CONNECTION_INTERRUPTED: {CONN_STATE_CHANNEL_OPERATIONAL},
    CONN_STATE_CONNECTION_REVOKED: {CONN_STATE_DISCOVERED},
}


# ============================================================================
# ESTADOS DE SOLICITUD DE COMUNICACIÓN
# ============================================================================
COMM_REQ_NEW = "NEW"
COMM_REQ_PENDING = "PENDING"
COMM_REQ_ACCEPTED = "ACCEPTED"
COMM_REQ_ACTIVE = "ACTIVE"
COMM_REQ_DEFERRED = "DEFERRED"
COMM_REQ_REJECTED = "REJECTED"
COMM_REQ_BLOCKED = "BLOCKED"
COMM_REQ_EXPIRED = "EXPIRED"
COMM_REQ_STATES = (
    COMM_REQ_NEW,
    COMM_REQ_PENDING,
    COMM_REQ_ACCEPTED,
    COMM_REQ_ACTIVE,
    COMM_REQ_DEFERRED,
    COMM_REQ_REJECTED,
    COMM_REQ_BLOCKED,
    COMM_REQ_EXPIRED,
)

# Estados de conversación (sesión temporal)
CONVO_STATE_OPENING = "OPENING"
CONVO_STATE_OPEN = "OPEN"
CONVO_STATE_CLOSING = "CLOSING"
CONVO_STATE_CLOSED = "CLOSED"
CONVO_STATES = (CONVO_STATE_OPENING, CONVO_STATE_OPEN, CONVO_STATE_CLOSING, CONVO_STATE_CLOSED)


# ============================================================================
# MODELOS DE BASE DE DATOS
# ============================================================================

class Relationship(Base):
    """Relación social persistente entre dos MURs.

    Es el vínculo de alto nivel, independiente del canal de comunicación
    y de las conversaciones temporales.
    """

    __tablename__ = "relationships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    peer_mur_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    state: Mapped[str] = mapped_column(String(16), default=STATE_DISCOVERED, index=True)
    peer_profile: Mapped[dict] = mapped_column(JSON, default=dict)
    peer_ed25519_pub: Mapped[str] = mapped_column(String(64), default="")
    peer_x25519_pub: Mapped[str] = mapped_column(String(64), default="")
    capabilities: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class Invitation(Base):
    """Invitación de conexión emitida por este MUR (revocable, con caducidad)."""

    __tablename__ = "invitations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    invite_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    code: Mapped[str] = mapped_column(Text)  # código completo firmado
    target_mur_id: Mapped[str] = mapped_column(String(80), default="")  # "" = abierta
    endpoint: Mapped[str] = mapped_column(String(255), default="")
    state: Mapped[str] = mapped_column(String(16), default=INVITE_ACTIVE, index=True)
    uses: Mapped[int] = mapped_column(default=0)
    max_uses: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str] = mapped_column(String(40))


class Presentation(Base):
    """Presentación social: un MUR facilita el descubrimiento entre contactos.

    role: PRESENTER (la presenté yo) o RECIPIENT (me presentaron).
    Una presentación NUNCA establece relación automáticamente: las
    entidades involucradas deben aceptar o rechazar.
    """

    __tablename__ = "presentations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    role: Mapped[str] = mapped_column(String(16))  # PRESENTER | RECIPIENT
    presenter_mur_id: Mapped[str] = mapped_column(String(80), default="")
    counterpart_mur_id: Mapped[str] = mapped_column(String(80), default="")
    counterpart_profile: Mapped[dict] = mapped_column(JSON, default=dict)
    message: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(16), default=PRESENTATION_PENDING, index=True)
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str] = mapped_column(String(40), default="")


class CommunicationChannel(Base):
    """Canal de comunicación reutilizable entre dos MURs vinculados.

    Un canal persiste más allá de una conversación concreta. Una vez
    establecido, puede reutilizarse para múltiples conversaciones sin
    crear duplicados.
    """

    __tablename__ = "communication_channels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    channel_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    peer_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    state: Mapped[str] = mapped_column(String(32), default=CONN_STATE_DISCOVERED, index=True)
    endpoint: Mapped[str] = mapped_column(String(255), default="")
    peer_ed25519_pub: Mapped[str] = mapped_column(String(64), default="")
    peer_x25519_pub: Mapped[str] = mapped_column(String(64), default="")
    capabilities: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    last_used_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")


class Conversation(Base):
    """Conversación: sesión temporal de interacción sobre un canal existente.

    Iniciar o finalizar una conversación no afecta al canal ni a la
    relación social subyacente.
    """

    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    channel_id: Mapped[str] = mapped_column(String(40), index=True)
    peer_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    state: Mapped[str] = mapped_column(String(16), default=CONVO_STATE_OPENING, index=True)
    started_at: Mapped[str] = mapped_column(String(40))
    ended_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    initiator_mur_id: Mapped[str] = mapped_column(String(80), default="")
    close_reason: Mapped[str] = mapped_column(Text, default="")


class CommunicationRequest(Base):
    """Solicitud de comunicación entre dos MURs.

    Estados: NEW, PENDING, ACCEPTED, ACTIVE, DEFERRED, REJECTED, BLOCKED, EXPIRED.
    """

    __tablename__ = "communication_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    peer_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    state: Mapped[str] = mapped_column(String(16), default=COMM_REQ_NEW, index=True)
    channel_id: Mapped[str] = mapped_column(String(40), default="")
    conversation_id: Mapped[str] = mapped_column(String(40), default="")
    purpose: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    responded_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    response_reason: Mapped[str] = mapped_column(Text, default="")


# ============================================================================
# CÍRCULOS SOCIALES Y CANALES ESPECIALIZADOS
# ============================================================================

# Tipos de círculo
CIRCLE_TYPE_FAMILY = "family"
CIRCLE_TYPE_FRIENDS = "friends"
CIRCLE_TYPE_TRUST = "trust"
CIRCLE_TYPE_INTEREST = "interest"
CIRCLE_TYPE_AFFINITY = "affinity"
CIRCLE_TYPE_COMMUNITY = "community"
CIRCLE_TYPE_COLLABORATION = "collaboration"
CIRCLE_TYPE_HELP = "help"
CIRCLE_TYPE_EMERGENCY = "emergency"
CIRCLE_TYPE_SECURITY = "security"
CIRCLE_TYPE_NEEDS = "needs"
CIRCLE_TYPE_TRADE = "trade"
CIRCLE_TYPE_CUSTOM = "custom"
CIRCLE_TYPES = (
    CIRCLE_TYPE_FAMILY,
    CIRCLE_TYPE_FRIENDS,
    CIRCLE_TYPE_TRUST,
    CIRCLE_TYPE_INTEREST,
    CIRCLE_TYPE_AFFINITY,
    CIRCLE_TYPE_COMMUNITY,
    CIRCLE_TYPE_COLLABORATION,
    CIRCLE_TYPE_HELP,
    CIRCLE_TYPE_EMERGENCY,
    CIRCLE_TYPE_SECURITY,
    CIRCLE_TYPE_NEEDS,
    CIRCLE_TYPE_TRADE,
    CIRCLE_TYPE_CUSTOM,
)

# Niveles de privacidad de círculo
CIRCLE_PRIVACY_PUBLIC = "PUBLIC"
CIRCLE_PRIVACY_PRIVATE = "PRIVATE"
CIRCLE_PRIVACY_RESTRICTED = "RESTRICTED"
CIRCLE_PRIVACY_TEMPORARY = "TEMPORARY"
CIRCLE_PRIVACIES = (
    CIRCLE_PRIVACY_PUBLIC,
    CIRCLE_PRIVACY_PRIVATE,
    CIRCLE_PRIVACY_RESTRICTED,
    CIRCLE_PRIVACY_TEMPORARY,
)

# Roles en círculo
CIRCLE_ROLE_OWNER = "owner"
CIRCLE_ROLE_MODERATOR = "moderator"
CIRCLE_ROLE_MEMBER = "member"
CIRCLE_ROLES = (CIRCLE_ROLE_OWNER, CIRCLE_ROLE_MODERATOR, CIRCLE_ROLE_MEMBER)

# Estados de membresía
MEMBERSHIP_ACTIVE = "ACTIVE"
MEMBERSHIP_PENDING = "PENDING"
MEMBERSHIP_REVOKED = "REVOKED"
MEMBERSHIP_LEFT = "LEFT"
MEMBERSHIP_STATES = (MEMBERSHIP_ACTIVE, MEMBERSHIP_PENDING, MEMBERSHIP_REVOKED, MEMBERSHIP_LEFT)


class Circle(Base):
    """Círculo social: grupo de MURs con un propósito común.

    Los círculos permiten organizar relaciones en grupos con finalidades
    específicas (familia, confianza, intereses, ayuda, emergencia, etc.).
    Un MUR puede pertenecer a múltiples círculos.
    """

    __tablename__ = "circles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    circle_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    circle_type: Mapped[str] = mapped_column(String(32), default=CIRCLE_TYPE_CUSTOM, index=True)
    privacy: Mapped[str] = mapped_column(String(16), default=CIRCLE_PRIVACY_PRIVATE, index=True)
    owner_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    is_temporary: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class CircleMembership(Base):
    """Membresía de un MUR en un círculo social."""

    __tablename__ = "circle_memberships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    circle_id: Mapped[str] = mapped_column(String(40), index=True)
    member_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    role: Mapped[str] = mapped_column(String(16), default=CIRCLE_ROLE_MEMBER, index=True)
    state: Mapped[str] = mapped_column(String(16), default=MEMBERSHIP_ACTIVE, index=True)
    joined_at: Mapped[str] = mapped_column(String(40))
    left_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class ChannelCategory(Base):
    """Categoría de canal de comunicación especializado.

    Define tipos de canales con reglas de pertenencia y privacidad
    específicas (familia, ayuda, emergencia, comercio, etc.).
    """

    __tablename__ = "channel_categories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    category_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    category_type: Mapped[str] = mapped_column(String(32), default=CIRCLE_TYPE_CUSTOM, index=True)
    is_public: Mapped[bool] = mapped_column(default=False)
    requires_approval: Mapped[bool] = mapped_column(default=False)
    max_members: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))