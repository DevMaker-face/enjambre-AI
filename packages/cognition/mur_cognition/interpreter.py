"""Intérprete de objetivos y planificador.

El intérprete convierte la solicitud del usuario en un objetivo
estructurado con subtareas. Por defecto es determinista: usa las
subtareas explícitas del usuario o genera una tarea única. Opcionalmente
puede apoyarse en un LLM para descomponer objetivos (configuración
``llm_planning``), con degradación determinista ante cualquier fallo.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from mur_kernel.errors import Conflict


@dataclass
class SubTaskPlan:
    title: str
    instruction: str
    capability_hint: str = ""
    budget_units: int = 1
    kind: str = "solve"
    expected_contains: str = ""


@dataclass
class GoalDraft:
    text: str
    subtasks: list[SubTaskPlan] = field(default_factory=list)


class GoalInterpreter:
    def __init__(
        self,
        llm_planner: Callable[[str], Awaitable[str]] | None = None,
        use_llm: bool = False,
    ) -> None:
        self._llm_planner = llm_planner
        self._use_llm = use_llm

    async def interpret(self, text: str, subtasks: list[dict[str, Any]] | None = None) -> GoalDraft:
        text = (text or "").strip()
        if not text:
            raise Conflict("el objetivo requiere un texto")
        if subtasks:
            return GoalDraft(text=text, subtasks=self._validate_subtasks(subtasks))
        if self._use_llm and self._llm_planner is not None:
            try:
                raw = await self._llm_planner(text)
                parsed = self._parse_llm_plan(raw)
                if parsed:
                    return GoalDraft(text=text, subtasks=self._validate_subtasks(parsed))
            except Exception:  # noqa: BLE001 - degradación determinista
                pass
        return GoalDraft(
            text=text,
            subtasks=[
                SubTaskPlan(
                    title=text[:120],
                    instruction=text,
                )
            ],
        )

    @staticmethod
    def _validate_subtasks(subtasks: list[dict[str, Any]]) -> list[SubTaskPlan]:
        validated: list[SubTaskPlan] = []
        for index, item in enumerate(subtasks):
            if not isinstance(item, dict):
                raise Conflict(f"subtarea {index} inválida")
            title = str(item.get("title", "")).strip()
            instruction = str(item.get("instruction", "")).strip()
            if not title or not instruction:
                raise Conflict(f"la subtarea {index} requiere title e instruction")
            validated.append(
                SubTaskPlan(
                    title=title[:200],
                    instruction=instruction,
                    capability_hint=str(item.get("capability_hint", ""))[:120],
                    budget_units=max(1, int(item.get("budget_units", 1))),
                    kind=str(item.get("kind", "solve")),
                    expected_contains=str(item.get("expected_contains", ""))[:500],
                )
            )
        if not validated:
            raise Conflict("el objetivo no produjo subtareas")
        return validated

    @staticmethod
    def _parse_llm_plan(raw: str) -> list[dict[str, Any]] | None:
        """Extrae un array JSON de subtareas de la respuesta del LLM."""
        try:
            start = raw.find("[")
            end = raw.rfind("]")
            if start == -1 or end <= start:
                return None
            data = json.loads(raw[start : end + 1])
            if isinstance(data, list) and data:
                return data
        except (json.JSONDecodeError, ValueError):
            pass
        return None


class Planner:
    """Convierte el borrador de objetivo en especificaciones de tarea.

    MVP: planificación por subtareas (explícitas o LLM). La descomposición
    entre MURs (delegación) la decide el coordinador de colaboración según
    capacidades de los contactos y presupuestos.
    """

    def plan(self, draft: GoalDraft, default_deadline_hours: int = 24) -> list[dict[str, Any]]:
        from mur_kernel.clock import iso, utcnow
        from datetime import timedelta

        deadline = iso(utcnow() + timedelta(hours=default_deadline_hours))
        specs: list[dict[str, Any]] = []
        for subtask in draft.subtasks:
            specs.append(
                {
                    "title": subtask.title,
                    "instruction": subtask.instruction,
                    "capability_hint": subtask.capability_hint,
                    "budget_units": subtask.budget_units,
                    "kind": subtask.kind,
                    "expected_contains": subtask.expected_contains,
                    "deadline": deadline,
                }
            )
        return specs