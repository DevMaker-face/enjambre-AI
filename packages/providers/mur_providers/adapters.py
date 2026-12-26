"""Adaptadores de proveedores de IA.

Interfaz común (``ProviderAdapter``) para OpenAI, Anthropic, Gemini,
Ollama (modelos locales) y un simulador determinista reservado a pruebas
automatizadas (identificado claramente como tal en cada respuesta).

Ninguna llamada específica de proveedor se implementa fuera de esta capa:
la lógica de cooperación y cognición sólo consume la interfaz común.
"""

from __future__ import annotations

import hashlib
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from mur_kernel.clock import iso, utcnow
from mur_kernel.errors import ProviderUnavailable
from mur_providers.models import (
    PRIVACY_CLOUD,
    PRIVACY_LOCAL,
    TYPE_ANTHROPIC,
    TYPE_GEMINI,
    TYPE_OLLAMA,
    TYPE_OPENAI,
    TYPE_SIMULATOR,
)
from mur_security.secrets_store import SecretsStore, mask_secret


@dataclass
class CompletionRequest:
    prompt: str
    system: str = ""
    model: str = ""
    max_tokens: int = 512
    temperature: float = 0.7
    task_type: str = ""
    task_id: str = ""
    privacy_tier_required: str = ""  # "local" restringe a proveedores locales
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompletionResponse:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    error: str = ""
    error_kind: str = ""  # auth | rate_limit | network | server | invalid | unavailable
    latency_ms: int = 0
    units_used: int = 0
    simulated: bool = False


def estimate_units(prompt: str, model_cost: float = 1.0) -> int:
    """Estimación simple de unidades de costo: ~4 caracteres por token."""
    import math

    return max(1, math.ceil(len(prompt) / 4000) * max(1, int(model_cost)))


def describe_network_error(exc: Exception) -> str:
    """Texto legible; algunas excepciones httpx (timeouts) no traen mensaje."""
    detail = str(exc).strip()
    return f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__


# Endpoint oficial por defecto de cada proveedor cloud: si el operador no
# indica ``base_url``, basta con configurar la clave API (o su variable de
# entorno) para usar el proveedor.
DEFAULT_BASE_URLS: dict[str, str] = {
    TYPE_OPENAI: "https://api.openai.com/v1",
    TYPE_ANTHROPIC: "https://api.anthropic.com",
    TYPE_GEMINI: "https://generativelanguage.googleapis.com",
    TYPE_OLLAMA: "http://127.0.0.1:11434",
}


