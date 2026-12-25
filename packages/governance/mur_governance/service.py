"""Servicio de gobernanza: decisiones de autorización antes de actuar.

Toda acción sensible pasa por ``GovernanceService.check``:

1. Reglas de seguridad duras (código; no anulables por política ni acuerdo).
2. Bloqueos: si el contexto indica ``peer_blocked``, se deniega siempre.
3. Políticas del MUR (usuario -> MUR).
4. Restricciones de acuerdos de colaboración (solo pueden apretar).

``Decision.allowed`` denota autorización plena; ``Decision.requires_user``
indica que la acción no está prohibida pero exige decisión explícita del
usuario (p. ej. aceptar una tarea con auto-aceptación desactivada).
"""

from dataclasses import dataclass, field
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import GovernanceDenied
from mur_kernel.events import EventBus
from mur_governance.models import POLICY_KEY, PolicyRecord
from mur_governance.policies import Policy

# Acciones conocidas por el sistema
ACTION_SHARE_DATA = "share_data"
ACTION_RUN_TOOL = "run_tool"
ACTION_REQUEST_COLLAB = "request_collab"
ACTION_ACCEPT_TASK = "accept_task"
ACTION_PUBLISH_KNOWLEDGE = "publish_knowledge"
ACTION_ACCESS_RESOURCE = "access_resource"
ACTION_PRESENT_CONTACTS = "present_contacts"
ACTION_AUTO_ACCEPT_CONNECTION = "auto_accept_connection"

KNOWN_ACTIONS = frozenset(
    {
        ACTION_SHARE_DATA,
        ACTION_RUN_TOOL,
        ACTION_REQUEST_COLLAB,
        ACTION_ACCEPT_TASK,
        ACTION_PUBLISH_KNOWLEDGE,
        ACTION_ACCESS_RESOURCE,
        ACTION_PRESENT_CONTACTS,
        ACTION_AUTO_ACCEPT_CONNECTION,
    }
)


