"""mur_social — red social autónoma de cada MUR.

Cada MUR mantiene su propio grafo social, independiente de las
relaciones humanas de sus usuarios. Estados: DISCOVERED, INVITED,
PENDING, CONNECTED, BLOCKED (el bloqueo prevalece siempre). Capacidades:
invitar, aceptar, rechazar, bloquear, eliminar, consultar capacidades
autorizadas, presentar contactos y recuperarse de reinicios.

La aceptación automática de contactos solo ocurre con política explícita
y invitación válida.
"""

from mur_social.models import (
    ALLOWED_TRANSITIONS,
    INVITE_ACTIVE,
    INVITE_EXPIRED,
    INVITE_REVOKED,
    INVITE_USED,
    PRESENTATION_ACCEPTED,
    PRESENTATION_DECLINED,
    PRESENTATION_PENDING,
    PRESENTATION_SENT,
    RELATION_STATES,
    STATE_BLOCKED,
    STATE_CONNECTED,
    STATE_DISCOVERED,
    STATE_INVITED,
    STATE_PENDING,
    Invitation,
    Presentation,
    Relationship,
)
from mur_social.service import SocialService

__all__ = [
    "SocialService",
    "Relationship",
    "Invitation",
    "Presentation",
    "RELATION_STATES",
    "STATE_DISCOVERED",
    "STATE_INVITED",
    "STATE_PENDING",
    "STATE_CONNECTED",
    "STATE_BLOCKED",
    "ALLOWED_TRANSITIONS",
    "INVITE_ACTIVE",
    "INVITE_USED",
    "INVITE_REVOKED",
    "INVITE_EXPIRED",
    "PRESENTATION_PENDING",
    "PRESENTATION_ACCEPTED",
    "PRESENTATION_DECLINED",
    "PRESENTATION_SENT",
]