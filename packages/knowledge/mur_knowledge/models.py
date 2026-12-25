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