class ProviderAdapter(ABC):
    """Contrato común de proveedor."""

    type_name: str = ""

    def __init__(self, config: dict[str, Any], secrets: SecretsStore) -> None:
        self._config = config
        self._secrets = secrets
        self._client: httpx.AsyncClient | None = None

    @property
    def name(self) -> str:
        return str(self._config.get("name", ""))

    @property
    def privacy_tier(self) -> str:
        return str(self._config.get("privacy_tier", PRIVACY_CLOUD))

    @property
    def priority(self) -> int:
        return int(self._config.get("priority", 100))

    @property
    def models(self) -> list[dict[str, Any]]:
        return list(self._config.get("models", []))

    def api_key(self) -> str:
        return (
            self._secrets.get(
                str(self._config.get("secret_name", "")),
                env_var=str(self._config.get("api_key_env", "")) or None,
            )
            or ""
        )

    def base_url(self) -> str:
        """URL base efectiva: la configurada o el endpoint oficial del tipo."""
        return str(
            self._config.get("base_url")
            or DEFAULT_BASE_URLS.get(self.type_name, "")
        )

    def request_timeout(self) -> float:
        """Tiempo máximo por petición HTTP (configurable en ``extra``)."""
        extra = self._config.get("extra") or {}
        raw = self._config.get("timeout_seconds", extra.get("timeout_seconds", 60.0))
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = 60.0
        return max(1.0, min(value, 600.0))

    def has_key(self) -> bool:
        return bool(self.api_key())

    def available(self) -> bool:
        """Disponible sin hacer red: configuración completa y credencial presente."""
        if not self._config.get("enabled", True):
            return False
        if self.type_name in (TYPE_OPENAI, TYPE_ANTHROPIC, TYPE_GEMINI):
            return bool(self.base_url()) and self.has_key()
        if self.type_name == TYPE_OLLAMA:
            return bool(self.base_url())
        if self.type_name == TYPE_SIMULATOR:
            return True
        return False

    def status_dict(self) -> dict[str, Any]:
        key = self.api_key()
        return {
            "name": self.name,
            "type": self.type_name,
            "enabled": bool(self._config.get("enabled", True)),
            "available": self.available(),
            "privacy_tier": self.privacy_tier,
            "priority": self.priority,
            "base_url": self.base_url(),
            "timeout_seconds": self.request_timeout(),
            "api_key": mask_secret(key) if key else "",
            "models": [m.get("id", "") for m in self.models],
        }

    def model_cost(self, model_id: str) -> float:
        for model in self.models:
            if model.get("id") == model_id:
                return float(model.get("cost_units", 1.0))
        return 1.0

    @staticmethod
    def _http_error_detail(response: httpx.Response) -> str:
        """Mensaje de error legible incluido el cuerpo del proveedor.

        Los proveedores devuelven el motivo real en el JSON (p. ej.
        ``{"error": {"message": "The model `x` does not exist or you do not
        have access to it."}}``); sin extraerlo, la prueba sólo mostraría
        ``HTTP 400`` y resultaría imposible diagnosticar un modelo
        inexistente o sin acceso.
        """
        try:
            data = response.json()
        except Exception:  # noqa: BLE001 - cuerpo no JSON o vacío
            return f"HTTP {response.status_code}"
        if not isinstance(data, dict):
            return f"HTTP {response.status_code}"
        error = data.get("error")
        if isinstance(error, dict):
            message = str(error.get("message") or "").strip()
            if message:
                return f"HTTP {response.status_code}: {message[:300]}"
        elif isinstance(error, str) and error.strip():
            return f"HTTP {response.status_code}: {error.strip()[:300]}"
        message = str(data.get("message") or "").strip()
        if message:
            return f"HTTP {response.status_code}: {message[:300]}"
        return f"HTTP {response.status_code}"

    # ------------------------------------------------------------------ descubrimiento de modelos
    CAP_TEXT = "text"        # generación de texto / chat
    CAP_CODE = "code"        # generación de código
    CAP_EMBEDDING = "embedding"  # embeddings / vectores
    CAP_IMAGE = "image"      # generación / edición de imágenes
    CAP_AUDIO = "audio"      # audio / voz

    # Mapeo de tipo de tarea a capacidades requeridas por el modelo.
    TASK_CAPABILITIES: dict[str, set[str]] = {
        "summarization": {CAP_TEXT},
        "translation": {CAP_TEXT},
        "review": {CAP_TEXT},
        "coding": {CAP_CODE},
        "embedding": {CAP_EMBEDDING},
        "image_generation": {CAP_IMAGE},
        "general": {CAP_TEXT},
    }

    def model_capabilities(self, model_id: str) -> set[str]:
        """Devuelve las capacidades declaradas de un modelo (vacías si se desconoce)."""
        for model in self.models:
            if model.get("id") == model_id:
                tags = model.get("tags", []) or []
                caps = set(tags)
                # Mapeo de tags de tarea a capacidades canónicas.
                task_to_cap = {
                    "general": self.CAP_TEXT,
                    "summarization": self.CAP_TEXT,
                    "translation": self.CAP_TEXT,
                    "review": self.CAP_TEXT,
                    "coding": self.CAP_CODE,
                    "embedding": self.CAP_EMBEDDING,
                    "image_generation": self.CAP_IMAGE,
                }
                for tag, cap in task_to_cap.items():
                    if tag in caps:
                        caps.add(cap)
                # Heurística por nombre si no hay capacidades aún.
                if not caps:
                    caps = self._infer_capabilities_from_name(model_id)
                return caps
        return set()

    def _infer_capabilities_from_name(self, model_id: str) -> set[str]:
        """Infere capacidades a partir del nombre del modelo."""
        name = model_id.lower()
        caps: set[str] = set()
        if any(k in name for k in ("embed",)):
            caps.add(self.CAP_EMBEDDING)
        if any(k in name for k in ("dall-e", "midjourney", "stable-diffusion", "imagen")):
            caps.add(self.CAP_IMAGE)
        if any(k in name for k in ("whisper", "tts", "tts-", "audio")):
            caps.add(self.CAP_AUDIO)
        if any(k in name for k in ("code", "codestral", "deepseek-coder")):
            caps.add(self.CAP_CODE)
        if not caps:
            # Por defecto se asume generación de texto.
            caps.add(self.CAP_TEXT)
        return caps

    async def discover_models(self) -> list[dict[str, Any]]:
        """Descubre los modelos disponibles en el proveedor remoto.

        La implementación base devuelve los modelos ya configurados
        (sin llamada de red). Los adaptadores con endpoint /models
        pueden sobrescribir este método para consultar al proveedor.
        """
        return list(self.models)

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.request_timeout())
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @abstractmethod
    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        """Ejecuta una completación; nunca lanza: reporta ok/error_kind."""


