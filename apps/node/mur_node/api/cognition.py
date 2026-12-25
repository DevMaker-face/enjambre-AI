"""Rutas del motor cognitivo: objetivos y tareas."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_kernel.errors import Conflict, NotFound
from mur_node.container import NodeContainer

router = APIRouter(prefix="/api", tags=["cognition"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class GoalRequest(BaseModel):
    text: str
    subtasks: list[dict[str, Any]] | None = None


class TaskRequest(BaseModel):
    title: str
    instruction: str
    goal_id: str = ""
    capability_hint: str = ""
    budget_units: int = 1
    deadline: str = ""
    priority: int = 0
    assigned_mur_id: str = ""
    kind: str = "solve"
    expected_contains: str = ""


class CancelRequest(BaseModel):
    reason: str = "cancelada por el usuario"


@router.post("/goals")
async def create_goal(request: Request, payload: GoalRequest) -> dict:
    container = _c(request)
    goal = await container.goals.create_goal(payload.text, payload.subtasks)
    tasks = container.task_engine.list_tasks(goal_id=goal["id"])
    container.obs.event("goal.created", goal_id=goal["id"], tasks=len(tasks))
    return {"goal": goal, "tasks": tasks}


@router.get("/goals")
def list_goals(request: Request, limit: int = 50) -> dict:
    container = _c(request)
    return {"goals": container.goals.list_goals(limit=limit)}


@router.get("/goals/{goal_id}")
def get_goal(request: Request, goal_id: str) -> dict:
    container = _c(request)
    goal = container.goals.get_goal(goal_id)
    tasks = container.task_engine.list_tasks(goal_id=goal_id)
    return {"goal": goal, "tasks": tasks}


@router.post("/goals/{goal_id}/cancel")
def cancel_goal(request: Request, goal_id: str, payload: CancelRequest | None = None) -> dict:
    container = _c(request)
    reason = payload.reason if payload else "cancelado por el usuario"
    goal = container.goals.cancel_goal(goal_id, reason)
    return {"goal": goal}


@router.get("/tasks")
def list_tasks(request: Request, status: str | None = None, goal_id: str | None = None, limit: int = 100) -> dict:
    container = _c(request)
    return {"tasks": container.task_engine.list_tasks(status=status, goal_id=goal_id, limit=limit)}


@router.get("/tasks/{task_id}")
def get_task(request: Request, task_id: str) -> dict:
    container = _c(request)
    return container.task_engine.get_task(task_id)


@router.post("/tasks")
def create_task(request: Request, payload: TaskRequest) -> dict:
    container = _c(request)
    task = container.task_engine.submit_task(
        title=payload.title,
        instruction=payload.instruction,
        goal_id=payload.goal_id,
        capability_hint=payload.capability_hint,
        budget_units=payload.budget_units,
        deadline=payload.deadline,
        priority=payload.priority,
        assigned_mur_id=payload.assigned_mur_id,
        kind=payload.kind,
        expected_contains=payload.expected_contains,
        owner_mur_id=container.mur_id,
    )
    return task


@router.post("/tasks/{task_id}/cancel")
def cancel_task(request: Request, task_id: str, payload: CancelRequest | None = None) -> dict:
    container = _c(request)
    reason = payload.reason if payload else "cancelada por el usuario"
    return container.task_engine.cancel_task(task_id, reason)