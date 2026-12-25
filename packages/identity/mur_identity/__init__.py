"""mur_identity — identidad digital persistente de cada MUR.

Un MUR nace con: mur_id (derivado de su clave pública Ed25519), par de
claves (firma + acuerdo), perfil, capacidades e intereses. La identidad
sobrevive a reinicios, actualizaciones y reconexiones: vive en archivos
del data_dir (``identity.json`` público y ``keys.json`` privado, 0600).

La exportación/importación se hace mediante archivos cifrados con
passphrase (scrypt + AES-256-GCM). Las claves privadas nunca salen del
nodo sin ese cifrado y nunca aparecen en logs ni mensajes de red.
"""

from mur_identity.profile import (
    AVAILABILITY_OFFLINE,
    AVAILABILITY_ONLINE,
    PROTOCOL_VERSION,
    MurProfile,
)
from mur_identity.store import Identity, IdentityStore

__all__ = [
    "MurProfile",
    "Identity",
    "IdentityStore",
    "PROTOCOL_VERSION",
    "AVAILABILITY_ONLINE",
    "AVAILABILITY_OFFLINE",
]