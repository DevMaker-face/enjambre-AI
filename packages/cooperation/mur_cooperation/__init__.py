"""mur_cooperation — cooperación multiagente entre MURs independientes.

Protocolo de colaboración sin compartir proceso, memoria ni base de
datos: solicitud -> evaluación (capacidad, recursos, permisos, tiempo,
presupuesto) -> negociación (aceptar/rechazar/aplazar) -> ejecución local
-> entrega con evidencia -> verificación -> integración.

Restricciones del MVP: profundidad de delegación configurable, presupuesto
y tiempo por tarea, cancelación y prevención de ciclos. No existe un tope
rígido de cantidad de participantes ni de profundidad de delegación: el
operador los establece a través de la política de gobernanza. Se distingue
la ejecución real de una respuesta que sólo afirma haberse ejecutado
(evidencia verificable).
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
from mur_cooperation.service import CooperationService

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
]