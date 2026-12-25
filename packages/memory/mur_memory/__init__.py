"""mur_memory — memoria individual persistente de cada MUR.

Cinco categorías (identidad, social, episódica, operativa, conocimiento),
niveles de privacidad con PRIVATE como valor por defecto innegociable,
política de retención y búsqueda local (FTS5 con degradación a LIKE).

La memoria privada nunca se comparte automáticamente: todo contenido
compartible pasa por el filtro ``shareable()`` y por la gobernanza.
"""

from mur_memory.models import (
    CATEGORIES,
    CATEGORY_EPISODIC,
    CATEGORY_IDENTITY,
    CATEGORY_KNOWLEDGE,
    CATEGORY_OPERATIONAL,
    CATEGORY_SOCIAL,
    PRIVACY_LEVELS,
    PRIVACY_PRIVATE,
    PRIVACY_PUBLIC,
    PRIVACY_SHARED,
    RETENTION_FOREVER,
    RETENTION_LEVELS,
    RETENTION_SESSION,
    MemoryRecord,
)
from mur_memory.repository import MemoryRepository

__all__ = [
    "MemoryRecord",
    "MemoryRepository",
    "CATEGORIES",
    "CATEGORY_IDENTITY",
    "CATEGORY_SOCIAL",
    "CATEGORY_EPISODIC",
    "CATEGORY_OPERATIONAL",
    "CATEGORY_KNOWLEDGE",
    "PRIVACY_LEVELS",
    "PRIVACY_PRIVATE",
    "PRIVACY_SHARED",
    "PRIVACY_PUBLIC",
    "RETENTION_FOREVER",
    "RETENTION_SESSION",
    "RETENTION_LEVELS",
]