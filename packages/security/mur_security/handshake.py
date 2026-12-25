"""Handshake de autenticación mutua MUR-HS-V1.

Flujo sobre la conexión WebSocket (frames en claro previos al cifrado):

    C -> S:  hs1  {cid, mid, ik, ak, ts, sig}
             sig = Sign_C_ed25519( canonical({"t":"MUR-HS1-V1", cid, mid, ik, ak, ts}) )
    S -> C:  hs2  {cid, mid, ik, ak, ts, hs1, sig}
             sig = Sign_S_ed25519( canonical({"t":"MUR-HS2-V1", cid, mid, ik, ak, ts,
                                              hs1: sha256(canonical(hs1))}) )

donde ``ik`` es la clave pública Ed25519 y ``ak`` la X25519 de cada emisor.

Después ambas partes calculan ``shared = X25519(own_x_sk, peer_x_pk)`` y
derivan claves direccionales con HKDF ligadas a ``sha256(hs1||hs2)``. La
firma de hs2 queda atada a hs1 (binding de transcript), lo que impide que
un tercero inyecte o reemplace el hello.

Las claves públicas presentadas se contrastan (cross-check) con las
almacenadas en el registro social del nodo; si existen y no coinciden, se
considera suplantación y se aborta. En primer contacto (sin registro), la
confianza se arranca por invitaciones o anuncios firmados fuera de banda.
"""

from mur_kernel.canonical import canonical_json
from mur_kernel.clock import iso, utcnow
from mur_kernel.errors import SecurityError
from mur_kernel.ids import content_hash, new_uuid
from mur_security.primitives import (
    IdentityKeyMaterial,
    b64d,
    b64e,
    derive_session_keys,
    ed25519_public_from_raw,
    sign,
    verify,
    x25519_public_from_raw,
    x25519_shared,
)
from mur_security.session import SecureSession

HS_VERSION = "1.0"
_HS1_FIELDS = ("cid", "mid", "ik", "ak", "ts")
_HS2_FIELDS = ("cid", "mid", "ik", "ak", "ts", "hs1")


def _require_fields(msg: dict, fields: tuple[str, ...], label: str) -> None:
    for field in fields:
        if not isinstance(msg.get(field), str) or not msg[field]:
            raise SecurityError(f"{label} sin el campo '{field}'")


def _hs1_sig_payload(hello: dict) -> bytes:
    return canonical_json(
        {"t": "MUR-HS1-V1", **{f: hello[f] for f in _HS1_FIELDS}}
    )


def _hs2_sig_payload(ack: dict) -> bytes:
    return canonical_json(
        {"t": "MUR-HS2-V1", **{f: ack[f] for f in _HS2_FIELDS}}
    )


def _hs1_transcript_hash(hello: dict) -> str:
    return content_hash(canonical_json(hello))


def build_hello(cid: str, local: IdentityKeyMaterial, mur_id: str) -> dict:
    """Construye el mensaje hs1 (iniciador -> respondedor)."""
    ik = b64e(local.ed25519_public_raw())
    ak = b64e(local.x25519_public_raw())
    ts = iso(utcnow())
    payload = _hs1_sig_payload({"cid": cid, "mid": mur_id, "ik": ik, "ak": ak, "ts": ts})
    sig = sign(local.ed25519_private, payload)
    return {
        "t": "hs1",
        "v": HS_VERSION,
        "cid": cid,
        "mid": mur_id,
        "ik": ik,
        "ak": ak,
        "ts": ts,
        "sig": b64e(sig),
    }


def verify_hello(hello: dict) -> tuple[str, bytes, bytes]:
    """Valida estructura y firma de hs1; devuelve (mur_id, ik_raw, ak_raw)."""
    if not isinstance(hello, dict) or hello.get("t") != "hs1":
        raise SecurityError("mensaje no es hs1")
    if hello.get("v") != HS_VERSION:
        raise SecurityError("versión de handshake no soportada")
    _require_fields(hello, _HS1_FIELDS + ("sig",), "hs1")
    ik = b64d(hello["ik"])
    ak = b64d(hello["ak"])
    sig = b64d(hello["sig"])
    if len(ik) != 32 or len(ak) != 32:
        raise SecurityError("longitud de clave inválida en hs1")
    public = ed25519_public_from_raw(ik)
    if not verify(public, _hs1_sig_payload(hello), sig):
        raise SecurityError("firma hs1 inválida")
    return hello["mid"], ik, ak


