"""Descubrimiento local por mDNS (LAN).

Cada MUR puede anunciar su disponibilidad con información mínima
(identificador, huella de clave pública, endpoint y versión de
protocolo). El descubrimiento NO implica autorización automática para
conectarse: la conexión exige invitación válida o aceptación explícita.

Implementación con ``zeroconf`` (API síncrona en hilo propio, puentes
hacia el loop de asyncio con ``call_soon_threadsafe``).
"""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
from dataclasses import dataclass
from typing import Any, Callable

from mur_kernel.ids import fingerprint

log = logging.getLogger("mur.discovery")

SERVICE_TYPE = "_mur._tcp.local."
PROTOCOL_VERSION = "1.0"


@dataclass(frozen=True)
class DiscoveredPeer:
    """Resultado de un anuncio mDNS."""

    mur_id: str
    name: str
    endpoint: str
    fingerprint: str
    protocol_version: str
    public_key: str = ""  # Ed25519 en base64 (propiedad TXT 'ik')

    def to_dict(self) -> dict[str, Any]:
        return {
            "mur_id": self.mur_id,
            "name": self.name,
            "endpoint": self.endpoint,
            "fingerprint": self.fingerprint,
            "protocol_version": self.protocol_version,
            "public_key": self.public_key,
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


def build_properties(mur_id: str, name: str, public_key_raw: bytes) -> dict[str, str]:
    """Propiedades TXT del anuncio (mínimas y acotadas).

    ``ik`` permite al descubridor registrar la clave pública del par y
    comprobar que la huella ``fp`` le corresponde; el anuncio LAN sigue
    siendo TOFU (no autentica por sí solo).
    """
    import base64

    return {
        "v": PROTOCOL_VERSION,
        "mid": mur_id,
        "fp": fingerprint(public_key_raw.hex(), 16),
        "name": name[:63],
        "ik": base64.b64encode(public_key_raw).decode("ascii"),
    }


def parse_properties(
    properties: dict[Any, Any], host: str, port: int
) -> DiscoveredPeer | None:
    """Convierte las propiedades TXT en un par descubierto (o None)."""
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
        protocol_version=decoded.get("v", PROTOCOL_VERSION),
        public_key=decoded.get("ik", ""),
    )


class MdnsAnnouncer:
    """Anuncia la disponibilidad de este MUR en la LAN."""

    def __init__(
        self,
        mur_id: str,
        name: str,
        port: int,
        public_key_raw: bytes,
        enabled: bool = True,
    ) -> None:
        self._mur_id = mur_id
        self._name = name
        self._port = port
        self._public_key_raw = public_key_raw
        self._enabled = enabled
        self._zeroconf = None
        self._info = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self, host_ip: str | None = None) -> bool:
        if not self._enabled:
            return False
        try:
            from zeroconf import ServiceInfo, Zeroconf

            ip = host_ip or local_ip()
            # use_asyncio=False: zeroconf usa su propio loop en un hilo.
            # Con el loop del nodo (que ya está corriendo) el registro
            # síncrono bloquearía ese loop (EventLoopBlocked).
            self._zeroconf = Zeroconf(use_asyncio=False)
            self._info = ServiceInfo(
                type_=SERVICE_TYPE,
                name=f"{self._mur_id}.{SERVICE_TYPE}",
                addresses=[socket.inet_aton(ip)],
                port=self._port,
                properties=build_properties(self._mur_id, self._name, self._public_key_raw),
                server=f"{self._mur_id}.local.",
            )
            self._zeroconf.register_service(self._info)
            log.info("mDNS: anunciando %s en %s:%s", self._mur_id, ip, self._port)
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
            peer = parse_properties(info.properties or {}, host, info.port or 0)
            if peer is None or peer.mur_id == self._local_mur_id:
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