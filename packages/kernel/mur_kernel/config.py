"""Utilidades de configuración: JSON atómico y permisos de archivo."""

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path: Path, default: Any = None) -> Any:
    """Carga JSON; devuelve `default` si el archivo no existe."""
    path = Path(path)
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json_atomic(path: Path, data: Any) -> None:
    """Escribe JSON de forma atómica (archivo temporal + replace)."""
    path = Path(path)
    ensure_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def restrict_file_permissions(path: Path) -> None:
    """Restringe el archivo a propietario (0600) en POSIX; best-effort en Windows."""
    path = Path(path)
    try:
        os.chmod(path, 0o600)
    except (OSError, NotImplementedError):
        pass