@dataclass
class Decision:
    allowed: bool
    reason: str = ""
    rule: str = ""
    requires_user: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class GovernanceService:
    def __init__(self, uow: UnitOfWork, mur_id: str, bus: EventBus | None = None) -> None:
        self._uow = uow
        self._mur_id = mur_id
        self._bus = bus
        self._cached: Policy | None = None

    # -- política ---------------------------------------------------------
    def policy(self) -> Policy:
        if self._cached is not None:
            return self._cached
        with self._uow.session() as session:
            record = session.get(PolicyRecord, POLICY_KEY)
            data = record.value if record else {}
        self._cached = Policy(data)
        return self._cached

    def update(self, **changes: Any) -> Policy:
        """Actualiza la política (validada; solo puede apretar límites duros)."""
        current = self.policy().as_dict()
        merged = {**current, **changes}
        new_policy = Policy(merged)  # validate_changes corre dentro
        with self._uow.session() as session:
            record = session.get(PolicyRecord, POLICY_KEY)
            if record is None:
                record = PolicyRecord(key=POLICY_KEY, value={}, updated_at="")
                session.add(record)
            record.value = {
                k: v for k, v in new_policy.as_dict().items() if k in changes
            }
            record.updated_at = iso(utcnow())
        self._cached = new_policy
        if self._bus:
            self._bus.publish(
                "governance.policy_updated", {"changes": sorted(changes.keys())}
            )
        return new_policy

    # -- decisiones ----------------------------------------------------------
    def check(self, action: str, context: dict[str, Any] | None = None) -> Decision:
        context = context or {}
        if action not in KNOWN_ACTIONS:
            raise GovernanceDenied(f"acción desconocida: {action}")

        # 1) Reglas de seguridad duras (no anulables).
        if context.get("peer_blocked"):
            return Decision(False, "el par está bloqueado; el bloqueo prevalece", "hard:block")
        if action == ACTION_SHARE_DATA and context.get("privacy") == "PRIVATE":
            return Decision(False, "la memoria privada no se comparte", "hard:private-memory")
        if context.get("remote_code_execution"):
            return Decision(False, "ejecución remota arbitraria prohibida", "hard:no-remote-code")

        policy = self.policy()

        # 2) Bloqueos y límites de colaboración.
        depth = int(context.get("delegation_depth", 0))
        if action == ACTION_REQUEST_COLLAB:
            if depth > policy.get("max_delegation_depth"):
                return Decision(
                    False,
                    f"profundidad de delegación {depth} supera el máximo "
                    f"{policy.get('max_delegation_depth')}",
                    "policy:depth",
                )
            participants = int(context.get("participants", 1))
            if participants > policy.get("max_collab_participants"):
                return Decision(
                    False,
                    f"colaboración con {participants} MURs supera el máximo "
                    f"{policy.get('max_collab_participants')}",
                    "policy:participants",
                )
            budget = int(context.get("budget_units", 0))
            if budget > policy.get("task_budget_units"):
                return Decision(
                    False,
                    f"presupuesto {budget} supera el máximo por tarea "
                    f"{policy.get('task_budget_units')}",
                    "policy:task-budget",
                )
            daily_spent = int(context.get("daily_spent_units", 0))
            if daily_spent + budget > policy.get("daily_budget_units"):
                return Decision(
                    False,
                    f"presupuesto diario agotado ({daily_spent}+{budget} > "
                    f"{policy.get('daily_budget_units')})",
                    "policy:daily-budget",
                )
            if context.get("cycle_in_path"):
                return Decision(False, "ciclo de delegación detectado", "hard:cycle")
            return Decision(True, "colaboración permitida por políticas", "policy:collab")

        # 3) Reglas por acción.
        if action == ACTION_RUN_TOOL:
            tool = context.get("tool", "")
            if not policy.get("allow_tool_execution"):
                return Decision(False, "ejecución de herramientas desactivada", "policy:tools-off")
            if tool not in policy.get("allowed_tools", []):
                return Decision(False, f"herramienta no autorizada: {tool}", "policy:tool-list")
            return Decision(True, "herramienta autorizada", "policy:tool-ok")

        if action == ACTION_ACCEPT_TASK:
            if policy.get("auto_accept_collabs"):
                return Decision(True, "auto-aceptación de tareas activada", "policy:auto-collab")
            return Decision(
                False,
                "la política exige decisión del usuario para aceptar tareas",
                "policy:manual-collab",
                requires_user=True,
            )

        if action == ACTION_PUBLISH_KNOWLEDGE:
            if context.get("privacy") == "PRIVATE":
                return Decision(False, "no se publica conocimiento privado", "hard:private-knowledge")
            if not context.get("permissions"):
                return Decision(False, "el conocimiento debe declarar permisos", "policy:knowledge-perms")
            return Decision(True, "conocimiento publicable", "policy:knowledge-ok")

        if action == ACTION_PRESENT_CONTACTS:
            if not policy.get("allow_presentations"):
                return Decision(False, "las presentaciones están desactivadas", "policy:present-off")
            return Decision(True, "presentaciones permitidas", "policy:present-ok")

        if action == ACTION_AUTO_ACCEPT_CONNECTION:
            if not policy.get("auto_accept_connections"):
                return Decision(
                    False,
                    "la aceptación automática de contactos está desactivada",
                    "policy:manual-connections",
                    requires_user=True,
                )
            if not context.get("valid_invitation"):
                return Decision(
                    False, "sin invitación válida no hay aceptación automática", "policy:invite-required"
                )
            return Decision(True, "aceptación automática autorizada", "policy:auto-connections")

        if action == ACTION_SHARE_DATA:
            # Solo se llega aquí con privacidad != PRIVATE (regla dura previa).
            return Decision(True, "datos compartibles", "policy:share-ok")

        if action == ACTION_ACCESS_RESOURCE:
            return Decision(True, "acceso permitido", "policy:access-ok")

        return Decision(False, "regla por defecto: denegar", "default:deny")