def build_hello_ack(
    cid: str, hello: dict, local: IdentityKeyMaterial, mur_id: str
) -> dict:
    """Construye el mensaje hs2 (respondedor -> iniciador), atado a hs1."""
    ik = b64e(local.ed25519_public_raw())
    ak = b64e(local.x25519_public_raw())
    ts = iso(utcnow())
    hs1_hash = _hs1_transcript_hash(hello)
    payload = _hs2_sig_payload(
        {"cid": cid, "mid": mur_id, "ik": ik, "ak": ak, "ts": ts, "hs1": hs1_hash}
    )
    sig = sign(local.ed25519_private, payload)
    return {
        "t": "hs2",
        "v": HS_VERSION,
        "cid": cid,
        "mid": mur_id,
        "ik": ik,
        "ak": ak,
        "ts": ts,
        "hs1": hs1_hash,
        "sig": b64e(sig),
    }


def verify_hello_ack(ack: dict, hello: dict) -> tuple[str, bytes, bytes]:
    """Valida hs2 (estructura, firma y binding con hs1); devuelve datos del par."""
    if not isinstance(ack, dict) or ack.get("t") != "hs2":
        raise SecurityError("mensaje no es hs2")
    if ack.get("v") != HS_VERSION:
        raise SecurityError("versión de handshake no soportada")
    _require_fields(ack, _HS2_FIELDS + ("sig",), "hs2")
    if ack.get("hs1") != _hs1_transcript_hash(hello):
        raise SecurityError("hs2 no está atado al hs1 recibido (binding de transcript)")
    ik = b64d(ack["ik"])
    ak = b64d(ack["ak"])
    sig = b64d(ack["sig"])
    if len(ik) != 32 or len(ak) != 32:
        raise SecurityError("longitud de clave inválida en hs2")
    public = ed25519_public_from_raw(ik)
    if not verify(public, _hs2_sig_payload(ack), sig):
        raise SecurityError("firma hs2 inválida")
    return ack["mid"], ik, ak


def complete_initiator(
    cid: str,
    hello: dict,
    ack: dict,
    local: IdentityKeyMaterial,
    mur_id: str,
) -> SecureSession:
    """Finaliza el handshake en el iniciador y devuelve la sesión cifrada."""
    peer_mid, _peer_ik, peer_ak = verify_hello_ack(ack, hello)
    shared = x25519_shared(local.x25519_private, x25519_public_from_raw(peer_ak))
    transcript = canonical_json(hello) + canonical_json(ack)
    km = derive_session_keys(shared, transcript, mur_id, peer_mid)
    return SecureSession.from_key_material(cid, mur_id, peer_mid, km, initiator=True)


def complete_responder(
    cid: str,
    hello: dict,
    ack: dict,
    local: IdentityKeyMaterial,
    mur_id: str,
) -> SecureSession:
    """Finaliza el handshake en el respondedor y devuelve la sesión cifrada."""
    init_mid, _init_ik, init_ak = verify_hello(hello)
    shared = x25519_shared(local.x25519_private, x25519_public_from_raw(init_ak))
    transcript = canonical_json(hello) + canonical_json(ack)
    km = derive_session_keys(shared, transcript, init_mid, mur_id)
    return SecureSession.from_key_material(cid, mur_id, init_mid, km, initiator=False)


def cross_check_public_key(
    peer_mur_id: str, presented_ik_raw: bytes, stored_ik_raw: bytes | None
) -> None:
    """Contrasta la clave presentada con la registrada; aborta si difieren."""
    if stored_ik_raw is None:
        # Primer contacto: la confianza se arranca por invitación/anuncio firmado.
        return
    if stored_ik_raw != presented_ik_raw:
        raise SecurityError(
            f"la clave pública presentada por {peer_mur_id} no coincide con la "
            "registrada (posible suplantación)"
        )