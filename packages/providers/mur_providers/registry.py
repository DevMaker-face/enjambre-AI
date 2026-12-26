"""Registro de configuración de proveedores (sin secretos en claro)."""

from __future__ import annotations

from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import Conflict, NotFound
from mur_kernel.ids import new_uuid
from mur_providers.adapters import build_adapter
from mur_providers.models import PROVIDER_TYPES, ProviderConfig
from mur_security.secrets_store import SecretsStore, mask_secret


class ProviderRegistry:
    """CRUD de configuraciones de proveedor y construcción de adaptadores."""

    def __init__(self, uow: UnitOfWork, secrets: SecretsStore) -> None:
        self._uow = uow
        self._secrets = secrets

    @property
    def secrets(self) -> SecretsStore:
        return self._secrets

    def list_configs(self) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = session.query(ProviderConfig).order_by(
                ProviderConfig.priority, ProviderConfig.name
            ).all()
            return [self._to_dict(row) for row in rows]

    def get_config(self, name: str) -> dict[str, Any]:
        with self._uow.session() as session:
            row = (
                session.query(ProviderConfig)
                .filter(ProviderConfig.name == name)
                .one_or_none()
            )
            if row is None:
                raise NotFound(f"proveedor {name} inexistente")
            session.expunge(row)
            return self._to_dict(row)

    def upsert_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Crea o actualiza la configuración de un proveedor.

        Acepta ``api_key`` sólo en memoria: se delega al SecretsStore y
        nunca se persiste en la base de datos.
        """
        name = str(config.get("name", "")).strip()
        if not name:
            raise Conflict("el proveedor requiere nombre")
        provider_type = str(config.get("type", ""))
        if provider_type not in PROVIDER_TYPES:
            raise Conflict(f"tipo de proveedor desconocido: {provider_type}")
        api_key = config.pop("api_key", None)
        with self._uow.session() as session:
            row = (
                session.query(ProviderConfig)
                .filter(ProviderConfig.name == name)
                .one_or_none()
            )
            is_new = row is None
            if is_new:
                row = ProviderConfig(id=new_uuid(), name=name, created_at=iso(utcnow()))
                session.add(row)
            row.type = provider_type
            row.base_url = str(config.get("base_url", row.base_url or ""))
            row.api_key_env = str(config.get("api_key_env", row.api_key_env or ""))
            row.secret_name = row.secret_name or f"provider.{name}.key"
            if config.get("models") is not None:
                row.models = list(config["models"])
            row.enabled = bool(config.get("enabled", True if is_new else row.enabled))
            row.priority = int(
                config.get("priority", 100 if is_new else row.priority)
            )
            row.privacy_tier = str(
                config.get("privacy_tier", "cloud" if is_new else row.privacy_tier)
            )
            if config.get("extra") is not None:
                row.extra = dict(config["extra"])
            if config.get("timeout_seconds") is not None:
                extra = dict(row.extra or {})
                extra["timeout_seconds"] = config["timeout_seconds"]
                row.extra = extra
            row.updated_at = iso(utcnow())
            session.flush()
            result = self._to_dict(row)
            session.expunge(row)
        if api_key:
            self._secrets.set(result["secret_name"], str(api_key))
        return result

    def delete_config(self, name: str) -> None:
        with self._uow.session() as session:
            row = (
                session.query(ProviderConfig)
                .filter(ProviderConfig.name == name)
                .one_or_none()
            )
            if row is None:
                raise NotFound(f"proveedor {name} inexistente")
            secret_name = row.secret_name
            session.delete(row)
        self._secrets.delete(secret_name)

    def set_api_key(self, name: str, api_key: str) -> None:
        config = self.get_config(name)
        self._secrets.set(config["secret_name"], api_key)

    def clear_api_key(self, name: str) -> bool:
        config = self.get_config(name)
        return self._secrets.delete(config["secret_name"])

    def build_adapters(self) -> list[Any]:
        """Construye un adaptador por configuración (en orden de prioridad)."""
        adapters = []
        for config in self.list_configs():
            try:
                adapters.append(build_adapter(config, self._secrets))
            except Exception:  # noqa: BLE001 - configuración inválida: se omite
                continue
        return adapters

    def build_adapters_for(self, name: str) -> Any:
        """Construye el adaptador de un proveedor concreto (NotFound si no existe)."""
        config = self.get_config(name)
        return build_adapter(config, self._secrets)

    def status(self) -> list[dict[str, Any]]:
        """Estado de cada proveedor configurado (para la UI)."""
        result = []
        for config in self.list_configs():
            try:
                adapter = build_adapter(config, self._secrets)
                result.append(adapter.status_dict())
            except Exception as exc:  # noqa: BLE001
                result.append({**config, "available": False, "error": str(exc)})
        return result

    @staticmethod
    def _to_dict(row: ProviderConfig) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "type": row.type,
            "base_url": row.base_url,
            "api_key_env": row.api_key_env,
            "secret_name": row.secret_name,
            "models": row.models or [],
            "enabled": row.enabled,
            "priority": row.priority,
            "privacy_tier": row.privacy_tier,
            "extra": row.extra or {},
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }