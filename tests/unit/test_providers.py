"""Pruebas unitarias de mur_providers: registro, simulador, enrutador y presupuestos."""

from types import SimpleNamespace

import pytest

from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_kernel.errors import Conflict, NotFound, ProviderUnavailable
from mur_providers import (
    BudgetService,
    CompletionRequest,
    ModelRouter,
    ProviderAdapter,
    ProviderRegistry,
    SimulatorAdapter,
    build_adapter,
)
from mur_providers.models import PRIVACY_LOCAL
from mur_security.secrets_store import SecretsStore

import mur_providers.models  # noqa: F401  (registra tablas en Base.metadata)


class _ObsSink:
    def __init__(self):
        self.events = []
        self.incidents = []

    def event(self, kind, **detail):
        self.events.append({"kind": kind, **detail})

    def incident(self, category, severity, detail, actor=""):
        self.incidents.append({"category": category, "severity": severity, **detail})


@pytest.fixture
def env(tmp_path):
    engine = create_engine_for(tmp_path / "data")
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    secrets = SecretsStore(tmp_path / "data")
    registry = ProviderRegistry(uow, secrets)
    budget = BudgetService(uow)
    obs = _ObsSink()
    return SimpleNamespace(
        uow=uow, secrets=secrets, registry=registry, budget=budget, obs=obs
    )


class TestRegistry:
    def test_upsert_simulator_and_status(self, env):
        config = env.registry.upsert_config(
            {
                "name": "sim",
                "type": "simulator",
                "models": [{"id": "sim-1", "tags": ["general"], "cost_units": 1}],
                "priority": 10,
            }
        )
        assert config["name"] == "sim"
        status = env.registry.status()
        assert len(status) == 1
        assert status[0]["available"] is True
        assert status[0]["models"] == ["sim-1"]

    def test_api_key_never_in_config(self, env):
        config = env.registry.upsert_config(
            {"name": "openai-x", "type": "openai", "base_url": "https://api.openai.com/v1",
             "api_key": "sk-super-secreto-123", "models": [{"id": "gpt-4o-mini"}]}
        )
        assert "api_key" not in config
        assert "sk-super-secreto" not in str(config)
        # el secreto vive en el almacén local, enmascarado en el estado
        assert env.secrets.get(config["secret_name"]) == "sk-super-secreto-123"
        status = env.registry.status()[0]
        assert "sk-super-secreto" not in str(status)
        assert status["api_key"].startswith("***")

    def test_env_var_precedence_for_keys(self, env, monkeypatch):
        config = env.registry.upsert_config(
            {"name": "openai-y", "type": "openai", "base_url": "https://x", "api_key_env": "MUR_KEY_Y",
             "models": [{"id": "m"}]}
        )
        env.registry.set_api_key(config["name"], "del-archivo")
        monkeypatch.setenv("MUR_KEY_Y", "del-entorno")
        adapter = build_adapter(env.registry.get_config("openai-y"), env.secrets)
        assert adapter.api_key() == "del-entorno"

    def test_unknown_type_rejected(self, env):
        with pytest.raises(Conflict):
            env.registry.upsert_config({"name": "x", "type": "proveedor-magico"})

    def test_delete_removes_secret(self, env):
        config = env.registry.upsert_config(
            {"name": "z", "type": "openai", "base_url": "https://x", "api_key": "k-12345678",
             "models": [{"id": "m"}]}
        )
        env.registry.delete_config("z")
        assert env.secrets.get(config["secret_name"]) is None
        with pytest.raises(NotFound):
            env.registry.get_config("z")


class TestSimulator:
    def test_deterministic_and_marked(self, env):
        env.registry.upsert_config(
            {"name": "sim", "type": "simulator", "models": [{"id": "sim-1", "tags": ["general"]}]}
        )
        adapter = build_adapter(env.registry.get_config("sim"), env.secrets)
        assert isinstance(adapter, SimulatorAdapter)
        req = CompletionRequest(prompt="resume el informe", task_type="summarization")
        r1 = asyncio_run(adapter.complete(req))
        r2 = asyncio_run(adapter.complete(req))
        assert r1.ok and r1.simulated
        assert r1.text == r2.text  # determinista
        assert r1.text.startswith("[SIM|sim-1]")
        assert "summarization" in r1.text

    def test_echo_mode(self, env):
        env.registry.upsert_config({"name": "sim", "type": "simulator", "models": [{"id": "s"}]})
        adapter = build_adapter(env.registry.get_config("sim"), env.secrets)
        r = asyncio_run(adapter.complete(CompletionRequest(prompt="ECHO: hola mundo")))
        assert r.text == "hola mundo"


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)


class _FakeAdapter(ProviderAdapter):
    type_name = "simulator"

    def __init__(self, name, ok, error_kind="network", priority=100, config_extra=None):
        config = {
            "name": name,
            "enabled": True,
            "priority": priority,
            "models": [{"id": f"{name}-model", "tags": ["general"]}],
        }
        config.update(config_extra or {})
        super().__init__(config, _NullSecrets())
        self._ok = ok
        self._error_kind = error_kind
        self.calls = 0

    async def complete(self, req):
        self.calls += 1
        if self._ok:
            from mur_providers.adapters import CompletionResponse, estimate_units

            return CompletionResponse(
                ok=True,
                text=f"ok-{self.name}-{req.prompt[:10]}",
                provider=self.name,
                model=req.model,
                units_used=estimate_units(req.prompt),
            )
        from mur_providers.adapters import CompletionResponse

        return CompletionResponse(
            ok=False,
            error="fallo simulado",
            error_kind=self._error_kind,
            provider=self.name,
            model=req.model,
        )


