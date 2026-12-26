"""Modelos de notificaciones inteligentes y preferencias de usuario.

Una notificación es un aviso dirigido al usuario del MUR, no una
conversación interna del enjambre. Las conversaciones entre MURs
permanecen silenciosas; solo las notificaciones seleccionadas llegan
al usuario.
"""

from sqlalchemy import JSON, Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

# Categorías de notificación
NOTIF_CONTACT_REQUEST = "contact_request"        # Solicitud de contacto entre personas
NOTIF_DATA_AUTH = "data_auth"                    # Solicitud de datos que requiere autorización
NOTIF_DIRECT_MESSAGE = "direct_message"          # Mensaje directo usuario a usuario
NOTIF_EMERGENCY = "emergency"                    # Emergencia
NOTIF_HELP_REQUEST = "help_request"              # Solicitud de ayuda
NOTIF_CENTINELA_ALERT = "centinela_alert"        # Situación anómala detectada por Centinela
NOTIF_NEEDS_MATCH = "needs_match"                # Coincidencia significativa en tablón de necesidades
NOTIF_TRADE_OPPORTUNITY = "trade_opportunity"    # Oportunidad de compraventa compatible
NOTIF_DECISION_REQUIRED = "decision_required"    # Decisión que requiere intervención del usuario
# Categorías generadas automáticamente por eventos del bus (colaboración y tareas).
NOTIF_COLLAB_ACCEPTED = "collab_accepted"        # Una colaboración fue aceptada
NOTIF_COLLAB_COMPLETED = "collab_completed"      # Una tarea delegada se completó y verificó
NOTIF_TASK_COMPLETED = "task_completed"          # Una tarea (objetivo) se completó
NOTIF_TASK_FAILED = "task_failed"                # Una tarea (objetivo) falló

NOTIF_CATEGORIES = (
    NOTIF_CONTACT_REQUEST,
    NOTIF_DATA_AUTH,
    NOTIF_DIRECT_MESSAGE,
    NOTIF_EMERGENCY,
    NOTIF_HELP_REQUEST,
    NOTIF_CENTINELA_ALERT,
    NOTIF_NEEDS_MATCH,
    NOTIF_TRADE_OPPORTUNITY,
    NOTIF_DECISION_REQUIRED,
    NOTIF_COLLAB_ACCEPTED,
    NOTIF_COLLAB_COMPLETED,
    NOTIF_TASK_COMPLETED,
    NOTIF_TASK_FAILED,
)

# Estados de notificación
NOTIF_STATE_NEW = "NEW"
NOTIF_STATE_READ = "READ"
NOTIF_STATE_DISMISSED = "DISMISSED"
NOTIF_STATE_SILENCED = "SILENCED"
NOTIF_STATE_ARCHIVED = "ARCHIVED"

NOTIF_STATES = (
    NOTIF_STATE_NEW,
    NOTIF_STATE_READ,
    NOTIF_STATE_DISMISSED,
    NOTIF_STATE_SILENCED,
    NOTIF_STATE_ARCHIVED,
)


class Notification(Base):
    """Notificación inteligente dirigida al usuario del MUR.

    Las notificaciones se generan cuando ocurre un evento que requiere
    la atención del usuario. Las conversaciones internas del enjambre
    no generan notificaciones automáticamente.
    """

    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    notification_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    source_mur_id: Mapped[str] = mapped_column(String(80), default="")
    source_type: Mapped[str] = mapped_column(String(32), default="")  # collab, knowledge, message, etc.
    source_id: Mapped[str] = mapped_column(String(40), default="")
    state: Mapped[str] = mapped_column(String(16), default=NOTIF_STATE_NEW, index=True)
    priority: Mapped[str] = mapped_column(String(16), default="normal")  # low, normal, high, critical
    audible: Mapped[bool] = mapped_column(default=False)  # Puede leerse en voz alta
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # Datos adicionales específicos de la categoría
    created_at: Mapped[str] = mapped_column(String(40), index=True)
    read_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    dismissed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class UserPreference(Base):
    """Preferencias de usuario para notificaciones y voz."""

    __tablename__ = "user_preferences"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[str] = mapped_column(String(40))


# Claves de preferencia conocidas
PREF_VOICE_ENABLED = "voice_enabled"           # Lectura audible habilitada
PREF_VOICE_WHEN_USER_NEAR = "voice_when_user_near"  # Leer cuando el usuario está cerca
PREF_SILENT_MODE = "silent_mode"               # Modo silencioso global
PREF_NOTIFY_CONTACT_REQUEST = "notify_contact_request"
PREF_NOTIFY_DATA_AUTH = "notify_data_auth"
PREF_NOTIFY_DIRECT_MESSAGE = "notify_direct_message"
PREF_NOTIFY_EMERGENCY = "notify_emergency"
PREF_NOTIFY_HELP_REQUEST = "notify_help_request"
PREF_NOTIFY_CENTINELA = "notify_centinela"
PREF_NOTIFY_NEEDS_MATCH = "notify_needs_match"
PREF_NOTIFY_TRADE = "notify_trade"
PREF_NOTIFY_DECISION = "notify_decision"
PREF_NOTIFY_COLLAB_ACCEPTED = "notify_collab_accepted"
PREF_NOTIFY_COLLAB_COMPLETED = "notify_collab_completed"
PREF_NOTIFY_TASK_COMPLETED = "notify_task_completed"
PREF_NOTIFY_TASK_FAILED = "notify_task_failed"
PREF_AUDIBLE_EMERGENCY = "audible_emergency"     # Siempre leer emergencias en voz alta
PREF_AUDIBLE_HELP = "audible_help"               # Leer solicitudes de ayuda en voz alta
PREF_LANGUAGE = "language"                       # Idioma para lectura audible

DEFAULT_PREFERENCES = {
    PREF_VOICE_ENABLED: "true",
    PREF_VOICE_WHEN_USER_NEAR: "true",
    PREF_SILENT_MODE: "false",
    PREF_NOTIFY_CONTACT_REQUEST: "true",
    PREF_NOTIFY_DATA_AUTH: "true",
    PREF_NOTIFY_DIRECT_MESSAGE: "true",
    PREF_NOTIFY_EMERGENCY: "true",
    PREF_NOTIFY_HELP_REQUEST: "true",
    PREF_NOTIFY_CENTINELA: "true",
    PREF_NOTIFY_NEEDS_MATCH: "true",
    PREF_NOTIFY_TRADE: "true",
    PREF_NOTIFY_DECISION: "true",
    PREF_NOTIFY_COLLAB_ACCEPTED: "true",
    PREF_NOTIFY_COLLAB_COMPLETED: "true",
    PREF_NOTIFY_TASK_COMPLETED: "true",
    PREF_NOTIFY_TASK_FAILED: "true",
    PREF_AUDIBLE_EMERGENCY: "true",
    PREF_AUDIBLE_HELP: "false",
    PREF_LANGUAGE: "es",
}