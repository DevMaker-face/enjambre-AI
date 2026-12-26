"""Descubrimiento local por mDNS (LAN) con anuncios firmados.

Cada MUR anuncia su disponibilidad con información mínima
(identificador, huella de clave pública, endpoint y versión de
protocolo). El anuncio está firmado con Ed25519 e incluye timestamp y
nonce, de modo que el descubridor puede verificar autenticidad e
integridad antes de registrar al par.

El descubrimiento NO implica autorización automática para conectarse:
la conexión exige invitación válida o aceptación explícita de la
relación.

Implementación con ``zeroconf`` (API síncrona en hilo propio, puentes
hacia el loop de asyncio con ``call_soon_threadsafe``).
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from mur_kernel.ids import fingerprint
from mur_security.primitives import (
    b64d,
    b64e,
    ed25519_public_from_raw,
    sign,
    verify,
)

log = logging.getLogger("mur.discovery")

SERVICE_TYPE = "_mur._tcp.local."
PROTOCOL_VERSION = "1.0"
ANNOUNCE_FORMAT_VERSION = "1.0"  # formato del anuncio mDNS firmado

# Validez de un anuncio: 5 minutos. Más antiguo se descarta.
ANNOUNCE_MAX_AGE_SECONDS = 300
# Nonces vistos por mur_id (anti-replay): {mur_id: {nonce: timestamp}}
_SEEN_NONCES: dict[str, dict[str, float]] = {}
_SEEN_NONCES_LOCK = threading.Lock()


def _now() -> float:
    return time.time()


def _iso_now() -> str:
    from mur_kernel.clock import iso, utcnow

    return iso(utcnow())


def _prune_nonces() -> None:
    """Elimina nonces expirados de la caché anti-replay."""
    cutoff = _now() - ANNOUNCE_MAX_AGE_SECONDS
    with _SEEN_NONCES_LOCK:
        for mid in list(_SEEN_NONCES.keys()):
            _SEEN_NONCES[mid] = {
                n: ts for n, ts in _SEEN_NONCES[mid].items() if ts > cutoff
            }
            if not _SEEN_NONCES[mid]:
                _SEEN_NONCES.pop(mid, None)


@dataclass(frozen=True)
class DiscoveredPeer:
    """Resultado de un anuncio mDNS verificado."""

    mur_id: str
    name: str
    endpoint: str
    fingerprint: str
    protocol_version: str
    public_key: str = ""  # Ed25519 en base64 (propiedad TXT 'ik')
    signed: bool = False  # True si la firma se verificó correctamente

    def to_dict(self) -> dict[str, Any]:
        return {
            "mur_id": self.mur_id,
            "name": self.name,
            "endpoint": self.endpoint,
            "fingerprint": self.fingerprint,
            "protocol_version": self.protocol_version,
            "public_key": self.public_key,
            "signed": self.signed,
            "mechanism": "mdns",
        }


def local_ip() -> str:
    """IP principal de salida (truco UDP sin tráfico real)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _announce_sig_payload(props: dict[str, str]) -> bytes:
    """Payload canónico que se firma: todos los campos excepto 'sig'."""
    import json

    ordered = {k: props[k] for k in sorted(props) if k != "sig"}
    return json.dumps(ordered, ensure_ascii=False, sort_keys=True).encode("utf-8")


def build_signed_properties(
    mur_id: str,
    name: str,
    public_key_raw: bytes,
    private_key_raw: bytes,
) -> dict[str, str]:
    """Propiedades TXT del anuncio, firmadas con Ed25519.

    Incluye timestamp y nonce para protección contra repetición y
    verificación de antigüedad.
    """
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
    )

    private = Ed25519PrivateKey.from_private_bytes(private_key_raw)
    ts = _iso_now()
    nonce = b64e(os.urandom(12))
    fp = fingerprint(public_key_raw.hex(), 16)
    ik = b64e(public_key_raw)
    props = {
        "v": ANNOUNCE_FORMAT_VERSION,
        "mid": mur_id,
        "fp": fp,
        "name": name[:63],
        "ik": ik,
        "ts": ts,
        "nonce": nonce,
    }
    sig = sign(private, _announce_sig_payload(props))
    props["sig"] = b64e(sig)
    return props


def build_properties(
    mur_id: str, name: str, public_key_raw: bytes
) -> dict[str, str]:
    """Wrapper sin firma (retrocompatibilidad); se prefiere build_signed_properties."""
    return {
        "v": ANNOUNCE_FORMAT_VERSION,
        "mid": mur_id,
        "fp": fingerprint(public_key_raw.hex(), 16),
        "name": name[:63],
        "ik": b64e(public_key_raw),
    }


