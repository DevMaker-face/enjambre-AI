"""mur_knowledge — conocimiento compartido con procedencia y permisos.

Los MURs pueden publicar procedimientos y resultados reutilizables; cada
elemento incluye procedencia, autoría y permisos (``use``,
``revalidate``, ``share``). El conocimiento recibido se reutiliza en la
ejecución de tareas con cita de su origen y se evalúa operativamente
(experiencias recuperadas y reutilizadas, no entrenamiento de modelos).
"""

from mur_knowledge.models import (
    BoardMatch,
    BoardPost,
    KnowledgeItem,
    SOURCE_CREATED,
    SOURCE_RECEIVED,
)
from mur_knowledge.service import KnowledgeService

__all__ = [
    "KnowledgeService",
    "KnowledgeItem",
    "BoardPost",
    "BoardMatch",
    "SOURCE_CREATED",
    "SOURCE_RECEIVED",
]