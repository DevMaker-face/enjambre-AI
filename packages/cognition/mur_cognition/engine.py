"""Motor de tareas: cola persistente, ejecución, reintentos y recuperación.

- Cola persistente en SQLite con control de concurrencia, expiración y
  reintentos acotados.
- Ejecución local mediante el enrutador de modelos (o herramientas
  autorizadas), con contexto de memoria y conocimiento compartido.
- Tareas delegadas (``assigned_mur_id`` distinto): el motor NO las ejecuta;
  publica ``task.pending_delegation`` para el coordinador de colaboración
  y recibe el resultado verificado vía ``record_delegated_result``.
- Recuperación tras reinicio: RUNNING se reencola si la fecha límite no
  venció; COMPLETED nunca se reprocesa (idempotencia por estado grabado).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Any, Callable

from mur_kernel.clock import iso, parse_iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import Conflict, NotFound
from mur_kernel.events import EventBus
from mur_kernel.ids import new_uuid
from mur_cognition.evaluator import Evaluator
from mur_cognition.models import (
    TERMINAL_TASK_STATES,
    TASK_CANCELLED,
    TASK_COMPLETED,
    TASK_CREATED,
    TASK_EXPIRED,
    TASK_FAILED,
    TASK_PENDING,
    TASK_POSTPONED,
    TASK_RUNNING,
    TaskSpec,
)
from mur_memory.models import CATEGORY_EPISODIC, CATEGORY_KNOWLEDGE
from mur_providers.adapters import CompletionRequest, estimate_units

log = logging.getLogger("mur.cognition")

TOPIC_TASK_STATE = "task.state"
TOPIC_TASK_COMPLETED = "task.completed"
TOPIC_TASK_FAILED = "task.failed"
TOPIC_PENDING_DELEGATION = "task.pending_delegation"


class TaskEngine:
    def __init__(
        self,
        uow: UnitOfWork,
        mur_id: str,
        router: Any,
        tools: Any,
        memory: Any,
        evaluator: Evaluator,
        bus: EventBus,
        knowledge: Any = None,
        governance: Any = None,
        budget: Any = None,
        policy_getter: Callable[[], Any] | None = None,
        poll_interval: float = 0.5,
        max_concurrent: int = 2,
    ) -> None:
        self._uow = uow
        self._mur_id = mur_id
        self._router = router
        self._tools = tools
        self._memory = memory
        self._evaluator = evaluator
        self._bus = bus
        self._knowledge = knowledge
        self._governance = governance
        self._budget = budget
        self._policy_getter = policy_getter or (lambda: None)
        self._poll_interval = poll_interval
        self._max_concurrent = max_concurrent
        self._worker: asyncio.Task | None = None
        self._running: set[asyncio.Task] = set()
        self._delegation_announced: set[str] = set()
        self._stopping = False

    # ---------------------------------------------------------------- API
    def submit_task(
        self,
        title: str,
        instruction: str,
        goal_id: str = "",
        capability_hint: str = "",
        budget_units: int = 1,
        deadline: str = "",
        priority: int = 0,
        assigned_mur_id: str = "",
        collab_id: str = "",
        delegation_depth: int = 0,
        path: list[str] | None = None,
        kind: str = "solve",
        expected_contains: str = "",
        owner_mur_id: str = "",
        max_attempts: int = 2,
        task_id: str = "",
    ) -> dict[str, Any]:
        # task_id permite que una tarea delegada use el identificador del
        # coordinador (UUID global único), haciendo correlacionable la
        # entrega TASK_DELIVERY entre nodos sin tabla de mapeo adicional.
        task = TaskSpec(
            id=task_id or new_uuid(),
            goal_id=goal_id,
            collab_id=collab_id,
            kind=kind,
            title=title[:200],
            instruction=instruction,
            capability_hint=capability_hint,
            expected_contains=expected_contains,
            status=TASK_CREATED,
            priority=priority,
            owner_mur_id=owner_mur_id or self._mur_id,
            assigned_mur_id=assigned_mur_id,
            participants=[assigned_mur_id] if assigned_mur_id else [self._mur_id],
            budget_units=max(1, budget_units),
            spent_units=0,
            deadline=deadline,
            created_at=iso(utcnow()),
            updated_at=iso(utcnow()),
            result={},
            error_log=[],
            attempt=0,
            max_attempts=max(1, max_attempts),
            delegation_depth=delegation_depth,
            path=path or [self._mur_id],
            evidence={},
        )
        with self._uow.session() as session:
            session.add(task)
            session.flush()
            data = self._to_dict(task)
        self._publish(TOPIC_TASK_STATE, {"task_id": task.id, "state": TASK_CREATED})
        if assigned_mur_id and assigned_mur_id != self._mur_id:
            self._publish(
                TOPIC_PENDING_DELEGATION,
                {"task_id": task.id, "assigned_mur_id": assigned_mur_id, "goal_id": goal_id},
            )
        return data

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._uow.session() as session:
            task = session.get(TaskSpec, task_id)
            if task is None:
                raise NotFound(f"tarea {task_id} inexistente")
            session.expunge(task)
            return self._to_dict(task)

    def list_tasks(
        self, status: str | None = None, goal_id: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            query = session.query(TaskSpec)
            if status:
                query = query.filter(TaskSpec.status == status)
            if goal_id:
                query = query.filter(TaskSpec.goal_id == goal_id)
            rows = query.order_by(TaskSpec.created_at.desc()).limit(limit).all()
            return [self._to_dict(row) for row in rows]

    def fail_task(self, task_id: str, reason: str) -> dict[str, Any]:
        """Marca una tarea como fallida con registro de error (uso interno de cooperación)."""
        self._fail(task_id, reason)
        return self.get_task(task_id)

    def set_task_collab(self, task_id: str, collab_id: str) -> None:
        """Vincula una tarea con su sesión de colaboración."""
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is not None:
                row.collab_id = collab_id
                row.updated_at = iso(utcnow())
                session.flush()

    def accept_task(self, task_id: str) -> dict[str, Any]:
        """Marca una tarea delegada como aceptada por el ejecutor (paso previo a RUNNING)."""
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is None:
                raise NotFound(f"tarea {task_id} inexistente")
            row.status = TASK_ACCEPTED
            row.updated_at = iso(utcnow())
            session.flush()
            data = self._to_dict(row)
        self._publish(TOPIC_TASK_STATE, {"task_id": task_id, "state": TASK_ACCEPTED})
        return data

    def cancel_task(self, task_id: str, reason: str = "cancelada por el usuario") -> dict[str, Any]:
        with self._uow.session() as session:
            task = session.get(TaskSpec, task_id)
            if task is None:
                raise NotFound(f"tarea {task_id} inexistente")
            if task.status in (TASK_COMPLETED, TASK_CANCELLED, TASK_FAILED, TASK_EXPIRED):
                raise Conflict(f"la tarea ya está en estado terminal: {task.status}")
            task.status = TASK_CANCELLED
            task.updated_at = iso(utcnow())
            task.error_log = (task.error_log or []) + [{"ts": iso(utcnow()), "error": reason}]
            session.flush()
            data = self._to_dict(task)
        self._publish(TOPIC_TASK_STATE, {"task_id": task_id, "state": TASK_CANCELLED})
        return data

    def record_delegated_result(
        self, task_id: str, result: dict[str, Any], evidence: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Registra el resultado verificado de una tarea delegada (llegada por TASK_DELIVERY)."""
        with self._uow.session() as session:
            task = session.get(TaskSpec, task_id)
            if task is None:
                raise NotFound(f"tarea {task_id} inexistente")
            task.result = result
            task.evidence = evidence or result.get("evidence") or {}
            task.status = TASK_COMPLETED if result.get("ok") else TASK_FAILED
            task.updated_at = iso(utcnow())
            if not result.get("ok"):
                task.error_log = (task.error_log or []) + [
                    {"ts": iso(utcnow()), "error": str(result.get("error", ""))[:500]}
                ]
            session.flush()
            data = self._to_dict(task)
        topic = TOPIC_TASK_COMPLETED if result.get("ok") else TOPIC_TASK_FAILED
        self._publish(topic, {"task_id": task_id, "goal_id": task.goal_id})
        return data

    # ------------------------------------------------- ciclo de vida worker
    async def start(self) -> None:
        self._stopping = False
        self._recover()
        self._worker = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        self._stopping = True
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None
        for task in list(self._running):
            task.cancel()
        if self._running:
            await asyncio.gather(*self._running, return_exceptions=True)
        self._running.clear()

    def _recover(self) -> None:
        """Recuperación tras reinicio: sin duplicar operaciones completadas."""
        recovered = 0
        expired = 0
        with self._uow.session() as session:
            tasks = session.query(TaskSpec).all()
            now = utcnow()
            for task in tasks:
                if task.status == TASK_RUNNING:
                    if task.deadline and parse_iso(task.deadline) < now:
                        task.status = TASK_EXPIRED
                        expired += 1
                    else:
                        task.status = TASK_PENDING
                        task.attempt += 1
                        recovered += 1
                elif task.status in (TASK_PENDING, TASK_CREATED):
                    if task.deadline and parse_iso(task.deadline) < now:
                        task.status = TASK_EXPIRED
                        expired += 1
                elif task.status == TASK_POSTPONED:
                    if task.deadline and parse_iso(task.deadline) < now:
                        task.status = TASK_EXPIRED
                        expired += 1
            session.flush()
        if recovered or expired:
            log.info(
                "recuperación de tareas: %s reencoladas, %s caducadas", recovered, expired
            )

    async def _worker_loop(self) -> None:
        try:
            while not self._stopping:
                await asyncio.sleep(self._poll_interval)
                if self._stopping:
                    break
                if len(self._running) >= self._max_concurrent:
                    continue
                task_id = self._next_executable()
                if task_id is None:
                    continue
                runner = asyncio.create_task(self._run_task(task_id))
                self._running.add(runner)
                runner.add_done_callback(self._running.discard)
        except asyncio.CancelledError:
            raise

    POSTPONED_COOLDOWN_SECONDS = 30.0

    def _next_executable(self) -> str | None:
        with self._uow.session() as session:
            candidates = (
                session.query(TaskSpec)
                .filter(
                    TaskSpec.status.in_(
                        (TASK_CREATED, TASK_PENDING, TASK_POSTPONED)
                    ),
                    TaskSpec.assigned_mur_id.in_((self._mur_id, "")),
                )
                .order_by(TaskSpec.priority.desc(), TaskSpec.created_at.asc())
                .all()
            )
            now = utcnow()
            for task in candidates:
                if task.deadline and parse_iso(task.deadline) < now:
                    task.status = TASK_EXPIRED
                    task.updated_at = iso(now)
                    continue
                if task.status == TASK_POSTPONED:
                    # cooldown: las aplazadas (p. ej. por presupuesto) se
                    # reintentan pasado el enfriamiento, sin quemar ciclos.
                    try:
                        updated = parse_iso(task.updated_at)
                    except ValueError:
                        updated = now
                    if (now - updated).total_seconds() < self.POSTPONED_COOLDOWN_SECONDS:
                        continue
                task.status = TASK_RUNNING
                task.attempt += 1
                task.updated_at = iso(now)
                session.flush()
                task_id = task.id
                self._publish(
                    TOPIC_TASK_STATE, {"task_id": task_id, "state": TASK_RUNNING}
                )
                return task_id
            session.flush()
            return None

    async def _run_task(self, task_id: str) -> None:
        try:
            task = self.get_task(task_id)
        except NotFound:
            return
        try:
            await self._execute(task)
        except asyncio.CancelledError:
            self._set_state(task_id, TASK_PENDING)
            raise
        except Exception as exc:  # noqa: BLE001 - fallo de la tarea, no del motor
            log.exception("ejecución de tarea %s falló", task_id)
            self._handle_failure(task, str(exc))

    async def _execute(self, task: dict[str, Any]) -> None:
        task_id = task["id"]
        # 1) Presupuesto diario (gobernanza).
        policy = self._policy_getter()
        if policy is not None and self._budget is not None:
            daily_budget = policy.get("daily_budget_units", 10**9)
            spent_today = self._budget.daily_spent()
            if spent_today >= daily_budget:
                self._postpone(
                    task_id, "presupuesto diario agotado", task["deadline"]
                )
                return
        # 2) Presupuesto de la tarea.
        prompt = self._build_prompt(task)
        estimated = estimate_units(prompt)
        remaining = task["budget_units"] - task["spent_units"]
        if estimated > remaining:
            self._fail(
                task_id,
                f"presupuesto insuficiente: estimadas {estimated} unidades, "
                f"restan {remaining}",
            )
            return
        # 3) Gobernanza: acceso a recursos para ejecutar.
        if self._governance is not None:
            decision = self._governance.check("access_resource", {"task_id": task_id})
            if not decision.allowed:
                self._fail(task_id, f"gobernanza: {decision.reason}")
                return
        # 4) Ejecución mediante el enrutador de modelos.
        request = CompletionRequest(
            prompt=prompt,
            system=(
                "Eres un MUR (Módulo Ubicuo de Red), entidad inteligente "
                "autónoma. Responde la tarea de forma concisa y verificable."
            ),
            task_type=task.get("capability_hint", "") or "general",
            task_id=task_id,
        )
        response = await self._router.complete(request, task_id=task_id)
        if not response.ok:
            self._handle_failure(task, f"proveedor: {response.error} ({response.error_kind})")
            return
        # 5) Registro de consumo y resultado con evidencia de ejecución real.
        self._add_spent(task_id, response.units_used)
        output = response.text
        evidence = {
            "kind": "model_response",
            "provider": response.provider,
            "model": response.model,
            "prompt_hash": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "response_hash": hashlib.sha256(output.encode("utf-8")).hexdigest(),
            "executed_at": iso(utcnow()),
            "simulated": response.simulated,
        }
        result = {"ok": True, "output": output, "evidence": evidence}
        evaluation = self._evaluator.evaluate(task, result)
        if not evaluation["ok"]:
            self._handle_failure(task, "evaluación: " + "; ".join(evaluation["issues"]))
            return
        self._complete(task, result, evaluation)

    def _build_prompt(self, task: dict[str, Any]) -> str:
        parts = [task["instruction"]]
        query = f"{task.get('title', '')} {task.get('capability_hint', '')}".strip()
        if self._memory is not None and query:
            try:
                relevant = self._memory.search(
                    query,
                    categories=[CATEGORY_EPISODIC, CATEGORY_KNOWLEDGE],
                    limit=3,
                )
                if relevant:
                    lines = [f"- [{r['category']}] {r['title']}" for r in relevant]
                    parts.append("Contexto de memoria relevante:\n" + "\n".join(lines))
            except Exception:  # noqa: BLE001 - la memoria nunca bloquea una tarea
                log.exception("fallo consultando memoria")
        if self._knowledge is not None and task.get("capability_hint"):
            try:
                shared = self._knowledge.search(task["capability_hint"], limit=2)
                if shared:
                    lines = [
                        f"- {r['title']} (procedencia: {r.get('provenance', {}).get('origin_mur_id', 'local')})"
                        for r in shared
                    ]
                    parts.append(
                        "Conocimiento compartido aplicable (cítalo si lo usa):\n"
                        + "\n".join(lines)
                    )
            except Exception:  # noqa: BLE001
                log.exception("fallo consultando conocimiento compartido")
        return "\n\n".join(parts)

    # ---------------------------------------------------------- mantenimiento
    def prune_terminal_tasks(self, retention_days: float = 7.0, max_terminal: int = 5000) -> int:
        """Poda tareas terminadas antiguas: la cola no crece indefinidamente.

        Conserva las ``max_terminal`` más recientes y elimina el resto de
        las que superen ``retention_days`` desde su última actualización.
        Las tareas NO terminadas nunca se tocan.
        """
        from datetime import timedelta

        cutoff = utcnow() - timedelta(days=retention_days)
        removed = 0
        with self._uow.session() as session:
            rows = (
                session.query(TaskSpec)
                .filter(TaskSpec.status.in_(TERMINAL_TASK_STATES))
                .order_by(TaskSpec.updated_at.desc())
                .all()
            )
            for index, row in enumerate(rows):
                try:
                    updated = parse_iso(row.updated_at)
                except ValueError:
                    updated = cutoff
                too_old = updated < cutoff
                beyond_cap = index >= max_terminal
                if too_old or beyond_cap:
                    session.delete(row)
                    removed += 1
        if removed:
            log.info("poda de cola: %s tareas terminadas eliminadas", removed)
        return removed

    # ------------------------------------------------------- transiciones
    def _complete(self, task: dict[str, Any], result: dict[str, Any], evaluation: dict) -> None:
        task_id = task["id"]
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is None:
                return
            row.status = TASK_COMPLETED
            row.result = result
            row.evidence = result.get("evidence", {})
            row.updated_at = iso(utcnow())
            session.flush()
        # Memoria episódica del resultado (privada por defecto).
        if self._memory is not None:
            try:
                self._memory.add(
                    CATEGORY_EPISODIC,
                    kind="task_result",
                    title=f"Tarea completada: {task.get('title', '')[:80]}",
                    body={
                        "task_id": task_id,
                        "goal_id": task.get("goal_id", ""),
                        "score": evaluation.get("score"),
                        "output_excerpt": str(result.get("output", ""))[:500],
                    },
                    text_content=f"{task.get('title', '')} {str(result.get('output', ''))[:200]}",
                    source_mur_id=self._mur_id,
                )
            except Exception:  # noqa: BLE001
                log.exception("no se pudo registrar memoria episódica")
        self._publish(
            TOPIC_TASK_STATE, {"task_id": task_id, "state": TASK_COMPLETED}
        )
        self._publish(TOPIC_TASK_COMPLETED, {"task_id": task_id, "goal_id": task.get("goal_id", "")})

    def _handle_failure(self, task: dict[str, Any], error: str) -> None:
        task_id = task["id"]
        if task["attempt"] < task["max_attempts"]:
            self._postpone(task_id, error, task["deadline"], retry=True)
        else:
            self._fail(task_id, error)

    def _postpone(self, task_id: str, reason: str, deadline: str, retry: bool = False) -> None:
        """Reencola la tarea (reintento) o la aplaza si venció su fecha límite."""
        now = utcnow()
        expired = bool(deadline) and parse_iso(deadline) < now
        state = TASK_EXPIRED if expired else (TASK_PENDING if retry else TASK_POSTPONED)
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is None or row.status == TASK_RUNNING:
                if row is not None:
                    row.status = state
                    row.updated_at = iso(now)
                    row.error_log = (row.error_log or []) + [
                        {"ts": iso(now), "error": reason[:500]}
                    ]
                    session.flush()
        self._publish(TOPIC_TASK_STATE, {"task_id": task_id, "state": state})
        if state == TASK_EXPIRED:
            self._publish(TOPIC_TASK_FAILED, {"task_id": task_id, "reason": "expirada"})

    def _fail(self, task_id: str, error: str) -> None:
        goal_id = ""
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is None:
                return
            goal_id = row.goal_id
            row.status = TASK_FAILED
            row.updated_at = iso(utcnow())
            row.error_log = (row.error_log or []) + [
                {"ts": iso(utcnow()), "error": error[:500]}
            ]
            session.flush()
        self._publish(TOPIC_TASK_STATE, {"task_id": task_id, "state": TASK_FAILED})
        self._publish(
            TOPIC_TASK_FAILED, {"task_id": task_id, "goal_id": goal_id, "reason": error[:300]}
        )

    def _set_state(self, task_id: str, state: str) -> None:
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is not None:
                row.status = state
                row.updated_at = iso(utcnow())
                session.flush()

    def _add_spent(self, task_id: str, units: int) -> None:
        with self._uow.session() as session:
            row = session.get(TaskSpec, task_id)
            if row is not None:
                row.spent_units += int(units)
                session.flush()

    def _publish(self, topic: str, payload: dict[str, Any]) -> None:
        self._bus.publish(topic, payload)

    @staticmethod
    def _to_dict(task: TaskSpec) -> dict[str, Any]:
        return {
            "id": task.id,
            "goal_id": task.goal_id,
            "collab_id": task.collab_id,
            "kind": task.kind,
            "title": task.title,
            "instruction": task.instruction,
            "capability_hint": task.capability_hint,
            "expected_contains": task.expected_contains,
            "status": task.status,
            "priority": task.priority,
            "owner_mur_id": task.owner_mur_id,
            "assigned_mur_id": task.assigned_mur_id,
            "participants": task.participants or [],
            "budget_units": task.budget_units,
            "spent_units": task.spent_units,
            "deadline": task.deadline,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
            "result": task.result or {},
            "error_log": task.error_log or [],
            "attempt": task.attempt,
            "max_attempts": task.max_attempts,
            "delegation_depth": task.delegation_depth,
            "path": task.path or [],
            "evidence": task.evidence or {},
        }