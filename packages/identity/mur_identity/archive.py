"""Archivo de identidad cifrado (formato MURKEY1).

Estructura del archivo (JSON legible, contenido cifrado):

    {
      "magic": "MURKEY1",
      "kdf":    {"alg": "scrypt", "n": 32768, "r": 8, "p": 1, "salt": "<b64>"},
      "cipher": {"alg": "aes-256-gcm", "nonce": "<b64>"},
      "ct":     "<b64>"   # nonce(12) || ciphertext || tag(16)
    }

El AAD es la canonicalización de ``{magic, kdf, cipher}``, de modo que
cualquier alteración de los parámetros invalida la autenticación. La
passphrase nunca se almacena: sólo se usa para derivar la clave.
"""

import hashlib
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from mur_kernel.canonical import canonical_json
from mur_kernel.clock import iso, utcnow
from mur_kernel.errors import SecurityError
from mur_kernel.ids import mur_id_from_public_key
from mur_security.primitives import (
    IdentityKeyMaterial,
    b64d,
    b64e,
    ed25519_private_from_raw,
    ed25519_public_from_raw,
    x25519_private_from_raw,
    x25519_public_from_raw,
)

MAGIC = "MURKEY1"
_SCRYPT_N = 32768
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_LEN = 16
_NONCE_LEN = 12


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    kdf = Scrypt(salt=salt, length=32, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return kdf.derive(passphrase.encode("utf-8"))


def _aad(magic: str, kdf: dict, cipher: dict) -> bytes:
    return canonical_json({"magic": magic, "kdf": kdf, "cipher": cipher})


def export_archive(keys: IdentityKeyMaterial, profile: dict, passphrase: str) -> bytes:
    """Cifra la identidad (claves privadas + perfil) y devuelve el archivo."""
    if not passphrase or len(passphrase) < 8:
        raise SecurityError("la passphrase de exportación debe tener al menos 8 caracteres")
    manifest = {
        "format": MAGIC,
        "exported_at": iso(utcnow()),
        "profile": profile,
        "private": {
            "ed25519_seed": b64e(keys.ed25519_private_raw()),
            "x25519_seed": b64e(keys.x25519_private_raw()),
        },
    }
    manifest_hash = hashlib.sha256(canonical_json(manifest)).hexdigest()
    manifest["manifest_hash"] = manifest_hash

    plaintext = canonical_json(manifest)
    salt = os.urandom(_SALT_LEN)
    nonce = os.urandom(_NONCE_LEN)
    kdf = {"alg": "scrypt", "n": _SCRYPT_N, "r": _SCRYPT_R, "p": _SCRYPT_P, "salt": b64e(salt)}
    cipher = {"alg": "aes-256-gcm", "nonce": b64e(nonce)}
    key = _derive_key(passphrase, salt)
    ct = AESGCM(key).encrypt(nonce, plaintext, _aad(MAGIC, kdf, cipher))
    blob = {
        "magic": MAGIC,
        "kdf": kdf,
        "cipher": cipher,
        "ct": b64e(nonce + ct),
    }
    return json.dumps(blob, indent=2).encode("utf-8")


def import_archive(data: bytes, passphrase: str) -> tuple[IdentityKeyMaterial, dict]:
    """Descifra un archivo MURKEY1 y devuelve (claves, perfil).

    Valida magic, AEAD, hash del manifiesto y coherencia mur_id <-> clave.
    """
    try:
        blob = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SecurityError("el archivo de identidad no es un MURKEY1 válido") from exc
    if not isinstance(blob, dict) or blob.get("magic") != MAGIC:
        raise SecurityError("el archivo de identidad no es un MURKEY1 válido")
    kdf = blob.get("kdf") or {}
    cipher = blob.get("cipher") or {}
    if kdf.get("alg") != "scrypt" or cipher.get("alg") != "aes-256-gcm":
        raise SecurityError("parámetros criptográficos no soportados")
    try:
        salt = b64d(kdf["salt"])
        nonce_ct = b64d(blob["ct"])
        key = _derive_key(passphrase, salt)
        plaintext = AESGCM(key).decrypt(
            nonce_ct[:_NONCE_LEN], nonce_ct[_NONCE_LEN:], _aad(MAGIC, kdf, cipher)
        )
    except (InvalidTag, KeyError, ValueError) as exc:
        raise SecurityError("passphrase incorrecta o archivo corrupto") from exc

    try:
        manifest = json.loads(plaintext.decode("utf-8"))
    except ValueError as exc:
        raise SecurityError("manifiesto de identidad corrupto") from exc

    declared_hash = manifest.pop("manifest_hash", None)
    actual_hash = hashlib.sha256(canonical_json(manifest)).hexdigest()
    if declared_hash != actual_hash:
        raise SecurityError("el manifiesto de identidad no pasa la verificación de integridad")

    private = manifest.get("private") or {}
    profile = manifest.get("profile") or {}
    try:
        ed_priv = ed25519_private_from_raw(b64d(private["ed25519_seed"]))
        x_priv = x25519_private_from_raw(b64d(private["x25519_seed"]))
    except (KeyError, SecurityError) as exc:
        raise SecurityError("claves privadas ausentes o inválidas en el archivo") from exc

    keys = IdentityKeyMaterial(
        ed25519_private=ed_priv,
        ed25519_public=ed_priv.public_key(),
        x25519_private=x_priv,
        x25519_public=x_priv.public_key(),
    )
    expected_id = mur_id_from_public_key(keys.ed25519_public_raw())
    if profile.get("mur_id") != expected_id:
        raise SecurityError("el perfil del archivo no es coherente con la clave pública")
    return keys, profile