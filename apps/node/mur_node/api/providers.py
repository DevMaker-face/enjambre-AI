"""Rutas de proveedores, gobernanza e incidentes de seguridad."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_kernel.errors import NotFound
from mur_node.container import NodeContainer
from mur_providers.adapters import CompletionRequest

router = APIRouter(prefix="/api", tags=["providers-governance"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class ProviderCreate(BaseModel):
    name: str
    type: str
    base_url: str = ""
    api_key: str | None = None
    api_key_env: str = ""
    models: list[dict[str, Any]] | None = None
    priority: int = 100
    privacy_tier: str = "cloud"
    enabled: bool = True
    timeout_seconds: float | None = None
    extra: dict[str, Any] | None = None


class ProviderUpdate(BaseModel):
    base_url: str | None = None
    api_key: str | None = None
    api_key_env: str | None = None
    models: list[dict[str, Any]] | None = None
    priority: int | None = None
    privacy_tier: str | None = None
    enabled: bool | None = None
    timeout_seconds: float | None = None
    extra: dict[str, Any] | None = None


class ProviderTest(BaseModel):
    prompt: str = "Responde con la palabra: listo"


class PolicyUpdate(BaseModel):
    changes: dict[str, Any]


class GovernanceCheck(BaseModel):
    action: str
    context: dict[str, Any] = {}


@router.get("/providers")
def list_providers(request: Request) -> dict:
    container = _c(request)
    return {
        "providers": container.provider_registry.status(),
        "circuits": container.router.circuit_status(),
    }


@router.post("/providers")
def create_provider(request: Request, payload: ProviderCreate) -> dict:
    container = _c(request)
    config = payload.model_dump(exclude_none=True)
    return container.provider_registry.upsert_config(config)


@router.patch("/providers/{name}")
def update_provider(request: Request, name: str, payload: ProviderUpdate) -> dict:
    container = _c(request)
    current = container.provider_registry.get_config(name)
    changes = payload.model_dump(exclude_none=True)
    merged = {**current, **changes}
    return container.provider_registry.upsert_config(merged)


@router.delete("/providers/{name}")
def delete_provider(request: Request, name: str) -> dict:
    container = _c(request)
    container.provider_registry.delete_config(name)
    return {"deleted": name}


@router.post("/providers/{name}/test")
async def test_provider(request: Request, name: str, payload: ProviderTest | None = None) -> dict:
    container = _c(request)
    config = container.provider_registry.get_config(name)
    adapter = container.provider_registry.build_adapters_for(name)
    if adapter is None:
        raise NotFound(f"proveedor {name} sin adaptador")
    prompt = payload.prompt if payload else "Responde con la palabra: listo"
    try:
        response = await adapter.complete(
            CompletionRequest(prompt=prompt, task_type="general", max_tokens=128)
        )
    finally:
        await adapter.close()
    return {
        "provider": name,
        "ok": response.ok,
        "text": response.text[:500],
        "model": response.model,
        "latency_ms": response.latency_ms,
        "error": response.error,
        "simulated": response.simulated,
    }


@router.get("/providers/usage")
def provider_usage(request: Request, limit: int = 50) -> dict:
    container = _c(request)
    return {"usage": container.budget.recent_usage(limit=limit)}


# --------------------------------------------------------------- gobernanza
@router.get("/governance/policy")
def get_policy(request: Request) -> dict:
    container = _c(request)
    return {"policy": container.gov.policy().as_dict()}


@router.put("/governance/policy")
def update_policy(request: Request, payload: PolicyUpdate) -> dict:
    container = _c(request)
    policy = container.gov.update(**payload.changes)
    return {"policy": policy.as_dict()}


@router.get("/governance/tools")
def list_tools(request: Request) -> dict:
    container = _c(request)
    return {"tools": container.tools.list_tools()}


@router.post("/governance/check")
def governance_check(request: Request, payload: GovernanceCheck) -> dict:
    container = _c(request)
    decision = container.gov.check(payload.action, payload.context)
    return {
        "allowed": decision.allowed,
        "requires_user": decision.requires_user,
        "reason": decision.reason,
        "rule": decision.rule,
    }


# ---------------------------------------------------------------- seguridad
@router.get("/security/incidents")
def security_incidents(request: Request, limit: int = 100) -> dict:
    container = _c(request)
    return {"incidents": container.obs.recent_incidents(limit=min(limit, 500))}