class _NullSecrets(SecretsStore):
    def __init__(self):
        pass

    def get(self, name, env_var=None):
        return None


class TestRouter:
    def _router(self, adapters, env, daily=1000, task=100):
        return ModelRouter(
            lambda: list(adapters),
            env.budget,
            obs=env.obs,
            daily_budget_getter=lambda: daily,
            task_budget_getter=lambda: task,
        )

    async def test_selects_available_simulator(self, env):
        env.registry.upsert_config(
            {"name": "sim", "type": "simulator", "models": [{"id": "s1", "tags": ["general"]}]}
        )
        router = self._router(env.registry.build_adapters(), env)
        decision = await router.select(CompletionRequest(prompt="hola", task_type="general"))
        assert decision.provider == "sim"
        assert decision.model == "s1"

    async def test_no_candidates_raises(self, env):
        router = self._router([], env)
        with pytest.raises(ProviderUnavailable):
            await router.select(CompletionRequest(prompt="hola"))

    async def test_privacy_local_excludes_cloud(self, env):
        env.registry.upsert_config(
            {"name": "cloud-sim", "type": "simulator", "privacy_tier": "cloud",
             "models": [{"id": "s1", "tags": ["general"]}]}
        )
        router = self._router(env.registry.build_adapters(), env)
        with pytest.raises(ProviderUnavailable):
            await router.select(
                CompletionRequest(prompt="secreto", privacy_tier_required=PRIVACY_LOCAL)
            )

    async def test_privacy_local_allows_local(self, env):
        env.registry.upsert_config(
            {"name": "local-ollama", "type": "ollama", "privacy_tier": PRIVACY_LOCAL,
             "base_url": "http://127.0.0.1:11434", "models": [{"id": "llama3.2", "tags": ["general"]}]}
        )
        router = self._router(env.registry.build_adapters(), env)
        decision = await router.select(
            CompletionRequest(prompt="secreto", privacy_tier_required=PRIVACY_LOCAL)
        )
        assert decision.provider == "local-ollama"

    async def test_budget_blocks_selection(self, env):
        env.registry.upsert_config(
            {"name": "sim", "type": "simulator", "models": [{"id": "s1", "tags": ["general"]}]}
        )
        router = self._router(env.registry.build_adapters(), env, daily=0)
        with pytest.raises(ProviderUnavailable):
            await router.select(CompletionRequest(prompt="algo largo " * 100))

    async def test_task_type_filter(self, env):
        env.registry.upsert_config(
            {"name": "sim", "type": "simulator",
             "models": [{"id": "trad", "tags": ["translation"], "cost_units": 1}]}
        )
        router = self._router(env.registry.build_adapters(), env)
        # la tarea no es de traducción y el modelo sólo tiene esa etiqueta
        with pytest.raises(ProviderUnavailable):
            await router.select(CompletionRequest(prompt="x", task_type="summarization"))
        # con la tarea correcta, sí
        decision = await router.select(CompletionRequest(prompt="x", task_type="translation"))
        assert decision.model == "trad"

    async def test_failover_to_healthy_provider(self, env):
        failing = _FakeAdapter("failing", ok=False, priority=1)
        healthy = _FakeAdapter("healthy", ok=True, priority=50)
        router = self._router([failing, healthy], env)
        response = await router.complete(CompletionRequest(prompt="tarea"))
        assert response.ok
        assert response.provider == "healthy"
        assert failing.calls == 1
        # se registró el incidente del proveedor caído
        assert any(i["provider"] == "failing" for i in env.obs.incidents)

    async def test_circuit_breaker_opens_after_repeated_failures(self, env):
        failing = _FakeAdapter("failing", ok=False, priority=1)
        healthy = _FakeAdapter("healthy", ok=True, priority=50)
        router = self._router([failing, healthy], env)
        for _ in range(3):
            response = await router.complete(CompletionRequest(prompt="tarea"))
            assert response.ok and response.provider == "healthy"
        assert router.circuit_status()["failing"]["open"] is True
        calls_before = failing.calls
        response = await router.complete(CompletionRequest(prompt="otra"))
        assert response.ok
        assert failing.calls == calls_before  # el circuito abierto lo excluye

    async def test_no_infinite_cycles(self, env):
        failing = _FakeAdapter("failing", ok=False, priority=1)
        router = self._router([failing], env)
        response = await router.complete(CompletionRequest(prompt="tarea"))
        assert not response.ok
        # un solo intento por proveedor dentro de la llamada (sin ciclos)
        assert failing.calls == 1


class TestBudget:
    def test_record_and_query(self, env):
        env.budget.record("sim", "s1", "task-1", 5, ok=True, latency_ms=10)
        env.budget.record("sim", "s1", "task-1", 3, ok=True)
        env.budget.record("sim", "s1", "task-2", 7, ok=False, error="fallo")
        assert env.budget.task_spent("task-1") == 8
        assert env.budget.task_spent("task-2") == 0  # los fallos no consumen
        assert env.budget.daily_spent() == 8
        assert env.budget.remaining_daily(100) == 92
        recent = env.budget.recent_usage()
        assert len(recent) == 3