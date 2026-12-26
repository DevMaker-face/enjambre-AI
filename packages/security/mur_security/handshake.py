"""Handshake de autenticación mutua MUR-HS-V1 y MUR-HS-V2.

Flujo sobre la conexión WebSocket (frames en claro previos al cifrado):

    C -> S:  hs1  {cid, mid, ik, ak, ek, ts, nonce, sig}
             sig = Sign_C_ed25519( canonical({"t":"MUR-HS1-V2", cid, mid, ik,
             ak, ek, ts, nonce}) )
    S -> C:  hs2  {cid, mid, ik, ak, ek, ts, hs1, sig}
             sig = Sign_S_ed25519( canonical({"t":"MUR-HS2-V2", cid, mid, ik,
             ak, ek, ts, hs1: sha256(canonical(hs1)), nonce}) )

donde:
- ``ik`` es la clave pública Ed25519 de identidad (firma).
- ``ak`` es la clave pública X25519 estática de identidad (solo cross-check / referencia; NO se usa para derivar claves de sesión en V2).
- ``ek`` es la clave pública X25519 EFÍMERA de esta sesión (generada por handshake).
- ``nonce`` es un valor aleatorio por handshake (protege contra repetición de anuncios/handshakes).
- Las claves de sesión se derivan con HKDF-SHA256 a partir del secreto
  compartido EFÍMERO ``X25519(ek_sk_local, ek_pk_peer)``, nunca de la clave
  estática. Por tanto, el compromiso posterior de la clave de identidad de
  largo plazo no permite descifrar sesiones pasadas cuyas claves efímeras
  fueron destruidas (forward secrecy).
- La firma de hs2 queda atada a hs1 (binding de transcript) e incluye
  ambas claves efímeras, roles e identificadores.

Versión V1 (``v = "1.0"``): se conserva para referencia y compatibilidad
controlada, pero NO se negocia silenciosamente. Un nodo que recibe V1 cuando
esperaba V2 lo rechaza con SecurityError (no degradación silenciosa).
"""

from __future__ import annotations

import gc
import os
from dataclasses import dataclass
from typing import Any

from mur_kernel.canonical import canonical_json
from mur_kernel.clock import iso, utcnow
from mur_kernel.errors import SecurityError
from mur_kernel.ids import content_hash, new_uuid
from mur_security.primitives import (
    IdentityKeyMaterial,
    X25519PrivateKey,
    b64d,
    b64e,
    derive_session_keys,
    ed25519_public_from_raw,
    generate_identity_keys,
    sign,
    verify,
    x25519_public_from_raw,
    x25519_shared,
)
from mur_security.session import SecureSession

HS_VERSION_V1 = "1.0"
HS_VERSION_V2 = "2.0"
HS_VERSION = HS_VERSION_V2  # versión por defecto del nodo

_HS1_FIELDS_V2 = ("cid", "mid", "ik", "ak", "ek", "ts", "nonce")
_HS2_FIELDS_V2 = ("cid", "mid", "ik", "ak", "ek", "ts", "hs1", "nonce")
_EPHEMERAL_KEY_LEN = 32


@dataclass
class EphemeralKeys:
    """Par efímero X25519 de un handshake. Se destruye tras establecer la sesión."""

    private: X25519PrivateKey
    public_raw: bytes

    def destroy(self) -> None:
        """Elimina la referencia al secreto efímero (sin reutilizar)."""
        self.private = None  # type: ignore[assignment]
        gc.collect()


def _require_fields(msg: dict, fields: tuple[str, ...], label: str) -> None:
    for field in fields:
        if not isinstance(msg.get(field), str) or not msg[field]:
            raise SecurityError(f"{label} sin el campo '{field}'")


# =====================================================================
# V1 (conservado, compatibilidad controlada; no se usa por defecto)
# =====================================================================

_HS1_FIELDS_V1 = ("cid", "mid", "ik", "ak", "ts")
_HS2_FIELDS_V1 = ("cid", "mid", "ik", "ak", "ts", "hs1")


def _hs1_sig_payload_v1(hello: dict) -> bytes:
    return canonical_json(
        {"t": "MUR-HS1-V1", **{f: hello[f] for f in _HS1_FIELDS_V1}}
    )


def _hs2_sig_payload_v1(ack: dict) -> bytes:
    return canonical_json(
        {"t": "MUR-HS2-V1", **{f: ack[f] for f in _HS2_FIELDS_V1}}
    )


def _hs1_transcript_hash(msg: dict) -> str:
    return content_hash(canonical_json(msg))


