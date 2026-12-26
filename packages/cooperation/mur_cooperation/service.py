"""Cooperación multiagente: negociación, delegación, verificación e integración.

Flujo (sección 14):

1. El coordinador identifica una tarea que no resuelve eficientemente solo
   y busca MURs conectados con la capacidad adecuada.
2. Envía ``COLLAB_REQUEST`` con presupuesto, fecha límite, profundidad y
   ruta (prevención de ciclos).
3. El receptor evalúa capacidad, recursos, permisos, tiempo y presupuesto;
   acepta, rechaza o aplaza (``COLLAB_RESPONSE``).
4. Si acepta, ejecuta la tarea con SUS propios recursos (motor local).
5. Devuelve ``TASK_DELIVERY`` con resultado y evidencia de ejecución real.
6. El coordinador verifica (evaluador) e integra; registra todo.

Restricciones del MVP: profundidad de delegación configurable, presupuesto
y tiempo por tarea, cancelación y prevención de ciclos. No existe un tope
rígido de cantidad de participantes ni de profundidad de delegación: el
operador los establece a través de la política de gobernanza.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from mur_kernel.canonical import canonical_json
from mur_kernel.clock import iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import Conflict, PeerBlocked
from mur_kernel.ids import new_uuid
from mur_kernel.events import EventBus
from mur_kernel.protocols import EventSink, LocalIdentity
from mur_cognition.engine import (
    TOPIC_PENDING_DELEGATION,
    TOPIC_TASK_COMPLETED,
    TOPIC_TASK_FAILED,
    TaskEngine,
)
from mur_cognition.evaluator import Evaluator
from mur_cognition.models import KIND_VALIDATE
from mur_cooperation.models import (
    COLLAB_ACTIVE,
    COLLAB_CANCELLED,
    COLLAB_COMPLETED,
    COLLAB_FAILED,
    ROLE_COORDINATOR,
    ROLE_EXECUTOR,
    CollabSession,
)
from mur_providers.adapters import estimate_units
from mur_social.models import STATE_BLOCKED, STATE_CONNECTED
from mur_transport.messages import (
    CollabRequestPayload,
    CollabResponsePayload,
    MessageType,
    TaskCancelPayload,
    TaskDeliveryPayload,
    TaskResult as TaskResultModel,
)
from mur_notifications import NotificationService
from mur_transport.transport import DeliveryFailed, MurTransport

log = logging.getLogger("mur.cooperation")




class CooperationService:
    def __init__(
        self,
        uow: UnitOfWork,
        local: LocalIdentity,
        transport: MurTransport,
        social: Any,
        governance: Any,
        engine: TaskEngine,
        evaluator: Evaluator,
        bus: EventBus,
        obs: EventSink | None = None,
        memory: Any = None,
        budget: Any = None,
        get_local_capabilities: Callable[[], list[str]] | None = None,
        notification_service: Any = None,
    ) -> None:
        self._uow = uow
        self._local = local
        self._transport = transport
        self._social = social
        self._governance = governance
        self._engine = engine
        self._evaluator = evaluator
        self._bus = bus
        self._obs = obs
        self._memory = memory
        self._budget = budget
        self._notification_service = notification_service
        self._get_local_capabilities = get_local_capabilities or (lambda: [])
        self._loop: asyncio.AbstractEventLoop | None = None

        bus.subscribe(TOPIC_PENDING_DELEGATION, self._on_pending_delegation)
        bus.subscribe(TOPIC_TASK_COMPLETED, self._on_task_terminal)
        bus.subscribe(TOPIC_TASK_FAILED, self._on_task_terminal)

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Vincula el loop del nodo para despachar trabajo desde hilos síncronos."""
        self._loop = loop

    def _spawn(self, coro: Any) -> None:
        """Ejecuta una coroutine en el loop del nodo, desde cualquier contexto.

        - Si ya estamos en el loop del nodo: create_task directo.
        - Si estamos en otro hilo sin loop: call_soon_threadsafe al loop.
        - Sin loop vinculado (pruebas síncronas): asyncio.run de reserva.
        """
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is not None and (self._loop is None or running is self._loop):
            running.create_task(coro)
            return
        if self._loop is not None:
            self._loop.call_soon_threadsafe(lambda: self._loop.create_task(coro))
            return
        asyncio.run(coro)

    # -------------------------------------------------- handlers de red
    async def handle_collab_request(self, envelope: Any, conn: Any) -> None:
        """Lado ejecutor: evalúa y responde una solicitud de colaboración."""
        payload = envelope.payload
        peer_mur_id = envelope.from_
        collab_id = payload.get("collab_id", "")
        task_id = payload.get("task_id", "")
        try:
            decision, reason = self._evaluate_request(envelope, payload)
        except PeerBlocked as exc:
            decision, reason = "reject", str(exc)
        if decision == "accept":
            await self._transport.send(
                peer_mur_id,
                MessageType.COLLAB_RESPONSE,
                CollabResponsePayload(decision="accept", collab_id=collab_id, task_id=task_id),
            )
            self._record_collab(
                collab_id=collab_id,
                goal_id=payload.get("goal_id", ""),
                origin_mur_id=payload.get("origin_mur_id", "") or peer_mur_id,
                coordinator_mur_id=peer_mur_id,
                local_role=ROLE_EXECUTOR,
                participants=[peer_mur_id, self._local.mur_id],
                depth=int(payload.get("depth", 0)),
            )
            try:
                # La tarea local usa el identificador del coordinador para
                # que la entrega TASK_DELIVERY sea correlacionable.
                self._engine.submit_task(
                    title=payload.get("title", "")[:200],
                    instruction=payload.get("instruction", ""),
                    goal_id=payload.get("goal_id", ""),
                    capability_hint=payload.get("capability_hint", ""),
                    budget_units=int(payload.get("budget_units", 1)),
                    deadline=payload.get("deadline", ""),
                    assigned_mur_id=self._local.mur_id,
                    collab_id=collab_id,
                    delegation_depth=int(payload.get("depth", 0)) + 1,
                    path=list(payload.get("path", [])) + [self._local.mur_id],
                    kind=payload.get("kind", "solve"),
                    expected_contains="",
                    owner_mur_id=payload.get("origin_mur_id", "") or peer_mur_id,
                    task_id=task_id,
                )
            except Conflict:
                # Solicitud duplicada: la tarea ya existe localmente.
                log.info("tarea %s ya existente en el ejecutor; omitiendo", task_id)
            except Exception:  # noqa: BLE001 - colisión de ID u otro error de DB
                log.exception("no se pudo registrar la tarea delegada %s", task_id)
            self._emit("collab.accepted", peer=peer_mur_id, collab_id=collab_id, task_id=task_id)
        else:
            state = "postpone" if decision == "postpone" else "reject"
            await self._transport.send(
                peer_mur_id,
                MessageType.COLLAB_RESPONSE,
                CollabResponsePayload(
                    decision=state, collab_id=collab_id, task_id=task_id, reason=reason
                ),
            )
            self._emit(
                f"collab.{state}", peer=peer_mur_id, collab_id=collab_id, reason=reason
            )

    def _evaluate_request(self, envelope: Any, payload: dict) -> tuple[str, str]:
        """Evalúa capacidad, recursos, permisos, tiempo, presupuesto y ciclos."""
        peer_mur_id = envelope.from_
        policy = self._governance.policy()

        # Bloqueos: prevalecen sobre todo.
        relationship = self._social.get(peer_mur_id)
        if relationship and relationship.state == STATE_BLOCKED:
            raise PeerBlocked(f"{peer_mur_id} está bloqueado")
        # Autorización: solo un par con relación CONNECTED puede delegar
        # tareas en este MUR (un desconocido o un pretendiente pendiente
        # no está autorizado aunque la auto-aceptación esté activada).
        if relationship is None or relationship.state != STATE_CONNECTED:
            state = relationship.state if relationship else "SIN_RELACION"
            return (
                "reject",
                f"el emisor {peer_mur_id} no está autorizado: relación {state}, se requiere CONNECTED",
            )

        # Ciclos y profundidad (según política del MUR).
        path = list(payload.get("path", []))
        if self._local.mur_id in path:
            return "reject", "ciclo de delegación detectado"
        depth = int(payload.get("depth", 0)) + 1
        max_depth = int(policy.get("max_delegation_depth", 1))
        if depth > max_depth:
            return "reject", f"profundidad {depth} supera el máximo {max_depth}"

        # Participantes (según política del MUR).
        participants = list(payload.get("participants", [])) or [
            payload.get("origin_mur_id", ""),
            peer_mur_id,
        ]
        if self._local.mur_id not in participants:
            participants = participants + [self._local.mur_id]
        max_participants = int(policy.get("max_collab_participants", 3))
        if len(set(participants)) > max_participants:
            return "reject", "la colaboración superaría el máximo de participantes"

        # Capacidad requerida.
        capability_hint = payload.get("capability_hint", "")
        if policy.get("require_capability_match", True) and capability_hint:
            local_caps = self._get_local_capabilities()
            if capability_hint not in local_caps:
                return "reject", f"capacidad no disponible localmente: {capability_hint}"

        # Presupuesto de la tarea y diario.
        budget_units = int(payload.get("budget_units", 1))
        if budget_units > int(policy.get("task_budget_units", 50)):
            return "reject", "presupuesto solicitado supera el máximo por tarea"
        if self._budget is not None:
            daily_remaining = self._budget.remaining_daily(
                int(policy.get("daily_budget_units", 500))
            )
            if daily_remaining < budget_units:
                return "postpone", "presupuesto diario insuficiente; reintente más tarde"

        # Tiempo: la fecha límite no debe haber vencido.
        deadline = payload.get("deadline", "")
        if deadline:
            from mur_kernel.clock import parse_iso

            if parse_iso(deadline) < utcnow():
                return "reject", "la fecha límite ya venció"

        # Permisos: aceptación automática según política; si no, requiere
        # decisión del usuario (en el MVP se aplaza con motivo explícito).
        decision = self._governance.check(
            "accept_task", {"peer_blocked": False, "collab_id": payload.get("collab_id", "")}
        )
        if decision.requires_user:
            return (
                "postpone",
                "requiere decisión explícita del usuario (active auto_accept_collabs para automatizar)",
            )
        if not decision.allowed:
            return "reject", decision.reason
        return "accept", ""

    async def handle_collab_response(self, envelope: Any, conn: Any) -> None:
        """Lado coordinador: respuesta a una solicitud enviada."""
        payload = envelope.payload
        decision = payload.get("decision", "")
        task_id = payload.get("task_id", "")
        reason = payload.get("reason", "")
        if decision == "accept":
            try:
                self._engine.accept_task(task_id)
            except Exception:  # noqa: BLE001 - tarea ya terminal
                log.debug("accept_task sobre tarea en estado inesperado: %s", task_id)
            self._emit("collab.peer_accepted", peer=envelope.from_, task_id=task_id)
            # Notificar al coordinador que su solicitud de colaboración fue aceptada
            if self._notification_service is not None:
                try:
                    self._notification_service.create_notification(
                        category="collab_accepted",
                        title="Colaboración aceptada",
                        body=f"{envelope.from_} aceptó colaborar en la tarea",
                        source_mur_id=envelope.from_,
                        source_type="collaboration",
                        source_id=task_id,
                        priority="normal",
                        audible=False,
                    )
                except Exception:  # noqa: BLE001 - no bloquear la colaboración por notificación
                    log.exception("no se pudo crear notificación de colaboración aceptada")
        elif decision == "postpone":
            self._engine.fail_task(task_id, f"aplazado por el par: {reason}")
            self._emit("collab.peer_postponed", peer=envelope.from_, task_id=task_id, reason=reason)
        else:
            self._engine.fail_task(task_id, f"rechazado por el par: {reason}")
            self._emit("collab.peer_rejected", peer=envelope.from_, task_id=task_id, reason=reason)

    async def handle_task_delivery(self, envelope: Any, conn: Any) -> None:
        """Lado coordinador: recibe, verifica e integra un resultado delegado."""
        payload = envelope.payload
        task_id = payload.get("task_id", "")
        try:
            task = self._engine.get_task(task_id)
        except Exception:  # noqa: BLE001
            self._emit("collab.delivery_unknown_task", peer=envelope.from_, task_id=task_id)
            return
        delivery = {
            "collab_id": payload.get("collab_id", ""),
            "task_id": task_id,
            "origin_mur_id": payload.get("origin_mur_id", ""),
            "result": payload.get("result", {}),
        }
        verification = self._evaluator.verify_delegation(delivery, task, self._local.mur_id)
        if verification["ok"]:
            self._engine.record_delegated_result(
                task_id,
                verification["result"],
                evidence=verification["result"].get("evidence") or {},
            )
            self._emit(
                "collab.delivery_verified", peer=envelope.from_, task_id=task_id
            )
            # Notificar al coordinador que la tarea delegada se completó y verificó
            if self._notification_service is not None:
                try:
                    self._notification_service.create_notification(
                        category="collab_completed",
                        title="Tarea delegada completada",
                        body=f"{envelope.from_} completó y verificó la tarea",
                        source_mur_id=envelope.from_,
                        source_type="collaboration",
                        source_id=task_id,
                        priority="normal",
                        audible=False,
                    )
                except Exception:  # noqa: BLE001
                    log.exception("no se pudo crear notificación de entrega verificada")
        else:
            self._engine.fail_task(
                task_id, "verificación de entrega fallida: " + "; ".join(verification["issues"])
            )
            if self._obs:
                self._obs.incident(
                    "protocol",
                    "warning",
                    {
                        "stage": "delivery_verification",
                        "peer": envelope.from_,
                        "task_id": task_id,
                        "issues": verification["issues"],
                    },
                )
            self._emit("collab.delivery_rejected", peer=envelope.from_, task_id=task_id)

    async def handle_task_cancel(self, envelope: Any, conn: Any) -> None:
        payload = envelope.payload
        collab_id = payload.get("collab_id", "")
        task_id = payload.get("task_id", "")
        reason = payload.get("reason", "cancelada por el coordinador")
        terminal = ("COMPLETED", "FAILED", "CANCELLED", "EXPIRED")
        if task_id:
            try:
                self._engine.cancel_task(task_id, reason)
            except Conflict:
                pass  # ya terminal
        else:
            # Cancelación de la colaboración completa.
            for task in self._engine.list_tasks():
                if task.get("collab_id") == collab_id and task.get("status") not in terminal:
                    try:
                        self._engine.cancel_task(task["id"], reason)
                    except Conflict:
                        pass
        self._update_collab_status(collab_id, COLLAB_CANCELLED)

    # --------------------------------------------- delegación (coordinador)
    def _on_pending_delegation(self, payload: dict[str, Any]) -> None:
        """Se invoca al crearse una tarea asignada a otro MUR."""
        self._spawn(self.request_collaboration(payload.get("task_id", ""), payload.get("assigned_mur_id", "")))

    async def request_collaboration(self, task_id: str, peer_mur_id: str) -> None:
        try:
            task = self._engine.get_task(task_id)
        except Exception:  # noqa: BLE001
            return
        if task.get("status") not in ("CREATED", "PENDING"):
            return
        # Gobernanza: permisos, presupuesto, profundidad, ciclos, bloqueos.
        relationship = self._social.get(peer_mur_id)
        peer_blocked = bool(relationship and relationship.state == STATE_BLOCKED)
        collab = self._get_collab(task.get("collab_id", "")) if task.get("collab_id") else None
        participants = list(collab.participants) if collab else [self._local.mur_id]
        if peer_mur_id not in participants:
            participants = participants + [peer_mur_id]
        decision = self._governance.check(
            "request_collab",
            {
                "delegation_depth": int(task.get("delegation_depth", 0)),
                "participants": len(participants),
                "budget_units": int(task.get("budget_units", 1)),
                "daily_spent_units": self._budget.daily_spent() if self._budget else 0,
                # ciclo: el par ya aparece en la cadena de tratamiento de la tarea
                "cycle_in_path": peer_mur_id in (task.get("path") or []),
                "peer_blocked": peer_blocked,
            },
        )
        if not decision.allowed:
            self._engine.fail_task(task_id, f"gobernanza: {decision.reason}")
            return
        # Capacidad del par (si la política lo exige).
        capability_hint = task.get("capability_hint", "")
        if self._governance.policy().get("require_capability_match", True) and capability_hint:
            peer_caps = self._social.capabilities(peer_mur_id)
            if capability_hint not in peer_caps:
                self._engine.fail_task(
                    task_id,
                    f"el par {peer_mur_id} no anuncia la capacidad {capability_hint}",
                )
                return
        collab_id = task.get("collab_id") or new_uuid()
        self._record_collab(
            collab_id=collab_id,
            goal_id=task.get("goal_id", ""),
            origin_mur_id=task.get("owner_mur_id", self._local.mur_id),
            coordinator_mur_id=self._local.mur_id,
            local_role=ROLE_COORDINATOR,
            participants=participants,
            depth=int(task.get("delegation_depth", 0)),
        )
        self._engine.set_task_collab(task_id, collab_id)
        request_payload = CollabRequestPayload(
            collab_id=collab_id,
            goal_id=task.get("goal_id", ""),
            task_id=task_id,
            title=task.get("title", ""),
            instruction=task.get("instruction", ""),
            capability_hint=capability_hint,
            budget_units=int(task.get("budget_units", 1)),
            deadline=task.get("deadline", ""),
            depth=int(task.get("delegation_depth", 0)),
            path=list(task.get("path") or []),
            origin_mur_id=task.get("owner_mur_id", self._local.mur_id),
            participants=participants,
        )
        try:
            await self._transport.send(
                peer_mur_id,
                MessageType.COLLAB_REQUEST,
                request_payload,
                expect_ack=True,
                ttl_seconds=60,
            )
            self._emit(
                "collab.requested",
                peer=peer_mur_id,
                collab_id=collab_id,
                task_id=task_id,
            )
        except DeliveryFailed as exc:
            self._engine.fail_task(task_id, f"no fue posible contactar al par: {exc}")

    async def cancel_collab(self, collab_id: str, reason: str = "cancelada") -> None:
        collab = self._get_collab(collab_id)
        if collab is None:
            raise Conflict(f"colaboración {collab_id} inexistente")
        for participant in collab.get("participants", []):
            if participant == self._local.mur_id:
                continue
            try:
                await self._transport.send(
                    participant,
                    MessageType.TASK_CANCEL,
                    TaskCancelPayload(collab_id=collab_id, task_id="", reason=reason),
                    expect_ack=False,
                )
            except Exception:  # noqa: BLE001 - cancelación best effort
                pass
        for task in self._engine.list_tasks():
            if task.get("collab_id") == collab_id and task.get("status") not in (
                "COMPLETED",
                "FAILED",
                "CANCELLED",
                "EXPIRED",
            ):
                try:
                    self._engine.cancel_task(task["id"], reason)
                except Conflict:
                    pass
        self._update_collab_status(collab_id, COLLAB_CANCELLED)
        self._emit("collab.cancelled", collab_id=collab_id, reason=reason)

    # ------------------------------------- ejecuciones locales terminales
    def _on_task_terminal(self, payload: dict[str, Any]) -> None:
        """Si la tarea terminal es delegada (yo ejecuto para otro), entregar resultado."""
        import asyncio

        task_id = payload.get("task_id", "")
        try:
            task = self._engine.get_task(task_id)
        except Exception:  # noqa: BLE001
            return
        if not task.get("collab_id"):
            return
        if task.get("owner_mur_id") == self._local.mur_id:
            return  # tarea propia (aunque delegada): la gestiona el coordinador
        collab = self._get_collab(task.get("collab_id", ""))
        coordinator = (collab or {}).get("coordinator_mur_id", "")
        if not coordinator or coordinator == self._local.mur_id:
            return
        result = task.get("result") or {}
        # La evidencia de ejecución real viaja con la entrega: el
        # coordinador la verifica antes de integrar el resultado.
        evidence = result.get("evidence") or task.get("evidence") or None
        delivery = TaskDeliveryPayload(
            collab_id=task.get("collab_id", ""),
            task_id=task_id,
            origin_mur_id=task.get("owner_mur_id", ""),
            result=TaskResultModel(
                ok=bool(result.get("ok")),
                output=str(result.get("output", "")),
                error=str(result.get("error", "")),
                evidence=evidence,
            ),
            duration_ms=0,
        )
        async def _send() -> None:
            try:
                await self._transport.send(
                    coordinator,
                    MessageType.TASK_DELIVERY,
                    delivery,
                    expect_ack=True,
                    ttl_seconds=120,
                )
                self._emit("collab.delivery_sent", peer=coordinator, task_id=task_id)
            except DeliveryFailed as exc:
                self._emit("collab.delivery_failed", peer=coordinator, task_id=task_id)
                log.warning("entrega delegada falló: %s", exc)

        self._spawn(_send())

    # ------------------------------------------------------- registros
    def _record_collab(self, **fields: Any) -> CollabSession:
        with self._uow.session() as session:
            row = session.get(CollabSession, fields["collab_id"])
            if row is None:
                row = CollabSession(
                    id=fields["collab_id"],
                    created_at=iso(utcnow()),
                    updated_at=iso(utcnow()),
                )
                session.add(row)
            row.goal_id = fields.get("goal_id", row.goal_id)
            row.origin_mur_id = fields.get("origin_mur_id", row.origin_mur_id)
            row.coordinator_mur_id = fields.get("coordinator_mur_id", row.coordinator_mur_id)
            row.local_role = fields.get("local_role", row.local_role)
            row.participants = fields.get("participants", row.participants)
            row.depth = fields.get("depth", row.depth)
            row.updated_at = iso(utcnow())
            session.flush()
            session.expunge(row)
            return row

    def _get_collab(self, collab_id: str) -> dict[str, Any] | None:
        if not collab_id:
            return None
        with self._uow.session() as session:
            row = session.get(CollabSession, collab_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "goal_id": row.goal_id,
                "origin_mur_id": row.origin_mur_id,
                "coordinator_mur_id": row.coordinator_mur_id,
                "local_role": row.local_role,
                "status": row.status,
                "participants": row.participants or [],
                "depth": row.depth,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
                "note": row.note,
            }

    def list_collabs(self) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = (
                session.query(CollabSession)
                .order_by(CollabSession.created_at.desc())
                .all()
            )
            return [
                {
                    "id": row.id,
                    "goal_id": row.goal_id,
                    "origin_mur_id": row.origin_mur_id,
                    "coordinator_mur_id": row.coordinator_mur_id,
                    "local_role": row.local_role,
                    "status": row.status,
                    "participants": row.participants or [],
                    "depth": row.depth,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                    "note": row.note,
                }
                for row in rows
            ]

    def _update_collab_status(self, collab_id: str, status: str) -> None:
        if not collab_id:
            return
        with self._uow.session() as session:
            row = session.get(CollabSession, collab_id)
            if row is not None:
                row.status = status
                row.updated_at = iso(utcnow())
                session.flush()

    def _emit(self, kind: str, **detail: Any) -> None:
        if self._obs:
            self._obs.event(kind, **detail)