"""Adaptadores HTTP reales de proveedores contra un servidor stub local.

Valida la ruta de red real (httpx -> HTTP -> parseo de respuesta y errores)
de OpenAI, Anthropic, Gemini y Ollama sin usar claves reales ni Internet:
el test levanta un servidor HTTP en 127.0.0.1 y comprueba ruta, cabeceras
de autenticación, cuerpo enviado, respuesta y clasificación de errores
(auth, rate_limit, server, network, invalid). La validación contra los
endpoints oficiales es opt-in con claves reales del operador.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_providers import CompletionRequest, ProviderRegistry
from mur_providers.adapters import DEFAULT_BASE_URLS, build_adapter
from mur_security.secrets_store import SecretsStore

import mur_providers.models  # noqa: F401


class _StubHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silencia el log del servidor
        pass

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionError, OSError):
            pass  # el cliente cerró (p. ej. timeout) antes de leer la respuesta

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        body = json.loads(raw.decode("utf-8"))
        self.server.requests.append(
            {"path": self.path, "headers": dict(self.headers), "body": body}
        )
        path = self.path
        if path.startswith("/slow/"):
            time.sleep(2.0)
        if path.startswith("/rl/"):
            self._json(429, {"error": "rate limit"})
            return
        if path.startswith("/err/"):
            self._json(503, {"error": "unavailable"})
            return
        if path.startswith("/bad/"):
            self._json(200, {"unexpected": True})
            return
        if path.endswith("/chat/completions"):
            if self.headers.get("Authorization") != "Bearer test-key-openai":
                self._json(401, {"error": "unauthorized"})
                return
            self._json(
                200,
                {
                    "choices": [{"message": {"content": "respuesta openai"}}],
                    "usage": {"total_tokens": 2000},
                },
            )
            return
        if path.endswith("/v1/messages"):
            if self.headers.get("x-api-key") != "test-key-anthropic":
                self._json(401, {"error": "unauthorized"})
                return
            self._json(
                200,
                {"content": [{"type": "text", "text": "respuesta anthropic"}]},
            )
            return
        if ":generateContent" in path:
            if self.headers.get("x-goog-api-key") != "test-key-gemini":
                self._json(401, {"error": "unauthorized"})
                return
            self._json(
                200,
                {
                    "candidates": [
                        {"content": {"parts": [{"text": "respuesta gemini"}]}}
                    ]
                },
            )
            return
        if path.endswith("/api/chat"):
            self._json(200, {"message": {"content": "respuesta ollama"}})
            return
        self._json(404, {"error": "not found"})


@pytest.fixture(scope="module")
def stub_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    server.requests = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def env(tmp_path, stub_server):
    engine = create_engine_for(tmp_path / "data")
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    secrets = SecretsStore(tmp_path / "data")
    registry = ProviderRegistry(uow, secrets)
    stub_server.requests.clear()
    port = stub_server.server_address[1]
    return SimpleNamespace(
        registry=registry, secrets=secrets, base=f"http://127.0.0.1:{port}"
    )


def _add(env, name, provider_type, path, key):
    config = env.registry.upsert_config(
        {
            "name": name,
            "type": provider_type,
            "base_url": env.base + path,
            "api_key": key,
            "models": [{"id": "modelo-1", "cost_units": 1}],
        }
    )
    return build_adapter(
        env.registry.get_config(name), env.secrets
    ), config


def _last_request(stub_server) -> dict:
    assert stub_server.requests, "no se realizó ninguna petición HTTP"
    return stub_server.requests[-1]


class TestRealHttpAdapters:
    async def test_openai_roundtrip(self, env, stub_server):
        adapter, config = _add(env, "oai", "openai", "/v1", "test-key-openai")
        assert "api_key" not in config
        response = await adapter.complete(
            CompletionRequest(prompt="hola", system="eres útil", model="modelo-1")
        )
        await adapter.close()
        assert response.ok is True
        assert response.text == "respuesta openai"
        assert response.simulated is False
        assert response.provider == "oai"
        assert response.units_used == 2  # 2000 tokens / 1000
        req = _last_request(stub_server)
        assert req["path"] == "/v1/chat/completions"
        assert req["headers"]["Authorization"] == "Bearer test-key-openai"
        assert req["body"]["model"] == "modelo-1"
        assert req["body"]["messages"] == [
            {"role": "system", "content": "eres útil"},
            {"role": "user", "content": "hola"},
        ]

    async def test_anthropic_roundtrip(self, env, stub_server):
        adapter, _ = _add(env, "ant", "anthropic", "", "test-key-anthropic")
        response = await adapter.complete(
            CompletionRequest(prompt="hola", system="eres útil", model="modelo-1")
        )
        await adapter.close()
        assert response.ok and response.text == "respuesta anthropic"
        req = _last_request(stub_server)
        assert req["path"] == "/v1/messages"
        assert req["headers"]["x-api-key"] == "test-key-anthropic"
        assert req["headers"]["anthropic-version"] == "2023-06-01"
        assert req["body"]["system"] == "eres útil"
        assert req["body"]["messages"] == [{"role": "user", "content": "hola"}]

    async def test_gemini_roundtrip(self, env, stub_server):
        adapter, _ = _add(env, "gem", "gemini", "", "test-key-gemini")
        response = await adapter.complete(
            CompletionRequest(prompt="hola", system="eres útil", model="modelo-1")
        )
        await adapter.close()
        assert response.ok and response.text == "respuesta gemini"
        req = _last_request(stub_server)
        assert req["path"] == "/v1beta/models/modelo-1:generateContent"
        assert req["headers"]["x-goog-api-key"] == "test-key-gemini"
        assert req["body"]["contents"] == [{"parts": [{"text": "hola"}]}]
        assert req["body"]["systemInstruction"] == {"parts": [{"text": "eres útil"}]}

    async def test_ollama_roundtrip(self, env, stub_server):
        adapter, _ = _add(env, "oll", "ollama", "", "")
        assert adapter.privacy_tier == "local"
        response = await adapter.complete(
            CompletionRequest(prompt="hola", system="eres útil", model="modelo-1")
        )
        await adapter.close()
        assert response.ok and response.text == "respuesta ollama"
        req = _last_request(stub_server)
        assert req["path"] == "/api/chat"
        assert req["body"]["stream"] is False
        assert req["body"]["model"] == "modelo-1"

    async def test_auth_rejected_is_classified(self, env):
        for provider_type, key in (
            ("openai", "clave-mala"),
            ("anthropic", "clave-mala"),
            ("gemini", "clave-mala"),
        ):
            adapter, _ = _add(env, f"bad-{provider_type}", provider_type, "", key)
            response = await adapter.complete(
                CompletionRequest(prompt="hola", model="modelo-1")
            )
            await adapter.close()
            assert response.ok is False
            assert response.error_kind == "auth", provider_type

    async def test_rate_limit_is_classified(self, env):
        for provider_type, key in (
            ("openai", "test-key-openai"),
            ("anthropic", "test-key-anthropic"),
            ("gemini", "test-key-gemini"),
            ("ollama", ""),
        ):
            adapter, _ = _add(
                env, f"rl-{provider_type}", provider_type, "/rl", key
            )
            response = await adapter.complete(
                CompletionRequest(prompt="hola", model="modelo-1")
            )
            await adapter.close()
            assert response.ok is False
            assert response.error_kind == "rate_limit", provider_type

    async def test_server_error_is_classified(self, env):
        for provider_type, key in (
            ("openai", "test-key-openai"),
            ("anthropic", "test-key-anthropic"),
            ("gemini", "test-key-gemini"),
            ("ollama", ""),
        ):
            adapter, _ = _add(
                env, f"err-{provider_type}", provider_type, "/err", key
            )
            response = await adapter.complete(
                CompletionRequest(prompt="hola", model="modelo-1")
            )
            await adapter.close()
            assert response.ok is False
            assert response.error_kind == "server", provider_type

    async def test_invalid_response_shape_is_classified(self, env):
        for provider_type, key in (
            ("openai", "test-key-openai"),
            ("anthropic", "test-key-anthropic"),
            ("gemini", "test-key-gemini"),
            ("ollama", ""),
        ):
            adapter, _ = _add(
                env, f"shape-{provider_type}", provider_type, "/bad", key
            )
            response = await adapter.complete(
                CompletionRequest(prompt="hola", model="modelo-1")
            )
            await adapter.close()
            assert response.ok is False
            assert response.error_kind == "invalid", provider_type

    async def test_network_failure_is_classified(self, env):
        config = env.registry.upsert_config(
            {
                "name": "offline",
                "type": "openai",
                "base_url": "http://127.0.0.1:9/v1",
                "api_key": "test-key-openai",
                "models": [{"id": "modelo-1"}],
            }
        )
        adapter = build_adapter(config, env.secrets)
        response = await adapter.complete(
            CompletionRequest(prompt="hola", model="modelo-1")
        )
        await adapter.close()
        assert response.ok is False
        assert response.error_kind == "network"

    async def test_timeout_is_classified(self, env):
        config = env.registry.upsert_config(
            {
                "name": "lento",
                "type": "openai",
                "base_url": env.base + "/slow/v1",
                "api_key": "test-key-openai",
                "models": [{"id": "modelo-1"}],
                "timeout_seconds": 1.0,
            }
        )
        adapter = build_adapter(config, env.secrets)
        try:
            response = await adapter.complete(
                CompletionRequest(prompt="hola", model="modelo-1")
            )
        finally:
            await adapter.close()
        assert response.ok is False
        assert response.error_kind == "network"
        assert "timed out" in response.error.lower() or "timeout" in response.error.lower()


class TestDefaultBaseUrlsAndAvailability:
    def test_cloud_provider_available_with_only_api_key(self, env):
        for provider_type in ("openai", "anthropic", "gemini"):
            env.registry.upsert_config(
                {
                    "name": f"def-{provider_type}",
                    "type": provider_type,
                    "api_key": "clave-de-prueba-123",
                    "models": [{"id": "modelo-1"}],
                }
            )
            adapter = build_adapter(
                env.registry.get_config(f"def-{provider_type}"), env.secrets
            )
            assert adapter.base_url() == DEFAULT_BASE_URLS[provider_type]
            assert adapter.available() is True

    def test_cloud_provider_without_key_is_unavailable(self, env):
        for provider_type in ("openai", "anthropic", "gemini"):
            env.registry.upsert_config(
                {"name": f"sin-{provider_type}", "type": provider_type}
            )
            adapter = build_adapter(
                env.registry.get_config(f"sin-{provider_type}"), env.secrets
            )
            assert adapter.available() is False

    def test_ollama_available_by_default_without_base_url_or_key(self, env):
        env.registry.upsert_config({"name": "local", "type": "ollama"})
        adapter = build_adapter(env.registry.get_config("local"), env.secrets)
        assert adapter.base_url() == "http://127.0.0.1:11434"
        assert adapter.available() is True
        status = env.registry.status()[0]
        assert status["available"] is True
        assert status["base_url"] == "http://127.0.0.1:11434"
