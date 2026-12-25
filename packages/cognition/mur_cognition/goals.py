"""Servicio de objetivos: interpretación, planificación, integración y cierre.

Ciclo de vida: el usuario formula un objetivo -> el intérprete lo
estructura -> el planificador genera subtareas -> el motor de tareas las
ejecuta (local o delegadas) -> cuando todas alcanzan estado terminal se
integran los resultados y el objetivo se cierra (COMPLETED/FAILED) con
memoria episódica.
"""

from __future__ import annotations

import logging
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import Conflict, NotFound
from mur_kernel.events import EventBus
from mur_kernel.ids import new_uuid
from mur_cognition.engine import (
    TOPIC_TASK_COMPLETED,
    TOPIC_TASK_FAILED,
    TaskEngine,
)
from mur_cognition.interpreter import GoalInterpreter, Planner
from mur_cognition.models import (
    GOAL_CANCELLED,
    GOAL_COMPLETED,
    GOAL_CREATED,
    GOAL_FAILED,
    GOAL_PLANNED,
    GOAL_RUNNING,
    TERMINAL_TASK_STATES,
    Goal,
)
from mur_memory.models import CATEGORY_EPISODIC

log = logging.getLogger("mur.cognition.goals")

TOPIC_GOAL_COMPLETED = "goal.completed"
TOPIC_GOAL_FAILED = "goal.failed"


