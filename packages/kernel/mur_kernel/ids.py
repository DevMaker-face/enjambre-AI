"""Identificadores y hashes de contenido."""

import hashlib
import uuid


def new_uuid() -> str:
    """Identificador único nuevo (UUID4 en forma canónica)."""
    return str(uuid.uuid4())


def mur_id_from_public_key(public_key_raw: bytes) -> str:
    """Deriva el mur_id persistente a partir de la clave pública Ed25519.

    El identificador queda ligado criptográficamente a la identidad: dos
    nodos con la misma clave pública generan el mismo mur_id, y cambiar
    la clave implica una identidad nueva.
    """
    digest = hashlib.sha256(b"mur-id|" + public_key_raw).hexdigest()
    return "mur_" + digest[:32]


def content_hash(data: bytes) -> str:
    """SHA-256 hexadecimal de `data` (evidencia de contenido)."""
    return hashlib.sha256(data).hexdigest()


def fingerprint(text: str, length: int = 16) -> str:
    """Huella legible para verificación fuera de banda (comparación humana)."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return digest[:length]