"""Modelos de actividad e incidentes (solo lectura para el nodo local)."""

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

# Categorías de incidente
INCIDENT_SECURITY = "security"
INCIDENT_PROTOCOL = "protocol"
INCIDENT_PROVIDER = "provider"
INCIDENT_TASK = "task"
INCIDENT_GOVERNANCE = "governance"

# Severidades
SEV_INFO = "info"
SEV_WARNING = "warning"
SEV_ERROR = "error"
SEV_CRITICAL = "critical"


class ActivityEvent(Base):
    """Entrada del feed de actividad del MUR (UI: actividad reciente)."""

    __tablename__ = "activity_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ts: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(80), default="")
    peer: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Incident(Base):
    """Incidente de seguridad, protocolo, proveedor, tarea o gobernanza."""

    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ts: Mapped[str] = mapped_column(String(40), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True)
    actor: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)