class GoalService:
    def __init__(
        self,
        uow: UnitOfWork,
        mur_id: str,
        interpreter: GoalInterpreter,
        planner: Planner,
        engine: TaskEngine,
        bus: EventBus,
        memory: Any = None,
    ) -> None:
        self._uow = uow
        self._mur_id = mur_id
        self._interpreter = interpreter
        self._planner = planner
        self._engine = engine
        self._bus = bus
        self._memory = memory
        bus.subscribe(TOPIC_TASK_COMPLETED, self._on_task_terminal)
        bus.subscribe(TOPIC_TASK_FAILED, self._on_task_terminal)

    async def create_goal(
        self, text: str, subtasks: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        draft = await self._interpreter.interpret(text, subtasks)
        specs = self._planner.plan(draft)
        goal = Goal(
            id=new_uuid(),
            text=draft.text,
            status=GOAL_PLANNED,
            created_by="user",
            created_at=iso(utcnow()),
            updated_at=iso(utcnow()),
            result={},
            error="",
        )
        with self._uow.session() as session:
            session.add(goal)
            session.flush()
        task_ids = []
        for spec in specs:
            task = self._engine.submit_task(
                title=spec["title"],
                instruction=spec["instruction"],
                goal_id=goal.id,
                capability_hint=spec["capability_hint"],
                budget_units=spec["budget_units"],
                deadline=spec["deadline"],
                kind=spec["kind"],
                expected_contains=spec["expected_contains"],
                owner_mur_id=self._mur_id,
            )
            task_ids.append(task["id"])
        self._set_goal_state(goal.id, GOAL_RUNNING)
        self._bus.publish("goal.created", {"goal_id": goal.id, "tasks": task_ids})
        return self.get_goal(goal.id)

    def get_goal(self, goal_id: str) -> dict[str, Any]:
        with self._uow.session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None:
                raise NotFound(f"objetivo {goal_id} inexistente")
            session.expunge(goal)
            return self._to_dict(goal)

    def list_goals(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = (
                session.query(Goal).order_by(Goal.created_at.desc()).limit(limit).all()
            )
            return [self._to_dict(row) for row in rows]

    def cancel_goal(self, goal_id: str, reason: str = "cancelado por el usuario") -> dict[str, Any]:
        tasks = self._engine.list_tasks(goal_id=goal_id)
        for task in tasks:
            if task["status"] not in TERMINAL_TASK_STATES:
                try:
                    self._engine.cancel_task(task["id"], reason)
                except Conflict:
                    pass
        with self._uow.session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None:
                raise NotFound(f"objetivo {goal_id} inexistente")
            goal.status = GOAL_CANCELLED
            goal.updated_at = iso(utcnow())
            goal.error = reason[:1000]
            session.flush()
            session.expunge(goal)
            return self._to_dict(goal)

    # ---------------------------------------------------------- integración
    def _on_task_terminal(self, payload: dict[str, Any]) -> None:
        goal_id = payload.get("goal_id", "")
        if not goal_id:
            return
        try:
            self._maybe_integrate(goal_id)
        except Exception:  # noqa: BLE001
            log.exception("integración de objetivo %s falló", goal_id)

    def _maybe_integrate(self, goal_id: str) -> None:
        with self._uow.session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None or goal.status in (
                GOAL_COMPLETED,
                GOAL_FAILED,
                GOAL_CANCELLED,
            ):
                return
        tasks = self._engine.list_tasks(goal_id=goal_id)
        if not tasks:
            return
        if not all(task["status"] in TERMINAL_TASK_STATES for task in tasks):
            return
        failures = [t for t in tasks if t["status"] != "COMPLETED"]
        if failures:
            error = "; ".join(
                f"{t['title']}: {t['status']} ({(t['error_log'] or [{}])[-1].get('error', '')[:120]})"
                for t in failures
            )
            self._close_goal(goal_id, GOAL_FAILED, result={}, error=error[:1000])
            self._bus.publish(TOPIC_GOAL_FAILED, {"goal_id": goal_id, "error": error[:300]})
            return
        integrated = self._integrate_outputs(tasks)
        result = {
            "integrated": integrated,
            "subtasks": [
                {
                    "task_id": t["id"],
                    "title": t["title"],
                    "status": t["status"],
                    "assigned_mur_id": t["assigned_mur_id"],
                    "output_excerpt": str(t["result"].get("output", ""))[:300],
                    "evidence_kind": (t["evidence"] or {}).get("kind", ""),
                }
                for t in tasks
            ],
        }
        self._close_goal(goal_id, GOAL_COMPLETED, result=result, error="")
        if self._memory is not None:
            try:
                self._memory.add(
                    CATEGORY_EPISODIC,
                    kind="goal_result",
                    title=f"Objetivo completado: {self.get_goal(goal_id)['text'][:80]}",
                    body={"goal_id": goal_id, "subtasks": len(tasks)},
                    text_content=self.get_goal(goal_id)["text"],
                    source_mur_id=self._mur_id,
                )
            except Exception:  # noqa: BLE001
                log.exception("no se pudo registrar memoria del objetivo")
        self._bus.publish(TOPIC_GOAL_COMPLETED, {"goal_id": goal_id})

    @staticmethod
    def _integrate_outputs(tasks: list[dict[str, Any]]) -> str:
        """Integración determinista: concatenate las salidas con encabezado."""
        sections = []
        for task in tasks:
            output = str(task["result"].get("output", "")).strip()
            sections.append(f"## {task['title']}\n\n{output}")
        return "\n\n".join(sections)

    def _close_goal(self, goal_id: str, state: str, result: dict, error: str) -> None:
        with self._uow.session() as session:
            goal = session.get(Goal, goal_id)
            if goal is None:
                return
            goal.status = state
            goal.result = result
            goal.error = error
            goal.updated_at = iso(utcnow())
            session.flush()

    def _set_goal_state(self, goal_id: str, state: str) -> None:
        with self._uow.session() as session:
            goal = session.get(Goal, goal_id)
            if goal is not None:
                goal.status = state
                goal.updated_at = iso(utcnow())
                session.flush()

    @staticmethod
    def _to_dict(goal: Goal) -> dict[str, Any]:
        return {
            "id": goal.id,
            "text": goal.text,
            "status": goal.status,
            "created_by": goal.created_by,
            "created_at": goal.created_at,
            "updated_at": goal.updated_at,
            "result": goal.result or {},
            "error": goal.error,
        }