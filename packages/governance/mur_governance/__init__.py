"""mur_governance — políticas de actuación, permisos y límites.

Jerarquía: permisos del usuario > políticas del MUR > acuerdos de
colaboración > preferencias operativas. Las políticas del MUR son
configurables por el operador; no existe un tope rígido de cantidad de
usuarios, participantes ni profundidad de delegación impuesto por el
código. Solo se aplican restricciones de seguridad/DoS (tamaño de
mensaje, rate limit, presupuesto) que protegen contra abuso, no contra
la cantidad de usuarios.
"""

from mur_governance.policies import DEFAULT_POLICY, Policy, validate_changes
from mur_governance.service import (
    ACTION_ACCEPT_TASK,
    ACTION_ACCESS_RESOURCE,
    ACTION_AUTO_ACCEPT_CONNECTION,
    ACTION_PRESENT_CONTACTS,
    ACTION_PUBLISH_KNOWLEDGE,
    ACTION_REQUEST_COLLAB,
    ACTION_RUN_TOOL,
    ACTION_SHARE_DATA,
    KNOWN_ACTIONS,
    Decision,
    GovernanceService,
)

__all__ = [
    "Policy",
    "DEFAULT_POLICY",
    "validate_changes",
    "GovernanceService",
    "Decision",
    "KNOWN_ACTIONS",
    "ACTION_SHARE_DATA",
    "ACTION_RUN_TOOL",
    "ACTION_REQUEST_COLLAB",
    "ACTION_ACCEPT_TASK",
    "ACTION_PUBLISH_KNOWLEDGE",
    "ACTION_ACCESS_RESOURCE",
    "ACTION_PRESENT_CONTACTS",
    "ACTION_AUTO_ACCEPT_CONNECTION",
]