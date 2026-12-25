"""mur_governance — políticas de actuación, permisos y límites.

Jerarquía: restricciones de seguridad (duras, en código) > permisos del
usuario > políticas del MUR > acuerdos de colaboración > preferencias.
Ningún acuerdo entre MURs puede anular una restricción superior: las
políticas solo pueden apretar los límites duros.
"""

from mur_governance.policies import DEFAULT_POLICY, HARD_LIMITS, Policy, validate_changes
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
    "HARD_LIMITS",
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