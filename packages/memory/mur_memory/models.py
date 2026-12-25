"""Modelo de memoria individual.

Categorías (sección 13 de la especificación):
- IDENTITY: información sobre sí mismo.
- SOCIAL: relaciones y experiencias con otros MURs.
- EPISODICA: eventos relevantes y resultados anteriores.
- OPERATIVA: contexto temporal de tareas activas.
- CONOCIMIENTO: información reutilizable (propia o compartida).

Niveles de privacidad:
- PRIVATE: nunca se comparte automáticamente (valor por defecto).
- SHARED: compartible con contactos dentro de alcance autorizado.
- PUBLIC: publicable.
"""

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

CATEGORY_IDENTITY = "IDENTITY"
CATEGORY_SOCIAL = "SOCIAL"
CATEGORY_EPISODIC = "EPISODIC"
CATEGORY_OPERATIONAL = "OPERATIONAL"
CATEGORY_KNOWLEDGE = "KNOWLEDGE"

CATEGORIES = (
    CATEGORY_IDENTITY,
    CATEGORY_SOCIAL,
    CATEGORY_EPISODIC,
    CATEGORY_OPERATIONAL,
    CATEGORY_KNOWLEDGE,
)

PRIVACY_PRIVATE = "PRIVATE"
PRIVACY_SHARED = "SHARED"
PRIVACY_PUBLIC = "PUBLIC"
PRIVACY_LEVELS = (PRIVACY_PRIVATE, PRIVACY_SHARED, PRIVACY_PUBLIC)

RETENTION_FOREVER = "FOREVER"
RETENTION_SESSION = "SESSION"  # solo memoria operativa de la sesión actual
RETENTION_LEVELS = (RETENTION_FOREVER, RETENTION_SESSION)


class MemoryRecord(Base):
    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    category: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[dict] = mapped_column(JSON, default=dict)
    text: Mapped[str] = mapped_column(Text, default="")  # texto indexable
    source_mur_id: Mapped[str] = mapped_column(String(80), default="")
    privacy: Mapped[str] = mapped_column(String(16), default=PRIVACY_PRIVATE, index=True)
    retention: Mapped[str] = mapped_column(String(16), default=RETENTION_FOREVER)
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)