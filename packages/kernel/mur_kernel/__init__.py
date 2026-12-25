"""mur_kernel — núcleo compartido de MUR.

Contiene los primitivos transversales (identificadores, canonicalización
JSON, reloj UTC, configuración atómica, base de datos SQLAlchemy, bus de
eventos y jerarquía de errores) de los que depende el resto de paquetes.

Regla de dependencias: mur_kernel no importa ningún otro paquete mur_*.
"""

from mur_kernel.errors import (
    BudgetExceeded,
    Conflict,
    GovernanceDenied,
    MurError,
    NotFound,
    PeerBlocked,
    ProtocolError,
    ProviderUnavailable,
    SecurityError,
    TaskExpired,
    UnknownPeer,
)
from mur_kernel.ids import content_hash, fingerprint, mur_id_from_public_key, new_uuid
from mur_kernel.clock import iso, parse_iso, utcnow

__all__ = [
    "MurError",
    "SecurityError",
    "ProtocolError",
    "GovernanceDenied",
    "BudgetExceeded",
    "UnknownPeer",
    "PeerBlocked",
    "Conflict",
    "NotFound",
    "TaskExpired",
    "ProviderUnavailable",
    "new_uuid",
    "mur_id_from_public_key",
    "content_hash",
    "fingerprint",
    "utcnow",
    "iso",
    "parse_iso",
]