"""Primitivas criptográficas de bajo nivel (bibliotecas estándar probadas).

No se implementa ninguna primitiva propia: todo se delega en
``cryptography`` (Ed25519, X25519, HKDF-SHA256, AES-256-GCM).
"""

import base64
import hashlib
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from mur_kernel.errors import ProtocolError, SecurityError

ED25519_KEY_LEN = 32
X25519_KEY_LEN = 32
SESSION_KEY_LEN = 32
NONCE_PREFIX_LEN = 4


@dataclass(frozen=True)
class IdentityKeyMaterial:
    """Material de claves completo de un MUR: firma (Ed25519) + acuerdo (X25519)."""

    ed25519_private: Ed25519PrivateKey
    ed25519_public: Ed25519PublicKey
    x25519_private: X25519PrivateKey
    x25519_public: X25519PublicKey

    def ed25519_private_raw(self) -> bytes:
        return self.ed25519_private.private_bytes(
            Encoding.Raw, PrivateFormat.Raw, NoEncryption()
        )

    def ed25519_public_raw(self) -> bytes:
        return self.ed25519_public.public_bytes(Encoding.Raw, PublicFormat.Raw)

    def x25519_private_raw(self) -> bytes:
        return self.x25519_private.private_bytes(
            Encoding.Raw, PrivateFormat.Raw, NoEncryption()
        )

    def x25519_public_raw(self) -> bytes:
        return self.x25519_public.public_bytes(Encoding.Raw, PublicFormat.Raw)


def generate_identity_keys() -> IdentityKeyMaterial:
    """Genera un par de claves nuevo (Ed25519 + X25519)."""
    ed_priv = Ed25519PrivateKey.generate()
    x_priv = X25519PrivateKey.generate()
    return IdentityKeyMaterial(
        ed25519_private=ed_priv,
        ed25519_public=ed_priv.public_key(),
        x25519_private=x_priv,
        x25519_public=x_priv.public_key(),
    )


def ed25519_private_from_raw(raw: bytes) -> Ed25519PrivateKey:
    if len(raw) != ED25519_KEY_LEN:
        raise SecurityError("semilla Ed25519 inválida")
    return Ed25519PrivateKey.from_private_bytes(raw)


def ed25519_public_from_raw(raw: bytes) -> Ed25519PublicKey:
    if len(raw) != ED25519_KEY_LEN:
        raise SecurityError("clave pública Ed25519 inválida")
    return Ed25519PublicKey.from_public_bytes(raw)


def x25519_private_from_raw(raw: bytes) -> X25519PrivateKey:
    if len(raw) != X25519_KEY_LEN:
        raise SecurityError("semilla X25519 inválida")
    return X25519PrivateKey.from_private_bytes(raw)


def x25519_public_from_raw(raw: bytes) -> X25519PublicKey:
    if len(raw) != X25519_KEY_LEN:
        raise SecurityError("clave pública X25519 inválida")
    return X25519PublicKey.from_public_bytes(raw)


def sign(private: Ed25519PrivateKey, data: bytes) -> bytes:
    """Firma Ed25519 sobre `data`."""
    return private.sign(data)


def verify(public: Ed25519PublicKey, data: bytes, signature: bytes) -> bool:
    """Verifica una firma Ed25519; nunca lanza, devuelve bool."""
    try:
        public.verify(signature, data)
        return True
    except InvalidSignature:
        return False


def x25519_shared(private: X25519PrivateKey, peer_public: X25519PublicKey) -> bytes:
    """Secreto compartido ECDH (32 bytes)."""
    return private.exchange(peer_public)


def b64e(data: bytes) -> str:
    """Codifica base64 estándar (sin saltos de línea)."""
    return base64.b64encode(data).decode("ascii")


def b64d(value: str) -> bytes:
    """Decodifica base64 estándar; lanza ProtocolError si es inválido."""
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except Exception as exc:  # noqa: BLE001 - base64 lanza varias excepciones
        raise ProtocolError("base64 inválido") from exc


@dataclass(frozen=True)
class SessionKeyMaterial:
    """Claves de sesión derivadas: una por dirección + prefijos de nonce."""

    key_i2r: bytes  # iniciador -> respondedor
    key_r2i: bytes  # respondedor -> iniciador
    nonce_prefix_i2r: bytes  # 4 bytes
    nonce_prefix_r2i: bytes  # 4 bytes


def derive_session_keys(
    shared_secret: bytes,
    transcript: bytes,
    mur_initiator: str,
    mur_responder: str,
) -> SessionKeyMaterial:
    """Deriva claves AEAD ligadas al secreto ECDH y al transcript del handshake.

    El salt es SHA-256 del transcript, de modo que cualquier sustitución de
    mensajes del handshake invalida las claves resultantes.
    """
    salt = hashlib.sha256(b"mur-hs-salt|" + transcript).digest()
    base_info = (
        b"MUR-V1|SESSION|"
        + mur_initiator.encode("utf-8")
        + b"|"
        + mur_responder.encode("utf-8")
    )

    def hkdf(info: bytes, length: int) -> bytes:
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(
            shared_secret
        )

    return SessionKeyMaterial(
        key_i2r=hkdf(base_info + b"|KEY|I2R", SESSION_KEY_LEN),
        key_r2i=hkdf(base_info + b"|KEY|R2I", SESSION_KEY_LEN),
        nonce_prefix_i2r=hkdf(base_info + b"|NONCE|I2R", NONCE_PREFIX_LEN),
        nonce_prefix_r2i=hkdf(base_info + b"|NONCE|R2I", NONCE_PREFIX_LEN),
    )


class AeadBox:
    """AES-256-GCM con nonce determinista: ``prefijo(4) || secuencia(8 BE)``.

    El prefijo es único por sesión (derivado del transcript) y la
    secuencia crece por mensaje, de modo que no hay reutilización de nonce
    ni dentro de la sesión ni entre sesiones.
    """

    def __init__(self, key: bytes, nonce_prefix: bytes) -> None:
        if len(key) != SESSION_KEY_LEN:
            raise SecurityError("longitud de clave AEAD inválida")
        if len(nonce_prefix) != NONCE_PREFIX_LEN:
            raise SecurityError("longitud de prefijo de nonce inválida")
        self._aes = AESGCM(key)
        self._prefix = nonce_prefix

    def seal(self, seq: int, plaintext: bytes, aad: bytes | None = None) -> bytes:
        self._check_seq(seq)
        return self._aes.encrypt(self._prefix + seq.to_bytes(8, "big"), plaintext, aad)

    def open(self, seq: int, blob: bytes, aad: bytes | None = None) -> bytes:
        self._check_seq(seq)
        try:
            return self._aes.decrypt(self._prefix + seq.to_bytes(8, "big"), blob, aad)
        except InvalidTag as exc:
            raise SecurityError("fallo de autenticación AEAD") from exc

    @staticmethod
    def _check_seq(seq: int) -> None:
        if not isinstance(seq, int) or not 0 <= seq < 2**63:
            raise SecurityError("secuencia fuera de rango")