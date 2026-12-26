"""Rutas de proveedores, gobernanza e incidentes de seguridad."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_kernel.errors import NotFound
from mur_node.container import NodeContainer
from mur_providers.adapters import CompletionRequest, CompletionResponse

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
    # Si se indica, se prueba sólo ese modelo. Si se omite, se prueban los
    # modelos configurados del proveedor en orden hasta el primer éxito
    # (o el valor por defecto del adaptador si no hay modelos configurados).
    model: str = ""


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
    """Prueba un proveedor con una completación mínima.

    Selección de modelo:
    - Si ``payload.model`` se indica, se prueba sólo ese modelo.
    - Si se omite, se prueban los modelos configurados en orden hasta el
      primer éxito. Los errores de autenticación/red/servidor detienen la
      secuencia (reintentar con otro modelo no ayuda); los errores
      "inválidos" (p. ej. modelo inexistente) pasan al siguiente modelo.
    - Sin modelos configurados se descubren los reales del proveedor
      (GET /models, /v1beta/models o /api/tags según el tipo) y se prueban;
      si el descubrimiento falla, se usa el valor por defecto del adaptador.
    """
    container = _c(request)
    config = container.provider_registry.get_config(name)
    adapter = container.provider_registry.build_adapters_for(name)
    if adapter is None:
        raise NotFound(f"proveedor {name} sin adaptador")
    prompt = payload.prompt if payload else "Responde con la palabra: listo"
    requested_model = payload.model if payload else ""

    configured = [str(m.get("id", "")) for m in (config.get("models") or []) if m.get("id")]
    discovered: list[str] = []
    if not requested_model and not configured:
        # Sin modelos configurados: descubrir los reales del proveedor
        # (GET /models, /v1beta/models o /api/tags según el tipo) en vez de
        # depender del valor por defecto del adaptador, que puede no existir.
        try:
            encontrados = await adapter.discover_models()
            discovered = [str(m.get("id", "")) for m in encontrados if m.get("id")]
        except Exception:  # noqa: BLE001 - la prueba continúa con el default
            discovered = []
    if requested_model:
        candidates = [requested_model]
    elif configured:
        candidates = configured[:5]  # acotado: no disparar decenas de llamadas
    elif discovered:
        candidates = discovered[:5]
    else:
        candidates = [""]  # "" => valor por defecto del adaptador

    tried: list[str] = []
    response = None
    try:
        for model in candidates:
            response = await adapter.complete(
                CompletionRequest(
                    prompt=prompt, task_type="general", max_tokens=128, model=model
                )
            )
            tried.append(response.model or model or "(predeterminado)")
            if response.ok:
                break
            # Errores que no dependen del modelo: no tiene sentido probar otros.
            if response.error_kind in ("auth", "network", "server", "rate_limit"):
                break
    finally:
        await adapter.close()

    if response is None:  # pragma: no cover - candidates siempre no vacío
        response = CompletionResponse(ok=False, error="sin modelos por probar", error_kind="invalid")

    result = {
        "provider": name,
        "ok": response.ok,
        "text": response.text[:500],
        "model": response.model,
        "latency_ms": response.latency_ms,
        "error": response.error,
        "simulated": response.simulated,
        "models_tried": tried,
    }
    notas: list[str] = []
    if discovered and not configured and not requested_model:
        notas.append("modelos descubiertos en el proveedor (ninguno configurado)")
    if len(tried) > 1:
        notas.append(
            f"probados {len(tried)} modelos; el último error se muestra"
            if not response.ok
            else f"éxito con el modelo {tried[-1]} tras probar {len(tried)}"
        )
    if notas:
        result["note"] = " · ".join(notas)
    return result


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