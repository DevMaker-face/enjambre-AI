"""Modelos de configuración de proveedores y contabilidad de uso.

Las claves API NUNCA se almacenan aquí: sólo el nombre de la variable de
entorno (``api_key_env``) o del secreto en el almacén local
(``secret_name``). Los secretos viven en variables de entorno o en
``secrets.json`` (0600) del data_dir.
"""

from sqlalchemy import JSON, Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

TYPE_OPENAI = "openai"
TYPE_ANTHROPIC = "anthropic"
TYPE_GEMINI = "gemini"
TYPE_OLLAMA = "ollama"
TYPE_SIMULATOR = "simulator"
PROVIDER_TYPES = (TYPE_OPENAI, TYPE_ANTHROPIC, TYPE_GEMINI, TYPE_OLLAMA, TYPE_SIMULATOR)

PRIVACY_LOCAL = "local"
PRIVACY_CLOUD = "cloud"


class ProviderConfig(Base):
    __tablename__ = "provider_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    type: Mapped[str] = mapped_column(String(16))
    base_url: Mapped[str] = mapped_column(String(255), default="")
    api_key_env: Mapped[str] = mapped_column(String(120), default="")
    secret_name: Mapped[str] = mapped_column(String(120), default="")
    models: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    privacy_tier: Mapped[str] = mapped_column(String(16), default=PRIVACY_CLOUD)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default="")
    updated_at: Mapped[str] = mapped_column(String(40), default="")


class UsageRecord(Base):
    """Registro de consumo para presupuestos e incidentes."""

    __tablename__ = "provider_usage"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ts: Mapped[str] = mapped_column(String(40), index=True)
    provider_name: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(120), default="")
    task_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    units: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(String(500), default="")