"""mur_security — primitivas criptográficas y sesiones autenticadas.

Diseño (ADR-002, ver docs/adr/002-seguridad.md):

- Ed25519: identidad y firmas (nunca se reutiliza para cifrado).
- X25519: acuerdo de claves de sesión (claves separadas de las de firma).
- HKDF-SHA256: derivación de claves ligadas al transcript del handshake.
- AES-256-GCM: AEAD con nonce determinista ``prefijo_sesion || secuencia``.

El nodo usa por defecto **MUR-HS-V2**: acuerdo X25519 efímero por sesión
con firmas Ed25519, que ofrece perfect forward secrecy (PFS). MUR-HS-V1
(estático-estático, sin PFS) se conserva para compatibilidad controlada
pero no se negocia silenciosamente. PFS queda documentado en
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
    HS_VERSION_V1,
    HS_VERSION_V2,
    build_hello,
    build_hello_ack,
    build_hello_v2,
    build_hello_ack_v2,
    complete_initiator,
    complete_initiator_v2,
    complete_responder,
    complete_responder_v2,
    cross_check_public_key,
    generate_ephemeral_keys,
    verify_hello,
    verify_hello_ack,
    verify_hello_v2,
    verify_hello_ack_v2,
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
    "HS_VERSION_V1",
    "HS_VERSION_V2",
    "build_hello",
    "build_hello_ack",
    "build_hello_v2",
    "build_hello_ack_v2",
    "complete_initiator",
    "complete_initiator_v2",
    "complete_responder",
    "complete_responder_v2",
    "cross_check_public_key",
    "generate_ephemeral_keys",
    "verify_hello",
    "verify_hello_ack",
    "verify_hello_v2",
    "verify_hello_ack_v2",
    "SecretsStore",
    "mask_secret",
]