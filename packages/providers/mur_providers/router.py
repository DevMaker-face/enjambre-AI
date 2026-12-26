"""Enrutador inteligente de modelos y recuperación ante fallos.

Cada solicitud se evalúa según: tipo de tarea, complejidad (estimación de
unidades), capacidades/etiquetas del modelo, disponibilidad (circuito de
fallas), latencia estimada (histórico), costo, presupuesto restante y
restricciones de privacidad (p. ej. tareas que exigen modelo local).

Ante fallos: se clasifica (auth/rate_limit/network/server/invalid), se
aplica el circuito de fallas por proveedor, se hace failover a
alternativas autorizadas con tope de intentos (sin ciclos) y se registra
el incidente.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from mur_kernel.errors import ProviderUnavailable
from mur_kernel.protocols import EventSink
from mur_providers.adapters import (
    CompletionRequest,
    CompletionResponse,
    ProviderAdapter,
    estimate_units,
)
from mur_providers.budget import BudgetService
from mur_providers.models import PRIVACY_LOCAL

CIRCUIT_FAILURE_THRESHOLD = 3
CIRCUIT_OPEN_SECONDS = 60.0
MAX_FAILOVERS = 2


@dataclass
class RoutingDecision:
    provider: str
    model: str
    adapter: ProviderAdapter
    estimated_units: int
    candidates_tried: list[str] = field(default_factory=list)


@dataclass
class _Circuit:
    failures: int = 0
    open_until: float = 0.0


class ModelRouter:
    def __init__(
        self,
        registry_adapters_provider: Callable[[], list[ProviderAdapter]],
        budget: BudgetService,
        obs: EventSink | None = None,
        daily_budget_getter: Callable[[], int] | None = None,
        task_budget_getter: Callable[[], int] | None = None,
    ) -> None:
        self._adapters_provider = registry_adapters_provider
        self._budget = budget
        self._obs = obs
        self._daily_budget_getter = daily_budget_getter or (lambda: 10**9)
        self._task_budget_getter = task_budget_getter or (lambda: 10**9)
        self._circuits: dict[str, _Circuit] = {}
        self._latency_ema: dict[str, float] = {}
        self._model_cache: dict[str, list[dict[str, Any]]] = {}

    # ------------------------------------------------------------- selección
    def _circuit_open(self, provider_name: str) -> bool:
        circuit = self._circuits.get(provider_name)
        if circuit is None:
            return False
        if circuit.open_until > time.monotonic():
            return True
        # mitad abierto: permite un intento de prueba
        circuit.failures = CIRCUIT_FAILURE_THRESHOLD - 1
        circuit.open_until = 0.0
        return False

    async def select(
        self,
        req: CompletionRequest,
        task_id: str = "",
        exclude: set[str] | None = None,
    ) -> RoutingDecision:
        """Elige proveedor/modelo; lanza ProviderUnavailable si no hay candidatos.

        ``exclude`` permite omitir proveedores ya intentados en esta
        llamada (failover sin ciclos).
        """
        exclude = exclude or set()
        task_spent = self._budget.task_spent(task_id) if task_id else 0
        task_budget = self._task_budget_getter() - task_spent
        daily_remaining = self._budget.remaining_daily(self._daily_budget_getter())

        candidates: list[tuple[ProviderAdapter, dict[str, Any], int]] = []
        for adapter in self._adapters_provider():
            if not adapter.available():
                continue
            if adapter.name in exclude:
                continue
            if self._circuit_open(adapter.name):
                continue
            if req.privacy_tier_required == PRIVACY_LOCAL and adapter.privacy_tier != PRIVACY_LOCAL:
                continue
            # Auto-descubrimiento de modelos (con cache por adaptador).
            if adapter.name not in self._model_cache:
                try:
                    discovered = await adapter.discover_models()
                except Exception:  # noqa: BLE001 - fallback a modelos configurados
                    discovered = list(adapter.models)
                self._model_cache[adapter.name] = discovered
            models = self._model_cache[adapter.name] or [{"id": ""}]
            model_pref = req.model
            chosen = None
            required_caps = adapter.TASK_CAPABILITIES.get(
                req.task_type or "general", {adapter.CAP_TEXT}
            )
            for model in models:
                model_id = model.get("id", "")
                if model_pref and model_id != model_pref:
                    continue
                # Filtrado por capacidades: el modelo debe tener las
                # capacidades requeridas para el tipo de tarea.
                caps = adapter.model_capabilities(model_id)
                if required_caps and not (caps & required_caps):
                    continue
                # Filtrado por etiquetas de tarea: si el modelo declara
                # etiquetas específicas, el task_type debe coincidir con
                # alguna (o el modelo ser "general").
                tags = model.get("tags", [])
                if req.task_type and tags and req.task_type not in tags and "general" not in tags:
                    continue
                chosen = model
                break
            if chosen is None and model_pref:
                continue  # el modelo pedido no existe en este proveedor
            if chosen is None:
                continue
            units = estimate_units(req.prompt, float(chosen.get("cost_units", 1.0)))
            if units > task_budget or units > daily_remaining:
                continue
            candidates.append((adapter, chosen, units))

        if not candidates:
            raise ProviderUnavailable(
                "ningún proveedor/modelo disponible satisface la solicitud "
                f"(tipo={req.task_type or 'general'}, privacidad={req.privacy_tier_required or 'cualquiera'})"
            )

        # Orden: prioridad, luego costo estimado, luego latencia histórica.
        candidates.sort(
            key=lambda item: (
                item[0].priority,
                item[2],
                self._latency_ema.get(item[0].name, 0.0),
            )
        )
        adapter, model, units = candidates[0]
        return RoutingDecision(
            provider=adapter.name,
            model=str(model.get("id", "")),
            adapter=adapter,
            estimated_units=units,
        )

    # ------------------------------------------------------------ ejecución
    async def complete(self, req: CompletionRequest, task_id: str = "") -> CompletionResponse:
        """Ejecuta con failover acotado ante fallos (sin ciclos infinitos)."""
        tried: list[str] = []
        last_response: CompletionResponse | None = None
        failovers = 0
        while failovers <= MAX_FAILOVERS:
            try:
                decision = await self.select(req, task_id=task_id, exclude=set(tried))
            except ProviderUnavailable:
                if last_response is not None:
                    return last_response
                raise
            if decision.provider in tried:
                break  # sin ciclos: no reintentar el mismo proveedor
            tried.append(decision.provider)
            req_model = req.model or decision.model
            request = CompletionRequest(
                prompt=req.prompt,
                system=req.system,
                model=req_model or decision.model,
                max_tokens=req.max_tokens,
                temperature=req.temperature,
                task_type=req.task_type,
                task_id=task_id,
                privacy_tier_required=req.privacy_tier_required,
                metadata=req.metadata,
            )
            response = await decision.adapter.complete(request)
            self._record_latency(decision.provider, response.latency_ms)
            self._budget.record(
                provider_name=decision.provider,
                model=response.model or request.model,
                task_id=task_id,
                units=response.units_used if response.ok else 0,
                ok=response.ok,
                latency_ms=response.latency_ms,
                error=response.error,
            )
            if response.ok:
                self._circuit_reset(decision.provider)
                if self._obs:
                    self._obs.event(
                        "provider.call",
                        provider=decision.provider,
                        model=response.model,
                        simulated=response.simulated,
                        units=response.units_used,
                        latency_ms=response.latency_ms,
                    )
                return response
            # Fallo: clasificar, circuit breaker e incidente.
            self._circuit_failure(decision.provider, response.error_kind)
            if self._obs:
                self._obs.incident(
                    "provider",
                    "warning" if response.error_kind in ("rate_limit", "network") else "error",
                    {
                        "provider": decision.provider,
                        "model": request.model,
                        "kind": response.error_kind,
                        "error": response.error[:300],
                    },
                )
            last_response = response
            failovers += 1
            # Errores de autenticación/configuración no se reintentan en el
            # mismo proveedor: se pasa al siguiente candidato de inmediato.
        return last_response or CompletionResponse(
            ok=False, error="sin proveedores candidatos", error_kind="unavailable"
        )

    # --------------------------------------------------------------- varios
    def _circuit_failure(self, provider_name: str, error_kind: str) -> None:
        circuit = self._circuits.setdefault(provider_name, _Circuit())
        if error_kind == "auth":
            # Fallo de credenciales: abrir el circuito de inmediato.
            circuit.failures = CIRCUIT_FAILURE_THRESHOLD
            circuit.open_until = time.monotonic() + CIRCUIT_OPEN_SECONDS
            return
        circuit.failures += 1
        if circuit.failures >= CIRCUIT_FAILURE_THRESHOLD:
            circuit.open_until = time.monotonic() + CIRCUIT_OPEN_SECONDS

    def _circuit_reset(self, provider_name: str) -> None:
        self._circuits[provider_name] = _Circuit()

    def _record_latency(self, provider_name: str, latency_ms: int) -> None:
        if latency_ms <= 0:
            return
        previous = self._latency_ema.get(provider_name)
        if previous is None:
            self._latency_ema[provider_name] = float(latency_ms)
        else:
            self._latency_ema[provider_name] = 0.7 * previous + 0.3 * latency_ms

    def circuit_status(self) -> dict[str, dict[str, Any]]:
        now = time.monotonic()
        return {
            name: {
                "failures": circuit.failures,
                "open": circuit.open_until > now,
            }
            for name, circuit in self._circuits.items()
        }