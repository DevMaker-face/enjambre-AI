"""mur_providers — sistema multiproveedor de IA.

Interfaz común de proveedor (OpenAI, Anthropic, Gemini, Ollama local y
simulador determinista para pruebas), registro de configuraciones sin
secretos en claro, enrutamiento inteligente por tarea/privacidad/costo/
presupuesto y recuperación ante fallos con clasificación, circuit
breaker y failover acotado.

Las claves API son secretos: viven en variables de entorno o en el
almacén local (0600); nunca se transmiten entre MUR ni se registran.
"""

from mur_providers.adapters import (
    ADAPTER_TYPES,
    AnthropicAdapter,
    CompletionRequest,
    CompletionResponse,
    GeminiAdapter,
    OllamaAdapter,
    OpenAIAdapter,
    ProviderAdapter,
    SimulatorAdapter,
    build_adapter,
    estimate_units,
)
from mur_providers.budget import BudgetService
from mur_providers.models import (
    PRIVACY_CLOUD,
    PRIVACY_LOCAL,
    PROVIDER_TYPES,
    TYPE_ANTHROPIC,
    TYPE_GEMINI,
    TYPE_OLLAMA,
    TYPE_OPENAI,
    TYPE_SIMULATOR,
    ProviderConfig,
    UsageRecord,
)
from mur_providers.registry import ProviderRegistry
from mur_providers.router import MAX_FAILOVERS, ModelRouter, RoutingDecision

__all__ = [
    "ProviderAdapter",
    "CompletionRequest",
    "CompletionResponse",
    "OpenAIAdapter",
    "AnthropicAdapter",
    "GeminiAdapter",
    "OllamaAdapter",
    "SimulatorAdapter",
    "ADAPTER_TYPES",
    "build_adapter",
    "estimate_units",
    "ProviderRegistry",
    "ProviderConfig",
    "UsageRecord",
    "BudgetService",
    "ModelRouter",
    "RoutingDecision",
    "MAX_FAILOVERS",
    "PROVIDER_TYPES",
    "TYPE_OPENAI",
    "TYPE_ANTHROPIC",
    "TYPE_GEMINI",
    "TYPE_OLLAMA",
    "TYPE_SIMULATOR",
    "PRIVACY_LOCAL",
    "PRIVACY_CLOUD",
]