"""Utilidades de red del nodo: IP de la LAN (Wi-Fi/Ethernet) del dispositivo.

En un APK Android el truco UDP clásico (``connect(("8.8.8.8", 80))``) sigue
la ruta por defecto, que puede ser una VPN (``tun0``); el QR resultante sería
inalcanzable desde la LAN. Por eso primero se busca una interfaz local real
(``wlan*``, ``eth*``, ``ap*``) con ``ioctl(SIOCGIFADDR)`` y solo si no hay se
usa el truco UDP (comportamiento de siempre en Windows/PC).
"""

from __future__ import annotations

import socket
import struct

_SIOCGIFADDR = 0x8915  # Linux / Android


def _ip_de_interfaz(nombre: str) -> str | None:
    try:
        import fcntl  # solo Linux/Android
    except ImportError:
        return None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            peticion = struct.pack("256s", nombre.encode("utf-8")[:15])
            respuesta = fcntl.ioctl(sock.fileno(), _SIOCGIFADDR, peticion)
            return socket.inet_ntoa(respuesta[20:24])
    except OSError:
        return None


def _nombres_interfaces() -> list[str]:
    try:
        return [nombre for _, nombre in socket.if_nameindex()]
    except (AttributeError, OSError):
        return []


def lan_ip() -> str:
    """IP del dispositivo alcanzable desde la LAN (evita VPN y loopback)."""
    nombres = _nombres_interfaces()
    preferidas = [
        n for n in nombres if n.startswith(("wlan", "eth", "ap", "swlan"))
    ]
    otras = [
        n
        for n in nombres
        if n not in preferidas
        and not n.startswith(("lo", "tun", "rmnet", "dummy", "docker", "vEthernet"))
    ]
    for nombre in [*preferidas, *otras]:
        ip = _ip_de_interfaz(nombre)
        if ip and not ip.startswith(("127.", "169.254.")):
            return ip
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
