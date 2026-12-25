"""Políticas de actuación: valores por defecto seguros y validación.

Jerarquía (sección 16): restricciones de seguridad (límites duros en
código) > permisos del usuario > políticas del MUR > acuerdos de
colaboración > preferencias operativas. Una política solo puede APRETAR
respecto de los límites duros; ningún acuerdo entre MURs puede anularla.
"""

from typing import Any

from mur_kernel.errors import GovernanceDenied

# Límites duros de seguridad: ninguna política puede excederlos.
HARD_LIMITS: dict[str, int] = {
    "max_collab_participants": 3,  # MVP: máximo tres MURs por colaboración
    "max_delegation_depth": 2,  # profundidad máxima absoluta de delegación
}

# Tipos y rangos de cada clave de política.
_POLICY_SCHEMA: dict[str, dict[str, Any]] = {
    "auto_accept_connections": {"type": bool},
    "auto_accept_collabs": {"type": bool},
    "auto_accept_knowledge": {"type": bool},
    "max_collab_participants": {"type": int, "min": 2, "hard_max": "max_collab_participants"},
    "max_delegation_depth": {"type": int, "min": 0, "hard_max": "max_delegation_depth"},
    "task_budget_units": {"type": int, "min": 1, "max": 1_000_000},
    "daily_budget_units": {"type": int, "min": 1, "max": 10_000_000},
    "allow_tool_execution": {"type": bool},
    "allowed_tools": {"type": list},
    "allow_presentations": {"type": bool},
    "allow_mdns": {"type": bool},
    "privacy_default": {"type": str, "choices": ("PRIVATE", "SHARED", "PUBLIC")},
    "max_message_bytes": {"type": int, "min": 1024, "max": 4 * 1024 * 1024},
    "rate_limit_messages_per_min": {"type": int, "min": 1, "max": 10_000},
    "require_capability_match": {"type": bool},
}

DEFAULT_POLICY: dict[str, Any] = {
    "auto_accept_connections": False,
    "auto_accept_collabs": False,
    "auto_accept_knowledge": False,
    "max_collab_participants": HARD_LIMITS["max_collab_participants"],
    "max_delegation_depth": 1,
    "task_budget_units": 50,
    "daily_budget_units": 500,
    "allow_tool_execution": True,
    "allowed_tools": ["echo", "text_stats", "knowledge_search", "memory_search"],
    "allow_presentations": True,
    "allow_mdns": True,
    "privacy_default": "PRIVATE",
    "max_message_bytes": 262144,
    "rate_limit_messages_per_min": 60,
    "require_capability_match": True,
}


def validate_changes(changes: dict[str, Any]) -> dict[str, Any]:
    """Valida y acota cambios de política; lanza GovernanceDenied si no son válidos."""
    validated: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in _POLICY_SCHEMA:
            raise GovernanceDenied(f"clave de política desconocida: {key}")
        schema = _POLICY_SCHEMA[key]
        expected = schema["type"]
        if expected is list:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise GovernanceDenied(f"la política '{key}' debe ser una lista de strings")
            validated[key] = list(value)
            continue
        if not isinstance(value, expected) or isinstance(value, bool) is not (expected is bool):
            raise GovernanceDenied(f"la política '{key}' debe ser de tipo {expected.__name__}")
        if "choices" in schema and value not in schema["choices"]:
            raise GovernanceDenied(f"valor inválido para '{key}': opciones {schema['choices']}")
        if "min" in schema:
            value = max(value, schema["min"])
        if "max" in schema:
            value = min(value, schema["max"])
        if "hard_max" in schema:
            value = min(value, HARD_LIMITS[schema["hard_max"]])
        validated[key] = value
    return validated


class Policy:
    """Política efectiva de un MUR (valores por defecto + cambios persistidos)."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        merged = dict(DEFAULT_POLICY)
        if data:
            merged.update(validate_changes(data))
        self._data = merged

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        return dict(self._data)

    def apply(self, changes: dict[str, Any]) -> "Policy":
        """Devuelve una nueva política con los cambios validados aplicados."""
        merged = dict(self._data)
        merged.update(validate_changes(changes))
        return Policy(merged)