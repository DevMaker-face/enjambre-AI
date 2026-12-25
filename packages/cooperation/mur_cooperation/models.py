"""Modelo de sesiones de colaboración.

Una colaboración agrupa a los MURs que cooperan en un objetivo. Cada
nodo guarda su propia vista local (local-first): el coordinador y cada
ejecutor registran la misma ``collab_id`` con su rol.
"""

from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

COLLAB_ACTIVE = "ACTIVE"
COLLAB_COMPLETED = "COMPLETED"
COLLAB_FAILED = "FAILED"
COLLAB_CANCELLED = "CANCELLED"
COLLAB_STATES = (COLLAB_ACTIVE, COLLAB_COMPLETED, COLLAB_FAILED, COLLAB_CANCELLED)

ROLE_COORDINATOR = "coordinator"
ROLE_EXECUTOR = "executor"
ROLE_PARTICIPANT = "participant"


class CollabSession(Base):
    __tablename__ = "collab_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # collab_id
    goal_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    origin_mur_id: Mapped[str] = mapped_column(String(80), default="")
    coordinator_mur_id: Mapped[str] = mapped_column(String(80), default="", index=True)
    local_role: Mapped[str] = mapped_column(String(16), default=ROLE_PARTICIPANT)
    status: Mapped[str] = mapped_column(String(16), default=COLLAB_ACTIVE, index=True)
    participants: Mapped[list] = mapped_column(JSON, default=list)
    depth: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(String(500), default="")