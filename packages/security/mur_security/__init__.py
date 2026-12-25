"""mur_security — primitivas criptográficas y sesiones autenticadas.

Diseño (ADR-002, ver docs/adr/002-seguridad.md):

- Ed25519: identidad y firmas (nunca se reutiliza para cifrado).
- X25519: acuerdo de claves de sesión (claves separadas de las de firma).
- HKDF-SHA256: derivación de claves ligadas al transcript del handshake.
- AES-256-GCM: AEAD con nonce determinista ``prefijo_sesion || secuencia``.

El MVP usa X25519 estático-estático autenticado con firmas Ed25519: no
ofrece perfecta seguridad hacia delante (PFS); queda documentado en
docs/SECURITY.md junto al modelo de amenazas.
"""

from mur_security.primitives import (
    AeadBox,
    IdentityKeyMaterial,
    SessionKeyMaterial,
    b64d,
    b64e,
    derive_session_keys,
    ed25519_private_from_raw,
    ed25519_public_from_raw,
    generate_identity_keys,
    sign,
    verify,
    x25519_private_from_raw,
    x25519_public_from_raw,
    x25519_shared,
)
from mur_security.session import SecureSession
from mur_security.handshake import (
    HS_VERSION,
    build_hello,
    build_hello_ack,
    complete_initiator,
    complete_responder,
    cross_check_public_key,
    verify_hello,
    verify_hello_ack,
)
from mur_security.secrets_store import SecretsStore, mask_secret

__all__ = [
    "IdentityKeyMaterial",
    "SessionKeyMaterial",
    "AeadBox",
    "generate_identity_keys",
    "sign",
    "verify",
    "x25519_shared",
    "derive_session_keys",
    "ed25519_private_from_raw",
    "ed25519_public_from_raw",
    "x25519_private_from_raw",
    "x25519_public_from_raw",
    "b64e",
    "b64d",
    "SecureSession",
    "HS_VERSION",
    "build_hello",
    "build_hello_ack",
    "verify_hello",
    "verify_hello_ack",
    "complete_initiator",
    "complete_responder",
    "cross_check_public_key",
    "SecretsStore",
    "mask_secret",
]