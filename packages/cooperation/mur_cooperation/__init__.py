"""mur_cooperation — cooperación multiagente entre MURs independientes.

Protocolo de colaboración sin compartir proceso, memoria ni base de
datos: solicitud -> evaluación (capacidad, recursos, permisos, tiempo,
presupuesto) -> negociación (aceptar/rechazar/aplazar) -> ejecución local
-> entrega con evidencia -> verificación -> integración.

Restricciones del MVP: máximo tres MURs por colaboración, profundidad de
delegación configurable con tope duro, presupuesto y tiempo por tarea,
cancelación y prevención de ciclos. Se distingue la ejecución real de una
respuesta que sólo afirma haberse ejecutado (evidencia verificable).
"""

from mur_cooperation.models import (
    COLLAB_ACTIVE,
    COLLAB_CANCELLED,
    COLLAB_COMPLETED,
    COLLAB_FAILED,
    COLLAB_STATES,
    ROLE_COORDINATOR,
    ROLE_EXECUTOR,
    ROLE_PARTICIPANT,
    CollabSession,
)
from mur_cooperation.service import MAX_DEPTH_HARD, MAX_PARTICIPANTS_HARD, CooperationService

__all__ = [
    "CooperationService",
    "CollabSession",
    "COLLAB_STATES",
    "COLLAB_ACTIVE",
    "COLLAB_COMPLETED",
    "COLLAB_FAILED",
    "COLLAB_CANCELLED",
    "ROLE_COORDINATOR",
    "ROLE_EXECUTOR",
    "ROLE_PARTICIPANT",
    "MAX_PARTICIPANTS_HARD",
    "MAX_DEPTH_HARD",
]