"""Descubrimiento mDNS: propiedades TXT, registro en el nodo y anti-suplantación.

Cubre el descubrimiento LAN de otros MUR (sección B de los requisitos):
- El anuncio publica identificador, huella y clave pública Ed25519 (``ik``).
- El endpoint anunciado apunta a la ruta real del WebSocket del nodo
  (``/ws/node``), no a una ruta inexistente.
- El nodo registra al par como DESCUBIERTO (nunca conecta automáticamente)
  con su clave pública y su endpoint.
- Un anuncio con huella incoherente con la clave se rechaza con incidente.
"""

from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

from mur_discovery.mdns import (
    DiscoveredPeer,
    MdnsAnnouncer,
    build_properties,
    parse_properties,
)
from mur_kernel.ids import fingerprint
from mur_node.config import NodeConfig
from mur_node.container import NodeContainer
from mur_security.primitives import generate_identity_keys


def _sample_keys():
    return generate_identity_keys()


class TestProperties:
    def test_build_properties_contains_identity_material(self):
        keys = _sample_keys()
        raw = keys.ed25519_public_raw()
        props = build_properties("mur_abc", "Alfa", raw)
        assert props["v"] == "1.0"
        assert props["mid"] == "mur_abc"
        assert props["name"] == "Alfa"
        assert props["fp"] == fingerprint(raw.hex(), 16)
        # la clave pública viaja en base64 y corresponde a la huella
        assert base64.b64decode(props["ik"]) == raw

    def test_parse_properties_roundtrip(self):
        keys = _sample_keys()
        raw = keys.ed25519_public_raw()
        props = build_properties("mur_abc", "Alfa", raw)
        # zeroconf suele entregar claves y valores como bytes
        wire = {k.encode(): v.encode() for k, v in props.items()}
        peer = parse_properties(wire, "192.168.1.50", 8101)
        assert peer is not None
        assert peer.mur_id == "mur_abc"
        assert peer.name == "Alfa"
        assert peer.fingerprint == props["fp"]
        assert peer.public_key == props["ik"]
        # la ruta debe ser la real del nodo MUR
        assert peer.endpoint == "ws://192.168.1.50:8101/ws/node"
        assert peer.protocol_version == "1.0"

    def test_parse_properties_without_key_is_accepted(self):
        peer = parse_properties(
            {"mid": "mur_old", "fp": "abc", "name": "Old"}, "127.0.0.1", 9
        )
        assert peer is not None
        assert peer.public_key == ""
        assert peer.endpoint == "ws://127.0.0.1:9/ws/node"

    def test_parse_properties_rejects_incomplete(self):
        assert parse_properties({"mid": "", "fp": "abc"}, "h", 1) is None
        assert parse_properties({"mid": "mur", "fp": ""}, "h", 1) is None
        assert parse_properties({}, "h", 1) is None

    def test_discovered_peer_to_dict(self):
        peer = DiscoveredPeer(
            mur_id="mur_1", name="Uno", endpoint="ws://h:1/ws/node",
            fingerprint="ff", protocol_version="1.0", public_key="ik",
        )
        data = peer.to_dict()
        assert data["mur_id"] == "mur_1"
        assert data["mechanism"] == "mdns"
        assert data["public_key"] == "ik"


@pytest.fixture
def container(tmp_path):
    config = NodeConfig(
        data_dir=tmp_path / "data",
        host="127.0.0.1",
        port=8401,
        mdns_enabled=False,
        name="DiscoveryTest",
    )
    return NodeContainer(config)


class TestNodeDiscoveryRegistration:
    def test_valid_mdns_discovery_registers_peer_without_connecting(self, container):
        keys = _sample_keys()
        raw = keys.ed25519_public_raw()
        peer = DiscoveredPeer(
            mur_id="mur_descubierto",
            name="Descubierto",
            endpoint="ws://192.168.1.60:8101/ws/node",
            fingerprint=fingerprint(raw.hex(), 16),
            protocol_version="1.0",
            public_key=base64.b64encode(raw).decode("ascii"),
        )

        container._on_mdns_discover(peer)

        relationship = container.social.get("mur_descubierto")
        assert relationship is not None
        assert relationship.state == "DISCOVERED"  # nunca CONNECTED automáticamente
        assert container.social.peer_endpoint("mur_descubierto") == peer.endpoint
        assert relationship.peer_ed25519_pub == peer.public_key
        assert relationship.peer_profile["name"] == "Descubierto"

    def test_mdns_fingerprint_mismatch_rejected_with_incident(self, container):
        keys = _sample_keys()
        peer = DiscoveredPeer(
            mur_id="mur_falso",
            name="Impostor",
            endpoint="ws://192.168.1.61:8101/ws/node",
            fingerprint="0000000000000000",  # no corresponde a la clave
            protocol_version="1.0",
            public_key=base64.b64encode(keys.ed25519_public_raw()).decode("ascii"),
        )

        container._on_mdns_discover(peer)

        assert container.social.get("mur_falso") is None
        incidents = container.obs.recent_incidents()
        assert any(
            i["detail"].get("stage") == "mdns_fingerprint_mismatch"
            for i in incidents
        )

    def test_corrupt_public_key_rejected_with_incident(self, container):
        peer = DiscoveredPeer(
            mur_id="mur_corrupto",
            name="Corrupto",
            endpoint="ws://192.168.1.62:8101/ws/node",
            fingerprint="abcd",
            protocol_version="1.0",
            public_key="esto-no-es-base64!!",
        )
        container._on_mdns_discover(peer)
        assert container.social.get("mur_corrupto") is None
        assert any(
            i["detail"].get("stage") == "mdns_fingerprint_mismatch"
            for i in container.obs.recent_incidents()
        )


class TestAnnouncerWithoutLoop:
    def test_announcer_start_stop_outside_event_loop(self, tmp_path):
        """El anunciador puede iniciarse y detenerse (zeroconf en hilo propio)."""
        keys = _sample_keys()
        announcer = MdnsAnnouncer(
            mur_id="mur_ann_test",
            name="AnnTest",
            port=8999,
            public_key_raw=keys.ed25519_public_raw(),
        )
        started = announcer.start(host_ip="127.0.0.1")
        try:
            # En entornos sin multicast (p. ej. CI restringido) start devuelve False.
            assert isinstance(started, bool)
        finally:
            announcer.stop()
