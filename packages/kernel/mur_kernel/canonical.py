"""Serialización canónica JSON para firmas y derivación de claves.

Todo lo que se firma o se incluye en un transcript debe canonizarse con
estas funciones: claves ordenadas, sin espacios y UTF-8.
"""

import json
from typing import Any


def canonical_json(obj: Any) -> bytes:
    """Devuelve la representación canónica en bytes de `obj`."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def canonical_json_str(obj: Any) -> str:
    """Devuelve la representación canónica como str."""
    return canonical_json(obj).decode("utf-8")