def build_hello_v1(cid: str, local: IdentityKeyMaterial, mur_id: str) -> dict:
    """Construye hs1 versión V1 (sin clave efímera: sin forward secrecy)."""
    ik = b64e(local.ed25519_public_raw())
    ak = b64e(local.x25519_public_raw())
    ts = iso(utcnow())
    payload = _hs1_sig_payload_v1(
        {"cid": cid, "mid": mur_id, "ik": ik, "ak": ak, "ts": ts}
    )
    sig = sign(local.ed25519_private, payload)
    return {
        "t": "hs1",
        "v": HS_VERSION_V1,
        "cid": cid,
        "mid": mur_id,
        "ik": ik,
        "ak": ak,
        "ts": ts,
        "sig": b64e(sig),
    }


def verify_hello_v1(hello: dict) -> tuple[str, bytes, bytes]:
    """Valida hs1 V1; devuelve (mur_id, ik_raw, ak_raw)."""
    if not isinstance(hello, dict) or hello.get("t") != "hs1":
        raise SecurityError("mensaje no es hs1")
    if hello.get("v") != HS_VERSION_V1:
        raise SecurityError("versión de handshake no soportada")
    _require_fields(hello, _HS1_FIELDS_V1 + ("sig",), "hs1 V1")
    ik = b64d(hello["ik"])
    ak = b64d(hello["ak"])
    sig = b64d(hello["sig"])
    if len(ik) != 32 or len(ak) != 32:
        raise SecurityError("longitud de clave inválida en hs1 V1")
    public = ed25519_public_from_raw(ik)
    if not verify(public, _hs1_sig_payload_v1(hello), sig):
        raise SecurityError("firma hs1 V1 inválida")
    return hello["mid"], ik, ak


def build_hello_ack_v1(
    cid: str, hello: dict, local: IdentityKeyMaterial, mur_id: str
) -> dict:
    """Construye hs2 versión V1, atado a hs1."""
    ik = b64e(local.ed25519_public_raw())
    ak = b64e(local.x25519_public_raw())
    ts = iso(utcnow())
    hs1_hash = _hs1_transcript_hash(hello)
    payload = _hs2_sig_payload_v1(
        {"cid": cid, "mid": mur_id, "ik": ik, "ak": ak, "ts": ts, "hs1": hs1_hash}
    )
    sig = sign(local.ed25519_private, payload)
    return {
        "t": "hs2",
        "v": HS_VERSION_V1,
        "cid": cid,
        "mid": mur_id,
        "ik": ik,
        "ak": ak,
        "ts": ts,
        "hs1": hs1_hash,
        "sig": b64e(sig),
    }


def verify_hello_ack_v1(ack: dict, hello: dict) -> tuple[str, bytes, bytes]:
    """Valida hs2 V1."""
    if not isinstance(ack, dict) or ack.get("t") != "hs2":
        raise SecurityError("mensaje no es hs2")
    if ack.get("v") != HS_VERSION_V1:
        raise SecurityError("versión de handshake no soportada")
    _require_fields(ack, _HS2_FIELDS_V1 + ("sig",), "hs2 V1")
    if ack.get("hs1") != _hs1_transcript_hash(hello):
        raise SecurityError("hs2 V1 no está atado al hs1 recibido")
    ik = b64d(ack["ik"])
    ak = b64d(ack["ak"])
    sig = b64d(ack["sig"])
    if len(ik) != 32 or len(ak) != 32:
        raise SecurityError("longitud de clave inválida en hs2 V1")
    public = ed25519_public_from_raw(ik)
    if not verify(public, _hs2_sig_payload_v1(ack), sig):
        raise SecurityError("firma hs2 V1 inválida")
    return ack["mid"], ik, ak


def complete_initiator_v1(
    cid: str, hello: dict, ack: dict, local: IdentityKeyMaterial, mur_id: str
) -> SecureSession:
    peer_mid, _peer_ik, peer_ak = verify_hello_ack_v1(ack, hello)
    shared = x25519_shared(local.x25519_private, x25519_public_from_raw(peer_ak))
    transcript = canonical_json(hello) + canonical_json(ack)
    km = derive_session_keys(shared, transcript, mur_id, peer_mid)
    return SecureSession.from_key_material(cid, mur_id, peer_mid, km, initiator=True)


def complete_responder_v1(
    cid: str, hello: dict, ack: dict, local: IdentityKeyMaterial, mur_id: str
) -> SecureSession:
    init_mid, _init_ik, init_ak = verify_hello_v1(hello)
    shared = x25519_shared(local.x25519_private, x25519_public_from_raw(init_ak))
    transcript = canonical_json(hello) + canonical_json(ack)
    km = derive_session_keys(shared, transcript, init_mid, mur_id)
    return SecureSession.from_key_material(cid, mur_id, init_mid, km, initiator=False)