class SimulatorAdapter(ProviderAdapter):
    """SIMULADOR determinista para pruebas automatizadas.

    No realiza llamadas de red. Cada respuesta lleva la marca ``[SIM]``
    y un hash del prompt, de modo que los resultados son verificables y
    distinguibles de proveedores reales.
    """

    type_name = TYPE_SIMULATOR

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        started = time.monotonic()
        model = req.model or (self.models[0].get("id", "sim-default") if self.models else "sim-default")
        prompt_hash = hashlib.sha256(req.prompt.encode("utf-8")).hexdigest()[:16]
        if req.prompt.startswith("ECHO:"):
            text = req.prompt[len("ECHO:") :].strip()
        else:
            text = (
                f"[SIM|{model}] tarea={req.task_type or 'general'} "
                f"prompt={prompt_hash} system={len(req.system)}"
            )
        return CompletionResponse(
            ok=True,
            text=text,
            provider=self.name,
            model=model,
            latency_ms=int((time.monotonic() - started) * 1000),
            units_used=estimate_units(req.prompt, self.model_cost(model)),
            simulated=True,
        )


class OpenAIAdapter(ProviderAdapter):
    type_name = TYPE_OPENAI

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        model = req.model or (self.models[0].get("id") if self.models else "gpt-4o-mini")
        if not model:
            return CompletionResponse(ok=False, error="sin modelo configurado", error_kind="invalid", provider=self.name)
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
        }
        started = time.monotonic()
        try:
            response = await self._http().post(
                f"{self.base_url().rstrip('/')}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key()}"},
            )
        except httpx.HTTPError as exc:
            return self._network_error(exc, model, started)
        if response.status_code in (401, 403):
            return CompletionResponse(ok=False, error="autenticación rechazada", error_kind="auth", provider=self.name, model=model)
        if response.status_code == 429:
            return CompletionResponse(ok=False, error="límite de tasa del proveedor", error_kind="rate_limit", provider=self.name, model=model)
        if response.status_code >= 500:
            return CompletionResponse(ok=False, error=f"error del servidor {response.status_code}", error_kind="server", provider=self.name, model=model)
        if not response.is_success:
            return CompletionResponse(ok=False, error=self._http_error_detail(response), error_kind="invalid", provider=self.name, model=model)
        data = response.json()
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return CompletionResponse(ok=False, error="respuesta con formato inesperado", error_kind="invalid", provider=self.name, model=model)
        usage = data.get("usage", {})
        units = estimate_units(req.prompt, self.model_cost(model))
        if usage.get("total_tokens"):
            units = max(1, usage["total_tokens"] // 1000)
        return CompletionResponse(
            ok=True,
            text=text,
            provider=self.name,
            model=model,
            latency_ms=int((time.monotonic() - started) * 1000),
            units_used=units,
        )

    def _network_error(self, exc: Exception, model: str, started: float) -> CompletionResponse:
        return CompletionResponse(
            ok=False,
            error=f"error de red: {describe_network_error(exc)}",
            error_kind="network",
            provider=self.name,
            model=model,
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    async def discover_models(self) -> list[dict[str, Any]]:
        """Consulta GET /v1/models de OpenAI (o endpoint compatible, ej. NVIDIA NIM)."""
        try:
            response = await self._http().get(
                f"{self.base_url().rstrip('/')}/models",
                headers={"Authorization": f"Bearer {self.api_key()}"},
            )
        except httpx.HTTPError:
            return list(self.models)
        if not response.is_success:
            return list(self.models)
        data = response.json()
        discovered: list[dict[str, Any]] = []
        for item in data.get("data", []):
            model_id = item.get("id", "")
            if not model_id:
                continue
            discovered.append(
                {
                    "id": model_id,
                    "tags": ["text"],
                    "cost_units": 1,
                    "owned_by": item.get("owned_by", ""),
                }
            )
        return discovered or list(self.models)


class AnthropicAdapter(ProviderAdapter):
    type_name = TYPE_ANTHROPIC

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        model = req.model or (self.models[0].get("id") if self.models else "claude-3-5-haiku-latest")
        if not model:
            return CompletionResponse(ok=False, error="sin modelo configurado", error_kind="invalid", provider=self.name)
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "messages": [{"role": "user", "content": req.prompt}],
        }
        if req.system:
            payload["system"] = req.system
        started = time.monotonic()
        try:
            response = await self._http().post(
                f"{self.base_url().rstrip('/')}/v1/messages",
                json=payload,
                headers={
                    "x-api-key": self.api_key(),
                    "anthropic-version": "2023-06-01",
                },
            )
        except httpx.HTTPError as exc:
            return CompletionResponse(ok=False, error=f"error de red: {describe_network_error(exc)}", error_kind="network", provider=self.name, model=model)
        if response.status_code in (401, 403):
            return CompletionResponse(ok=False, error="autenticación rechazada", error_kind="auth", provider=self.name, model=model)
        if response.status_code == 429:
            return CompletionResponse(ok=False, error="límite de tasa del proveedor", error_kind="rate_limit", provider=self.name, model=model)
        if response.status_code >= 500:
            return CompletionResponse(ok=False, error=f"error del servidor {response.status_code}", error_kind="server", provider=self.name, model=model)
        if not response.is_success:
            return CompletionResponse(ok=False, error=self._http_error_detail(response), error_kind="invalid", provider=self.name, model=model)
        data = response.json()
        try:
            text = "".join(
                block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"
            )
        except (KeyError, TypeError):
            return CompletionResponse(ok=False, error="respuesta con formato inesperado", error_kind="invalid", provider=self.name, model=model)
        if not text:
            return CompletionResponse(ok=False, error="respuesta vacía", error_kind="invalid", provider=self.name, model=model)
        return CompletionResponse(
            ok=True,
            text=text,
            provider=self.name,
            model=model,
            latency_ms=int((time.monotonic() - started) * 1000),
            units_used=estimate_units(req.prompt, self.model_cost(model)),
        )

    async def discover_models(self) -> list[dict[str, Any]]:
        """Anthropic no expone endpoint /models público; devuelve los
        configurados con capacidades inferidas por nombre."""
        return list(self.models)


class GeminiAdapter(ProviderAdapter):
    type_name = TYPE_GEMINI

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        model = req.model or (self.models[0].get("id") if self.models else "gemini-1.5-flash")
        if not model:
            return CompletionResponse(ok=False, error="sin modelo configurado", error_kind="invalid", provider=self.name)
        url = (
            f"{self.base_url().rstrip('/')}/v1beta/models/"
            f"{model}:generateContent"
        )
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": req.prompt}]}],
            "generationConfig": {
                "maxOutputTokens": req.max_tokens,
                "temperature": req.temperature,
            },
        }
        if req.system:
            payload["systemInstruction"] = {"parts": [{"text": req.system}]}
        started = time.monotonic()
        try:
            response = await self._http().post(
                url,
                json=payload,
                headers={"x-goog-api-key": self.api_key()},
            )
        except httpx.HTTPError as exc:
            return CompletionResponse(ok=False, error=f"error de red: {describe_network_error(exc)}", error_kind="network", provider=self.name, model=model)
        if response.status_code in (401, 403):
            return CompletionResponse(ok=False, error="autenticación rechazada", error_kind="auth", provider=self.name, model=model)
        if response.status_code == 429:
            return CompletionResponse(ok=False, error="límite de tasa del proveedor", error_kind="rate_limit", provider=self.name, model=model)
        if response.status_code >= 500:
            return CompletionResponse(ok=False, error=f"error del servidor {response.status_code}", error_kind="server", provider=self.name, model=model)
        if not response.is_success:
            return CompletionResponse(ok=False, error=self._http_error_detail(response), error_kind="invalid", provider=self.name, model=model)
        data = response.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            return CompletionResponse(ok=False, error="respuesta con formato inesperado", error_kind="invalid", provider=self.name, model=model)
        if not text:
            return CompletionResponse(ok=False, error="respuesta vacía", error_kind="invalid", provider=self.name, model=model)
        return CompletionResponse(
            ok=True,
            text=text,
            provider=self.name,
            model=model,
            latency_ms=int((time.monotonic() - started) * 1000),
            units_used=estimate_units(req.prompt, self.model_cost(model)),
        )

    async def discover_models(self) -> list[dict[str, Any]]:
        """Consulta GET /v1beta/models de Gemini (requiere key en query)."""
        try:
            response = await self._http().get(
                f"{self.base_url().rstrip('/')}/v1beta/models",
                params={"key": self.api_key()},
            )
        except httpx.HTTPError:
            return list(self.models)
        if not response.is_success:
            return list(self.models)
        data = response.json()
        discovered: list[dict[str, Any]] = []
        for item in data.get("models", []):
            model_id = item.get("name", "").replace("models/", "")
            if not model_id:
                continue
            discovered.append(
                {
                    "id": model_id,
                    "tags": ["text"],
                    "cost_units": 1,
                }
            )
        return discovered or list(self.models)


