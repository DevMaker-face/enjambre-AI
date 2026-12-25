"""Endurecimiento a nivel de nodo: suplantación en handlers de conexión."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from mur_kernel.events import EventBus
from mur_node.config import NodeConfig
from mur_node.container import NodeContainer
from mur_transport import MessageType, build_envelope


@pytest.fixture
def container(tmp_path):
    config = NodeConfig(
        data_dir=tmp_path / "data",
        host="127.0.0.1",
        port=8399,
        mdns_enabled=False,
        name="Hardening",
    )
    return NodeContainer(config)


class _SendCapture:
    def __init__(self):
        self.sent = []

    async def send(self, peer, msg_type, payload, **kwargs):
        self.sent.append((peer, msg_type, payload))
        return None


@pytest.fixture
def capture(container, monkeypatch):
    cap = _SendCapture()

    async def fake_send(peer, msg_type, payload, **kwargs):
        return await cap.send(peer, msg_type, payload, **kwargs)

    monkeypatch.setattr(container.transport, "send", fake_send)
    return cap


class TestImpersonation:
    async def test_profile_mur_id_mismatch_rejected(self, container, capture):
        envelope = build_envelope(
            "mur_atacante",
            container.mur_id,
            MessageType.CONNECTION_REQUEST,
            {"profile": {"mur_id": "mur_victima", "public_key": ""}, "invite_id": None},
        )
        conn = SimpleNamespace(peer_ed25519_pub=b"\x02" * 32)
        await container._on_connection_request(envelope, conn)
        # se registró el intento de suplantación
        incidents = container.obs.recent_incidents()
        assert any(
            i["detail"].get("stage") == "impersonation_attempt" for i in incidents
        )
        # se rechazó la conexión
        assert capture.sent and capture.sent[0][1] == MessageType.CONNECTION_REJECT
        # no se creó relación con el impostor
        assert container.social.get("mur_victima") is None

    async def test_self_connection_request_rejected(self, container, capture):
        envelope = build_envelope(
            container.mur_id,
            container.mur_id,
            MessageType.CONNECTION_REQUEST,
            {"profile": {"mur_id": container.mur_id, "public_key": ""}, "invite_id": None},
        )
        conn = SimpleNamespace(peer_ed25519_pub=b"\x03" * 32)
        await container._on_connection_request(envelope, conn)
        incidents = container.obs.recent_incidents()
        assert any(
            i["detail"].get("stage") == "impersonation_attempt" for i in incidents
        )
        assert capture.sent and capture.sent[0][1] == MessageType.CONNECTION_REJECT

    async def test_legitimate_request_proceeds_to_pending(self, container, capture):
        peer_id = "mur_legitimo"
        envelope = build_envelope(
            peer_id,
            container.mur_id,
            MessageType.CONNECTION_REQUEST,
            {
                "profile": {
                    "mur_id": peer_id,
                    "name": "Legítimo",
                    "public_key": "",
                    "endpoint": "ws://127.0.0.1:7/ws/node",
                    "capabilities": ["translation"],
                },
                "invite_id": None,
            },
        )
        conn = SimpleNamespace(peer_ed25519_pub=b"\x04" * 32)
        await container._on_connection_request(envelope, conn)
        relationship = container.social.get(peer_id)
        assert relationship is not None
        # sin política de auto-aceptación: queda PENDIENTE, nunca CONNECTED
        assert relationship.state == "PENDING"
        assert not capture.sent  # sin aceptaciones automáticas
        # el endpoint quedó registrado para futuras conexiones
        assert container.social.peer_endpoint(peer_id) == "ws://127.0.0.1:7/ws/node"

    async def test_profile_update_with_foreign_mur_id_ignored(self, container, capture):
        peer_id = "mur_contacto"
        container.social.discover({"mur_id": peer_id, "public_key": "", "capabilities": []})
        envelope = build_envelope(
            peer_id,
            container.mur_id,
            MessageType.PROFILE_UPDATE,
            {"profile": {"mur_id": "mur_otro", "capabilities": ["x"]}},
        )
        conn = SimpleNamespace(peer_ed25519_pub=b"\x05" * 32)
        await container._on_profile_update(envelope, conn)
        incidents = container.obs.recent_incidents()
        assert any(
            i["detail"].get("stage") == "profile_update_mismatch" for i in incidents
        )
        relationship = container.social.get(peer_id)
        assert relationship.capabilities == []  # el anuncio ajeno no se aplicó