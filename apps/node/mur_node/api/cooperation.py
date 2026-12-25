"""Rutas de cooperación: sesiones de colaboración y cancelación."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_node.container import NodeContainer

router = APIRouter(prefix="/api/collabs", tags=["cooperation"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class CancelRequest(BaseModel):
    reason: str = "cancelada por el usuario"


@router.get("")
def list_collabs(request: Request) -> dict:
    container = _c(request)
    collabs = container.coop.list_collabs()
    tasks = container.task_engine.list_tasks(limit=500)
    by_collab: dict[str, list] = {}
    for task in tasks:
        by_collab.setdefault(task.get("collab_id", ""), []).append(
            {
                "id": task["id"],
                "title": task["title"],
                "status": task["status"],
                "assigned_mur_id": task["assigned_mur_id"],
            }
        )
    for collab in collabs:
        collab["tasks"] = by_collab.get(collab["id"], [])
    return {"collabs": collabs}


@router.get("/{collab_id}")
def get_collab(request: Request, collab_id: str) -> dict:
    container = _c(request)
    collabs = [c for c in container.coop.list_collabs() if c["id"] == collab_id]
    if not collabs:
        from mur_kernel.errors import NotFound

        raise NotFound(f"colaboración {collab_id} inexistente")
    collab = collabs[0]
    collab["tasks"] = [
        t
        for t in container.task_engine.list_tasks(limit=500)
        if t.get("collab_id") == collab_id
    ]
    return collab


@router.post("/{collab_id}/cancel")
async def cancel_collab(request: Request, collab_id: str, payload: CancelRequest | None = None) -> dict:
    container = _c(request)
    reason = payload.reason if payload else "cancelada por el usuario"
    await container.coop.cancel_collab(collab_id, reason)
    return {"cancelled": collab_id}