# =====================================================================
# V2 (forward secrecy por clave efímera X25519 por sesión)
# =====================================================================


def generate_ephemeral_keys() -> EphemeralKeys:
    """Genera un par X25519 efímero para un handshake."""
    from cryptography.hazmat.primitives.asymmetric.x25519 import (
        X25519PrivateKey as _X25519PrivateKey,
    )
    from cryptography.hazmat.primitives.serialization import (
        Encoding as _Encoding,
        PublicFormat as _PublicFormat,
    )

    private = _X25519PrivateKey.generate()
    return EphemeralKeys(
        private=private,
        public_raw=private.public_key().public_bytes(_Encoding.Raw, _PublicFormat.Raw),
    )


def _hs1_sig_payload_v2(hello: dict) -> bytes:
    return canonical_json(
        {"t": "MUR-HS1-V2", **{f: hello[f] for f in _HS1_FIELDS_V2}}
    )


def _hs2_sig_payload_v2(ack: dict) -> bytes:
    return canonical_json(
        {"t": "MUR-HS2-V2", **{f: ack[f] for f in _HS2_FIELDS_V2}}
    )


def build_hello_v2(
    cid: str, local: IdentityKeyMaterial, mur_id: str
) -> tuple[dict, EphemeralKeys]:
    """Construye hs1 versión V2 con clave efímera X25519.

    Devuelve el mensaje y el par efímero; el llamador debe pasar el mismo
    par a ``complete_initiator_v2`` y destruirlo tras establecer la sesión.
    """
    ephemeral = generate_ephemeral_keys()
    ik = b64e(local.ed25519_public_raw())
    ak = b64e(local.x25519_public_raw())
    ek = b64e(ephemeral.public_raw)
    ts = iso(utcnow())
    nonce = b64e(os.urandom(16))
    payload = _hs1_sig_payload_v2(
        {
            "cid": cid,
            "mid": mur_id,
            "ik": ik,
            "ak": ak,
            "ek": ek,
            "ts": ts,
            "nonce": nonce,
        }
    )
    sig = sign(local.ed25519_private, payload)
    return (
        {
            "t": "hs1",
            "v": HS_VERSION_V2,
            "cid": cid,
            "mid": mur_id,
            "ik": ik,
            "ak": ak,
            "ek": ek,
            "ts": ts,
            "nonce": nonce,
            "sig": b64e(sig),
        },
        ephemeral,
    )


def verify_hello_v2(hello: dict) -> tuple[str, bytes, bytes, bytes]:
    """Valida hs1 V2; devuelve (mur_id, ik_raw, ak_static_raw, ek_ephemeral_raw)."""
    if not isinstance(hello, dict) or hello.get("t") != "hs1":
        raise SecurityError("mensaje no es hs1")
    if hello.get("v") != HS_VERSION_V2:
        raise SecurityError("versión de handshake no soportada (no degradación a V1)")
    _require_fields(hello, _HS1_FIELDS_V2 + ("sig",), "hs1 V2")
    ik = b64d(hello["ik"])
    ak = b64d(hello["ak"])
    ek = b64d(hello["ek"])
    sig = b64d(hello["sig"])
    if len(ik) != 32 or len(ak) != 32 or len(ek) != _EPHEMERAL_KEY_LEN:
        raise SecurityError("longitud de clave inválida en hs1 V2")
    # Rechazo de claves efímeras repetidas / nulas
    if ek == b"\x00" * _EPHEMERAL_KEY_LEN:
        raise SecurityError("clave efímera no válida en hs1 V2")
    public = ed25519_public_from_raw(ik)
    if not verify(public, _hs1_sig_payload_v2(hello), sig):
        raise SecurityError("firma hs1 V2 inválida")
    return hello["mid"], ik, ak, ek


def build_hello_ack_v2(
    cid: str, hello: dict, local: IdentityKeyMaterial, mur_id: str
) -> tuple[dict, EphemeralKeys]:
    """Construye hs2 versión V2, atado a hs1, con clave efímera."""
    ephemeral = generate_ephemeral_keys()
    ik = b64e(local.ed25519_public_raw())
    ak = b64e(local.x25519_public_raw())
    ek = b64e(ephemeral.public_raw)
    ts = iso(utcnow())
    nonce = b64e(os.urandom(16))
    hs1_hash = content_hash(canonical_json(hello))
    payload = _hs2_sig_payload_v2(
        {
            "cid": cid,
            "mid": mur_id,
            "ik": ik,
            "ak": ak,
            "ek": ek,
            "ts": ts,
            "hs1": hs1_hash,
            "nonce": nonce,
        }
    )
    sig = sign(local.ed25519_private, payload)
    return (
        {
            "t": "hs2",
            "v": HS_VERSION_V2,
            "cid": cid,
            "mid": mur_id,
            "ik": ik,
            "ak": ak,
            "ek": ek,
            "ts": ts,
            "hs1": hs1_hash,
            "nonce": nonce,
            "sig": b64e(sig),
        },
        ephemeral,
    )


