"""Descubrimiento mDNS real en la LAN (anuncio + escucha con zeroconf).

Es una prueba de integración real: levanta un ``MdnsAnnouncer`` y un
``MdnsBrowser`` usando multicast en el host. Si el entorno no permite
multicast (p. ej. CI aislado), la prueba se omite con motivo explícito.
"""

from __future__ import annotations

import time

import pytest

from mur_discovery.mdns import MdnsAnnouncer, MdnsBrowser
from mur_kernel.ids import fingerprint
from mur_security.primitives import generate_identity_keys


def test_mdns_announce_and_browse_roundtrip():
    keys = generate_identity_keys()
    raw = keys.ed25519_public_raw()
    unique = str(int(time.time() * 1000))[-8:]
    mur_id = f"mur_mdns_test_{unique}"
    found: list = []

    browser = MdnsBrowser(
        local_mur_id=f"mur_observer_{unique}",
        on_discover=lambda peer: found.append(peer),
    )
    if not browser.start():
        pytest.skip("mDNS no disponible en este entorno (sin multicast)")
    announcer = MdnsAnnouncer(
        mur_id=mur_id,
        name="MdnsTest",
        port=9877,
        public_key_raw=raw,
        private_key_raw=keys.ed25519_private_raw(),
    )
    if not announcer.start():
        browser.stop()
        pytest.skip("mDNS no disponible en este entorno (no se pudo anunciar)")
    try:
        deadline = time.monotonic() + 20.0
        peer = None
        while time.monotonic() < deadline and peer is None:
            peer = next((p for p in found if p.mur_id == mur_id), None)
            if peer is None:
                time.sleep(0.25)
        assert peer is not None, "el anuncio mDNS no fue descubierto en 20s"
        assert peer.name == "MdnsTest"
        assert peer.endpoint.endswith("/ws/node")
        assert peer.fingerprint == fingerprint(raw.hex(), 16)
        assert peer.public_key != ""
        assert peer.signed is True
    finally:
        announcer.stop()
        browser.stop()