class OllamaAdapter(ProviderAdapter):
    """Modelos locales compatibles con Ollama (sin clave API)."""

    type_name = TYPE_OLLAMA

    @property
    def privacy_tier(self) -> str:
        return PRIVACY_LOCAL

    def _base(self) -> str:
        return self.base_url().rstrip("/")

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        model = req.model or (self.models[0].get("id") if self.models else "llama3.2")
        if not model:
            return CompletionResponse(ok=False, error="sin modelo configurado", error_kind="invalid", provider=self.name)
        messages = []
        if req.system:
            messages.append({"role": "system", "content": req.system})
        messages.append({"role": "user", "content": req.prompt})
        started = time.monotonic()
        try:
            response = await self._http().post(
                f"{self._base()}/api/chat",
                json={
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "options": {"temperature": req.temperature},
                },
            )
        except httpx.HTTPError as exc:
            return CompletionResponse(ok=False, error=f"error de red: {describe_network_error(exc)}", error_kind="network", provider=self.name, model=model)
        if response.status_code in (401, 403):
            return CompletionResponse(ok=False, error="autenticación rechazada", error_kind="auth", provider=self.name, model=model)
        if response.status_code == 429:
            return CompletionResponse(ok=False, error="límite de tasa del proveedor", error_kind="rate_limit", provider=self.name, model=model)
        if response.status_code >= 500:
            return CompletionResponse(ok=False, error=f"error del servidor {response.status_code}", error_kind="server", provider=self.name, model=model)
        if not response.is_success:
            return CompletionResponse(ok=False, error=self._http_error_detail(response), error_kind="invalid", provider=self.name, model=model)
        data = response.json()
        text = (data.get("message") or {}).get("content", "")
        if not text:
            return CompletionResponse(ok=False, error="respuesta vacía", error_kind="invalid", provider=self.name, model=model)
        return CompletionResponse(
            ok=True,
            text=text,
            provider=self.name,
            model=model,
            latency_ms=int((time.monotonic() - started) * 1000),
            units_used=estimate_units(req.prompt, self.model_cost(model)),
        )

    async def discover_models(self) -> list[dict[str, Any]]:
        """Consulta GET /api/tags de Ollama."""
        try:
            response = await self._http().get(f"{self._base()}/api/tags")
        except httpx.HTTPError:
            return list(self.models)
        if not response.is_success:
            return list(self.models)
        data = response.json()
        discovered: list[dict[str, Any]] = []
        for item in data.get("models", []):
            model_id = item.get("name", "")
            if not model_id:
                continue
            discovered.append(
                {
                    "id": model_id,
                    "tags": ["text"],
                    "cost_units": 1,
                }
            )
        return discovered or list(self.models)


ADAPTER_TYPES: dict[str, type[ProviderAdapter]] = {
    TYPE_OPENAI: OpenAIAdapter,
    TYPE_ANTHROPIC: AnthropicAdapter,
    TYPE_GEMINI: GeminiAdapter,
    TYPE_OLLAMA: OllamaAdapter,
    TYPE_SIMULATOR: SimulatorAdapter,
}


def build_adapter(config: dict[str, Any], secrets: SecretsStore) -> ProviderAdapter:
    """Fábrica de adaptadores por tipo."""
    provider_type = config.get("type", "")
    adapter_cls = ADAPTER_TYPES.get(provider_type)
    if adapter_cls is None:
        raise ProviderUnavailable(f"tipo de proveedor desconocido: {provider_type}")
    return adapter_cls(config, secrets)