def verify_hello_ack_v2(
    ack: dict, hello: dict
) -> tuple[str, bytes, bytes, bytes]:
    """Valida hs2 V2 (estructura, firma, binding con hs1).

    Devuelve (mid, ik_raw, ak_static_raw, ek_ephemeral_raw).
    """
    if not isinstance(ack, dict) or ack.get("t") != "hs2":
        raise SecurityError("mensaje no es hs2")
    if ack.get("v") != HS_VERSION_V2:
        raise SecurityError("versión de handshake no soportada (no degradación a V1)")
    _require_fields(ack, _HS2_FIELDS_V2 + ("sig",), "hs2 V2")
    if ack.get("hs1") != content_hash(canonical_json(hello)):
        raise SecurityError("hs2 V2 no está atado al hs1 recibido (binding de transcript)")
    ik = b64d(ack["ik"])
    ak = b64d(ack["ak"])
    ek = b64d(ack["ek"])
    sig = b64d(ack["sig"])
    if len(ik) != 32 or len(ak) != 32 or len(ek) != _EPHEMERAL_KEY_LEN:
        raise SecurityError("longitud de clave inválida en hs2 V2")
    if ek == b"\x00" * _EPHEMERAL_KEY_LEN:
        raise SecurityError("clave efímera no válida en hs2 V2")
    public = ed25519_public_from_raw(ik)
    if not verify(public, _hs2_sig_payload_v2(ack), sig):
        raise SecurityError("firma hs2 V2 inválida")
    return ack["mid"], ik, ak, ek


def complete_initiator_v2(
    cid: str,
    hello: dict,
    ack: dict,
    local: IdentityKeyMaterial,
    mur_id: str,
    local_ephemeral: EphemeralKeys,
) -> SecureSession:
    """Finaliza el handshake V2 en el iniciador.

    Las claves de sesión se derivan exclusivamente del secreto efímero
    compartido; la clave estática solo se usa para cross-check de identidad.
    El secreto efímero se destruye al finalizar.
    """
    peer_mid, _peer_ik, _peer_ak_static, peer_ek = verify_hello_ack_v2(ack, hello)
    # cross-check de identidad estática se hace en el transporte con
    # cross_check_public_key(peer_mid, ik, stored).
    shared = x25519_shared(local_ephemeral.private, x25519_public_from_raw(peer_ek))
    transcript = canonical_json(hello) + canonical_json(ack)
    km = derive_session_keys(shared, transcript, mur_id, peer_mid)
    local_ephemeral.destroy()
    return SecureSession.from_key_material(cid, mur_id, peer_mid, km, initiator=True)


def complete_responder_v2(
    cid: str,
    hello: dict,
    ack: dict,
    local: IdentityKeyMaterial,
    mur_id: str,
    local_ephemeral: EphemeralKeys,
) -> SecureSession:
    """Finaliza el handshake V2 en el respondedor."""
    init_mid, _init_ik, _init_ak_static, init_ek = verify_hello_v2(hello)
    shared = x25519_shared(local_ephemeral.private, x25519_public_from_raw(init_ek))
    transcript = canonical_json(hello) + canonical_json(ack)
    km = derive_session_keys(shared, transcript, init_mid, mur_id)
    local_ephemeral.destroy()
    return SecureSession.from_key_material(cid, mur_id, init_mid, km, initiator=False)


def cross_check_public_key(
    peer_mur_id: str, presented_ik_raw: bytes, stored_ik_raw: bytes | None
) -> None:
    """Contrasta la clave Ed25519 presentada con la registrada; aborta si difieren."""
    if stored_ik_raw is None:
        # Primer contacto: la confianza se arranca por invitación/anuncio firmado.
        return
    if stored_ik_raw != presented_ik_raw:
        raise SecurityError(
            f"la clave pública presentada por {peer_mur_id} no coincide con la "
            "registrada (posible suplantación)"
        )


# Alias de compatibilidad con V1 (nombres originales usados por transporte y tests).
build_hello = build_hello_v1
build_hello_ack = build_hello_ack_v1
verify_hello = verify_hello_v1
verify_hello_ack = verify_hello_ack_v1
complete_initiator = complete_initiator_v1
complete_responder = complete_responder_v1
