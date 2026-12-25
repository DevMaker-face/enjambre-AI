"""Modelos del grafo social de un MUR.

Cada MUR mantiene su propio registro social; las relaciones son
independientes de las relaciones humanas de sus usuarios.
"""

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

# Estados de relación (sección 9)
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

# Transiciones permitidas. BLOCKED solo se sale por desbloqueo explícito.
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


class Relationship(Base):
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