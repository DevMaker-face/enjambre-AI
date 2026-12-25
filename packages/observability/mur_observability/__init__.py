"""mur_observability — eventos de actividad, incidentes, métricas y logging.

Cada servicio del nodo publica actividad (feed de la UI) e incidentes
(security/protocol/provider/task/governance). Ningún secreto se registra:
los handlers de logging deben usar mur_security.secrets_store.mask_secret.
"""

from mur_observability.logging_setup import JsonLineFormatter, configure_logging
from mur_observability.models import (
    INCIDENT_GOVERNANCE,
    INCIDENT_PROTOCOL,
    INCIDENT_PROVIDER,
    INCIDENT_SECURITY,
    INCIDENT_TASK,
    SEV_CRITICAL,
    SEV_ERROR,
    SEV_INFO,
    SEV_WARNING,
    ActivityEvent,
    Incident,
)
from mur_observability.service import (
    TOPIC_ACTIVITY,
    TOPIC_INCIDENT,
    MetricsRegistry,
    ObservabilityService,
)

__all__ = [
    "ObservabilityService",
    "MetricsRegistry",
    "ActivityEvent",
    "Incident",
    "TOPIC_ACTIVITY",
    "TOPIC_INCIDENT",
    "configure_logging",
    "JsonLineFormatter",
    "INCIDENT_SECURITY",
    "INCIDENT_PROTOCOL",
    "INCIDENT_PROVIDER",
    "INCIDENT_TASK",
    "INCIDENT_GOVERNANCE",
    "SEV_INFO",
    "SEV_WARNING",
    "SEV_ERROR",
    "SEV_CRITICAL",
]