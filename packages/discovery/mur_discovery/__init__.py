"""mur_discovery — descubrimiento de MURs.

Tres mecanismos iniciales:

1. **Local (mDNS)**: anuncios mínimos en la LAN; el descubrimiento no
   implica autorización automática para conectarse.
2. **Invitaciones**: códigos firmados por la identidad del emisor, con
   endpoint, caducidad y revocación (lógica en mur_social).
3. **Presentaciones sociales**: un contacto presenta a otros dos; ambas
   partes deben aceptar o rechazar (lógica en mur_social).

La conectividad remota fuera de la LAN requiere NAT/firewall/TLS
documentados en docs/SECURITY.md; un WebSocket no es una solución
automática de conectividad P2P universal.
"""

from mur_discovery.mdns import (
    PROTOCOL_VERSION,
    SERVICE_TYPE,
    DiscoveredPeer,
    MdnsAnnouncer,
    MdnsBrowser,
    build_properties,
    local_ip,
    parse_properties,
)

__all__ = [
    "DiscoveredPeer",
    "MdnsAnnouncer",
    "MdnsBrowser",
    "SERVICE_TYPE",
    "PROTOCOL_VERSION",
    "build_properties",
    "parse_properties",
    "local_ip",
]