def parse_properties(
    properties: dict[Any, Any], host: str, port: int
) -> DiscoveredPeer | None:
    """Convierte propiedades TXT en un par descubierto (sin verificar firma).

    Se mantiene para retrocompatibilidad. Para anuncios firmados usar
    :func:`verify_announcement`.
    """
    decoded: dict[str, str] = {}
    for key, value in properties.items():
        if isinstance(key, bytes):
            key = key.decode("utf-8", "replace")
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        decoded[str(key)] = str(value) if value is not None else ""
    mur_id = decoded.get("mid", "")
    fp = decoded.get("fp", "")
    if not mur_id or not fp:
        return None
    return DiscoveredPeer(
        mur_id=mur_id,
        name=decoded.get("name", ""),
        endpoint=f"ws://{host}:{port}/ws/node",
        fingerprint=fp,
        protocol_version=decoded.get("v", ANNOUNCE_FORMAT_VERSION),
        public_key=decoded.get("ik", ""),
        signed=False,
    )


def verify_announcement(
    properties: dict[Any, Any], host: str, port: int
) -> tuple[DiscoveredPeer | None, str | None]:
    """Verifica un anuncio mDNS firmado.

    Devuelve (peer, error). Si error no es None, el anuncio se rechaza:
    falta de firma, firma inválida, huella inconsistente, anuncio muy
    antiguo o nonce repetido.

    Comprobaciones:
    1. Campos obligatorios presentes (mid, fp, ik, ts, nonce, sig).
    2. Antigüedad del anuncio dentro de ANNOUNCE_MAX_AGE_SECONDS.
    3. Nonce no repetido para este mur_id (anti-replay).
    4. Firma Ed25519 válida sobre el payload canónico.
    5. Huella ``fp`` corresponde a la clave pública ``ik``.
    """
    decoded: dict[str, str] = {}
    for key, value in properties.items():
        if isinstance(key, bytes):
            key = key.decode("utf-8", "replace")
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        decoded[str(key)] = str(value) if value is not None else ""

    mur_id = decoded.get("mid", "")
    fp = decoded.get("fp", "")
    ik_b64 = decoded.get("ik", "")
    ts = decoded.get("ts", "")
    nonce = decoded.get("nonce", "")
    sig_b64 = decoded.get("sig", "")
    name = decoded.get("name", "")

    if not mur_id or not fp or not ik_b64 or not ts or not nonce or not sig_b64:
        return None, "anuncio sin campos obligatorios"

    # 2. Antigüedad
    try:
        from mur_kernel.clock import parse_iso

        ts_dt = parse_iso(ts)
        ts_epoch = ts_dt.timestamp()
    except Exception:  # noqa: BLE001
        ts_epoch = None
    if ts_epoch is None or (_now() - ts_epoch) > ANNOUNCE_MAX_AGE_SECONDS:
        return None, "anuncio muy antiguo o timestamp inválido"

    # 3. Anti-replay de nonce
    _prune_nonces()
    with _SEEN_NONCES_LOCK:
        entry = _SEEN_NONCES.setdefault(mur_id, {})
        if nonce in entry:
            return None, "nonce repetido (anuncio retransmitido)"
        entry[nonce] = _now()

    # 4. Firma Ed25519
    try:
        ik_raw = b64d(ik_b64)
        sig = b64d(sig_b64)
    except Exception:  # noqa: BLE001
        return None, "clave o firma mal formadas"
    if len(ik_raw) != 32:
        return None, "longitud de clave pública inválida"
    try:
        public = ed25519_public_from_raw(ik_raw)
    except Exception:  # noqa: BLE001
        return None, "clave pública no válida"
    props_without_sig = {k: v for k, v in decoded.items() if k != "sig"}
    if not verify(public, _announce_sig_payload(props_without_sig), sig):
        return None, "firma del anuncio inválida"

    # 5. Huella corresponde a la clave pública
    expected_fp = fingerprint(ik_raw.hex(), 16)
    if expected_fp != fp:
        return None, "huella no corresponde a la clave pública anunciada"

    peer = DiscoveredPeer(
        mur_id=mur_id,
        name=name[:63],
        endpoint=f"ws://{host}:{port}/ws/node",
        fingerprint=fp,
        protocol_version=decoded.get("v", ANNOUNCE_FORMAT_VERSION),
        public_key=ik_b64,
        signed=True,
    )
    return peer, None


