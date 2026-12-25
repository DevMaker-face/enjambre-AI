"""Modelo de conocimiento compartido con procedencia y permisos."""

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

SOURCE_CREATED = "created"
SOURCE_RECEIVED = "received"


class KnowledgeItem(Base):
    __tablename__ = "knowledge_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(8000), default="")
    author_mur_id: Mapped[str] = mapped_column(String(80), default="")
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    source: Mapped[str] = mapped_column(String(16), default=SOURCE_CREATED)
    created_at: Mapped[str] = mapped_column(String(40))


# ------------------------------------------------------------- tablón de necesidades
class BoardPost(Base):
    """Publicación en el tablón de necesidades y oportunidades.

    Un MUR puede publicar una necesidad, oferta de ayuda, servicio, intercambio,
    donación o compraventa. Otros MURs pueden descubrirla y evaluar compatibilidad.
    """

    __tablename__ = "board_posts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    post_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    author_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(4000), default="")
    category: Mapped[str] = mapped_column(String(32), index=True)  # need, offer, service, trade, donation, etc.
    location: Mapped[str] = mapped_column(String(200), default="")  # ubicación aproximada
    price: Mapped[str] = mapped_column(String(100), default="")     # precio o rango
    condition: Mapped[str] = mapped_column(String(100), default="") # estado del artículo
    tags: Mapped[list] = mapped_column(JSON, default=list)
    permissions: Mapped[list] = mapped_column(JSON, default=list)   # quién puede ver/responder
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class BoardMatch(Base):
    """Coincidencia entre una publicación y un MUR interesado."""

    __tablename__ = "board_matches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    post_id: Mapped[str] = mapped_column(String(40), index=True)
    matcher_mur_id: Mapped[str] = mapped_column(String(80), index=True)  # MUR que encontró la coincidencia
    matched_mur_id: Mapped[str] = mapped_column(String(80), index=True)  # MUR del autor de la publicación
    score: Mapped[int] = mapped_column(default=0)  # puntuación de coincidencia
    reason: Mapped[str] = mapped_column(String(500), default="")
    notified: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[str] = mapped_column(String(40))