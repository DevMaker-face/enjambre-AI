"""Rutas de sistema: salud (pública), métricas, actividad e incidentes."""

from __future__ import annotations

import time

from fastapi import APIRouter, Request

from mur_kernel.ids import fingerprint
from mur_node.container import NodeContainer

router = APIRouter(prefix="/api/system", tags=["system"])


def _c(request: Request) -> NodeContainer:
    return request.app.state.container


@router.get("/health")
def health(request: Request) -> dict:
    """Salud del nodo (ruta pública, sin datos sensibles)."""
    container = _c(request)
    return {
        "status": "ok",
        "mur_id": container.mur_id,
        "name": container.identity.profile.name,
        "identity_fingerprint": fingerprint(
            container.identity.public_profile()["public_key"], 12
        ),
        "protocol_version": "1.0",
        "node_version": "0.1.0",
        "uptime_s": round(time.monotonic() - container.started_at, 1),
    }


@router.get("/metrics")
def metrics(request: Request) -> dict:
    container = _c(request)
    return {
        "counters": container.obs.metrics.snapshot(),
        "connections": container.transport.connections_status(),
        "budget": {
            "daily_spent_units": container.budget.daily_spent(),
            "daily_budget_units": container.gov.policy().get("daily_budget_units"),
            "task_budget_units": container.gov.policy().get("task_budget_units"),
        },
        "provider_circuits": container.router.circuit_status(),
    }


@router.get("/activity")
def activity(request: Request, limit: int = 50) -> dict:
    container = _c(request)
    return {"events": container.obs.recent_events(limit=min(limit, 200))}


@router.get("/incidents")
def incidents(request: Request, limit: int = 50) -> dict:
    container = _c(request)
    return {"incidents": container.obs.recent_incidents(limit=min(limit, 200))}