class MdnsAnnouncer:
    """Anuncia la disponibilidad de este MUR en la LAN (anuncio firmado)."""

    def __init__(
        self,
        mur_id: str,
        name: str,
        port: int,
        public_key_raw: bytes,
        private_key_raw: bytes | None = None,
        enabled: bool = True,
    ) -> None:
        self._mur_id = mur_id
        self._name = name
        self._port = port
        self._public_key_raw = public_key_raw
        self._private_key_raw = private_key_raw
        self._enabled = enabled
        self._zeroconf = None
        self._info = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self, host_ip: str | None = None) -> bool:
        if not self._enabled:
            return False
        if self._private_key_raw is None:
            log.warning(
                "mDNS: sin clave privada; el anuncio no irá firmado (TOFU sin verificación)"
            )
        try:
            from zeroconf import ServiceInfo, Zeroconf

            ip = host_ip or local_ip()
            self._zeroconf = Zeroconf(use_asyncio=False)
            if self._private_key_raw is not None:
                properties = build_signed_properties(
                    self._mur_id, self._name, self._public_key_raw, self._private_key_raw
                )
            else:
                properties = build_properties(
                    self._mur_id, self._name, self._public_key_raw
                )
            self._info = ServiceInfo(
                type_=SERVICE_TYPE,
                name=f"{self._mur_id}.{SERVICE_TYPE}",
                addresses=[socket.inet_aton(ip)],
                port=self._port,
                properties=properties,
                server=f"{self._mur_id}.local.",
            )
            self._zeroconf.register_service(self._info)
            log.info("mDNS: anunciando %s (firmado=%s)", self._mur_id, bool(self._private_key_raw))
            return True
        except Exception:  # noqa: BLE001 - mDNS es best-effort
            log.exception("mDNS: no fue posible anunciar (se continúa sin él)")
            self.stop()
            return False

    def stop(self) -> None:
        try:
            if self._zeroconf is not None:
                if self._info is not None:
                    self._zeroconf.unregister_service(self._info)
                self._zeroconf.close()
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._zeroconf = None
            self._info = None


class MdnsBrowser:
    """Descubre otros MURs en la LAN y notifica al nodo.

    ``on_discover`` se invoca (en el loop de asyncio indicado) con cada
    par nuevo; ignorar el propio mur_id. El nodo decide qué hacer con el
    hallazgo (registrar como DESCUBIERTO; nunca conectar automáticamente).
    """

    def __init__(
        self,
        local_mur_id: str,
        on_discover: Callable[[DiscoveredPeer], None],
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._local_mur_id = local_mur_id
        self._on_discover = on_discover
        self._loop = loop
        self._seen: set[str] = set()
        self._zeroconf = None
        self._browser = None
        self._lock = threading.Lock()

    def start(self) -> bool:
        try:
            from zeroconf import ServiceBrowser, Zeroconf

            self._zeroconf = Zeroconf(use_asyncio=False)
            self._browser = ServiceBrowser(
                self._zeroconf, SERVICE_TYPE, handlers=[self._on_state_change]
            )
            log.info("mDNS: escuchando anuncios en la LAN")
            return True
        except Exception:  # noqa: BLE001
            log.exception("mDNS: no fue posible iniciar la escucha")
            self.stop()
            return False

    def stop(self) -> None:
        try:
            if self._zeroconf is not None:
                self._zeroconf.close()
        except Exception:  # noqa: BLE001
            pass
        finally:
            self._zeroconf = None
            self._browser = None

    def _on_state_change(self, zeroconf: Any, service_type: str, name: str, state_change: Any) -> None:
        try:
            from zeroconf import ServiceStateChange

            if state_change not in (
                ServiceStateChange.Added,
                ServiceStateChange.Updated,
            ):
                return
            info = zeroconf.get_service_info(service_type, name, timeout=2000)
            if info is None:
                return
            addresses = info.parsed_addresses()
            host = addresses[0] if addresses else "127.0.0.1"
            peer, error = verify_announcement(info.properties or {}, host, info.port or 0)
            if peer is None:
                log.warning("mDNS: anuncio rechazado de %s: %s", name, error)
                return
            if peer.mur_id == self._local_mur_id:
                return
            with self._lock:
                if peer.mur_id in self._seen:
                    return
                self._seen.add(peer.mur_id)
            self._dispatch(peer)
        except Exception:  # noqa: BLE001
            log.exception("mDNS: error procesando anuncio")

    def _dispatch(self, peer: DiscoveredPeer) -> None:
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._safe_invoke, peer)
        else:
            self._safe_invoke(peer)

    def _safe_invoke(self, peer: DiscoveredPeer) -> None:
        try:
            self._on_discover(peer)
        except Exception:  # noqa: BLE001
            log.exception("mDNS: callback de descubrimiento falló")
