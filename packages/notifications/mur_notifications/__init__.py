"""mur_notifications — notificaciones inteligentes y preferencias de usuario.

Gestiona la creación, listado, descarte y preferencias de notificaciones
dirigidas al usuario del MUR. Las conversaciones internas del enjambre
permanecen silenciosas; solo las notificaciones seleccionadas llegan al
usuario.

Categorías: contact_request, data_auth, direct_message, emergency,
help_request, centinela_alert, needs_match, trade_opportunity,
decision_required.

Estados: NEW, READ, DISMISSED, SILENCED, ARCHIVED.
"""

from mur_notifications.models import (
    DEFAULT_PREFERENCES,
    NOTIF_CATEGORIES,
    NOTIF_STATE_ARCHIVED,
    NOTIF_STATE_DISMISSED,
    NOTIF_STATE_NEW,
    NOTIF_STATE_READ,
    NOTIF_STATE_SILENCED,
    PREF_AUDIBLE_EMERGENCY,
    PREF_AUDIBLE_HELP,
    PREF_LANGUAGE,
    PREF_NOTIFY_CENTINELA,
    PREF_NOTIFY_CONTACT_REQUEST,
    PREF_NOTIFY_DATA_AUTH,
    PREF_NOTIFY_DECISION,
    PREF_NOTIFY_EMERGENCY,
    PREF_NOTIFY_HELP_REQUEST,
    PREF_NOTIFY_NEEDS_MATCH,
    PREF_NOTIFY_TRADE,
    PREF_SILENT_MODE,
    PREF_VOICE_ENABLED,
    PREF_VOICE_WHEN_USER_NEAR,
    Notification,
    UserPreference,
)
from mur_notifications.service import NotificationService

__all__ = [
    "NotificationService",
    "Notification",
    "UserPreference",
    "NOTIF_CATEGORIES",
    "NOTIF_STATE_NEW",
    "NOTIF_STATE_READ",
    "NOTIF_STATE_DISMISSED",
    "NOTIF_STATE_SILENCED",
    "NOTIF_STATE_ARCHIVED",
    "DEFAULT_PREFERENCES",
    "PREF_VOICE_ENABLED",
    "PREF_VOICE_WHEN_USER_NEAR",
    "PREF_SILENT_MODE",
    "PREF_NOTIFY_CONTACT_REQUEST",
    "PREF_NOTIFY_DATA_AUTH",
    "PREF_NOTIFY_DIRECT_MESSAGE",
    "PREF_NOTIFY_EMERGENCY",
    "PREF_NOTIFY_HELP_REQUEST",
    "PREF_NOTIFY_CENTINELA",
    "PREF_NOTIFY_NEEDS_MATCH",
    "PREF_NOTIFY_TRADE",
    "PREF_NOTIFY_DECISION",
    "PREF_AUDIBLE_EMERGENCY",
    "PREF_AUDIBLE_HELP",
    "PREF_LANGUAGE",
]