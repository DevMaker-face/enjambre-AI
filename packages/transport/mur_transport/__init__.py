"""mur_transport — protocolo de mensajería y transporte entre nodos.

WebSocket entre nodos con handshake de autenticación mutua (MUR-HS-V1) y
cifrado AEAD extremo a extremo. Entrega al menos una vez con ACK,
reintentos acotados, deduplicación por id (idempotencia), expiración,
límites de tamaño, rate limiting por par y reconexión con backoff.

Ninguna entidad depende del consentimiento remoto para terminar
unilateralmente una sesión (``close_peer`` / SESSION_CLOSE).
"""

from mur_transport.messages import (
    PROTOCOL_VERSION,
    SYSTEM_TYPES,
    TYPE_SPECS,
    Envelope,
    MessageType,
    build_envelope,
    parse_envelope,
)
from mur_transport.message_store import MessageStore
from mur_transport.models import MessageRecord
from mur_transport.transport import (
    Connector,
    DeliveryFailed,
    MurTransport,
    PeerConnection,
    TransportConfig,
    WebSocketLike,
    _default_connector,
)

__all__ = [
    "PROTOCOL_VERSION",
    "SYSTEM_TYPES",
    "TYPE_SPECS",
    "Envelope",
    "MessageType",
    "build_envelope",
    "parse_envelope",
    "MurTransport",
    "TransportConfig",
    "PeerConnection",
    "DeliveryFailed",
    "WebSocketLike",
    "Connector",
    "_default_connector",
    "MessageStore",
    "MessageRecord",
]