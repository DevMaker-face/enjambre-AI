"""Almacén local de secretos (claves de API de proveedores).

Orden de resolución: primero la variable de entorno indicada (p. ej.
``MUR_PROVIDER_OPENAI_KEY``); si no existe, el archivo ``secrets.json``
del data_dir con permisos 0600 (best-effort en Windows).

Reglas duras: los secretos nunca se registran en logs, nunca se incluyen
en exportaciones de identidad y nunca se transmiten entre MUR.
"""

import os
from pathlib import Path

from mur_kernel.config import load_json, restrict_file_permissions, save_json_atomic
from mur_kernel.ids import fingerprint


class SecretsStore:
    """Clave-valor de secretos persistido en el data_dir de la instancia."""

    FILENAME = "secrets.json"

    def __init__(self, data_dir: Path) -> None:
        self._path = Path(data_dir) / self.FILENAME

    def _load(self) -> dict[str, str]:
        data = load_json(self._path, default={})
        return data if isinstance(data, dict) else {}

    def get(self, name: str, env_var: str | None = None) -> str | None:
        """Devuelve el secreto; primero entorno, luego archivo."""
        if env_var:
            value = os.environ.get(env_var)
            if value:
                return value
        return self._load().get(name)

    def set(self, name: str, value: str) -> None:
        data = self._load()
        data[name] = value
        save_json_atomic(self._path, data)
        restrict_file_permissions(self._path)

    def delete(self, name: str) -> bool:
        data = self._load()
        if name not in data:
            return False
        del data[name]
        save_json_atomic(self._path, data)
        return True

    def names(self) -> list[str]:
        """Nombres almacenados en el archivo (sin revelar valores)."""
        return sorted(self._load().keys())


def mask_secret(value: str | None) -> str:
    """Representación no sensible de un secreto para UI y logs."""
    if not value:
        return ""
    if len(value) <= 8:
        return "***"
    return f"***{fingerprint(value, 6)}"