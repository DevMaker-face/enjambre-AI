"""Pruebas unitarias de canales de comunicación, conversaciones y solicitudes."""

from types import SimpleNamespace

import pytest

from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_identity import IdentityStore
from mur_social import SocialService
from mur_social.models import (
    COMM_REQ_ACCEPTED,
    COMM_REQ_ACTIVE,
    COMM_REQ_BLOCKED,
    COMM_REQ_DEFERRED,
    COMM_REQ_EXPIRED,
    COMM_REQ_NEW,
    COMM_REQ_PENDING,
    COMM_REQ_REJECTED,
    COMM_REQ_STATES,
    CONN_STATE_CHANNEL_ESTABLISHED,
    CONN_STATE_CHANNEL_OPERATIONAL,
    CONN_STATE_CONNECTION_INTERRUPTED,
    CONN_STATE_CONNECTION_REVOKED,
    CONN_STATE_DISCOVERED,
    CONN_STATE_IDENTIFIED,
    CONN_STATE_LINKED,
    CONN_STATE_REQUEST_SENT,
    CONN_STATE_VALIDATED_BILATERALLY,
    CONN_STATE_VALIDATION_PENDING,
    CONN_STATES,
    CONVO_STATE_CLOSED,
    CONVO_STATE_CLOSING,
    CONVO_STATE_OPEN,
    CONVO_STATE_OPENING,
    CONVO_STATES,
    RELATION_STATES,
    STATE_BLOCKED,
    STATE_CONNECTED,
    STATE_DISCOVERED,
    STATE_INVITED,
    STATE_PENDING,
    CommunicationChannel,
    CommunicationRequest,
    Conversation,
    Relationship,
)

import mur_cognition.models  # noqa: F401
import mur_cooperation.models  # noqa: F401
import mur_governance.models  # noqa: F401
import mur_knowledge.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_providers.models  # noqa: F401
import mur_social.models  # noqa: F401
import mur_transport.models  # noqa: F401


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    engine = create_engine_for(data_dir)
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    identity = IdentityStore(data_dir).load_or_create(name="SocialTest")
    from mur_governance import GovernanceService
    from mur_kernel.events import EventBus

    bus = EventBus()
    gov = GovernanceService(uow, identity.mur_id, bus)
    return SimpleNamespace(
        data_dir=data_dir,
        uow=uow,
        identity=identity,
        bus=bus,
        gov=gov,
        social=SocialService(uow, identity, gov),
    )


class TestRelationshipStates:
    def test_all_states_defined(self):
        assert STATE_DISCOVERED in RELATION_STATES
        assert STATE_INVITED in RELATION_STATES
        assert STATE_PENDING in RELATION_STATES
        assert STATE_CONNECTED in RELATION_STATES
        assert STATE_BLOCKED in RELATION_STATES

    def test_create_and_get_relationship(self, env):
        rel = env.social.discover(
            {
                "mur_id": "mur_peer_1",
                "name": "Peer1",
                "public_key": "ik-peer1",
                "capabilities": ["translation"],
            }
        )
        assert rel.state == STATE_DISCOVERED
        assert rel.capabilities == ["translation"]

        fetched = env.social.get("mur_peer_1")
        assert fetched is not None
        assert fetched.state == STATE_DISCOVERED

    def test_relationship_transitions(self, env):
        env.social.discover(
            {"mur_id": "mur_peer_2", "name": "Peer2", "public_key": "ik-peer2"}
        )
        # DISCOVERED -> CONNECTED
        env.social.social = env.social  # no-op
        env.social.accept_connection("mur_peer_2")
        assert env.social.get("mur_peer_2").state == STATE_CONNECTED

    def test_block_prevails(self, env):
        env.social.discover(
            {"mur_id": "mur_peer_3", "name": "Peer3", "public_key": "ik-peer3"}
        )
        env.social.block("mur_peer_3")
        assert env.social.get("mur_peer_3").state == STATE_BLOCKED
        # descrubrir de nuevo no desbloquea
        env.social.discover(
            {"mur_id": "mur_peer_3", "name": "Peer3", "public_key": "ik-peer3"}
        )
        assert env.social.get("mur_peer_3").state == STATE_BLOCKED


class TestCommunicationChannels:
    def test_create_and_get_channel(self, env):
        channel = env.social.create_or_get_channel(
            "mur_peer_channel",
            endpoint="ws://127.0.0.1:9/ws/node",
            presented_ik_b64="ik-channel",
        )
        assert channel["peer_mur_id"] == "mur_peer_channel"
        assert channel["state"] == CONN_STATE_DISCOVERED
        assert channel["endpoint"] == "ws://127.0.0.1:9/ws/node"

        # re-crear no debe duplicar
        channel2 = env.social.create_or_get_channel("mur_peer_channel")
        assert channel2["channel_id"] == channel["channel_id"]

        fetched = env.social.get_channel("mur_peer_channel")
        assert fetched is not None
        assert fetched["channel_id"] == channel["channel_id"]

    def test_channel_state_transitions(self, env):
        env.social.create_or_get_channel("mur_peer_chan", endpoint="ws://x/ws")

        # DISCOVERED -> IDENTIFIED
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_IDENTIFIED
        )
        assert ch["state"] == CONN_STATE_IDENTIFIED

        # IDENTIFIED -> REQUEST_SENT
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_REQUEST_SENT
        )
        assert ch["state"] == CONN_STATE_REQUEST_SENT

        # REQUEST_SENT -> VALIDATION_PENDING
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_VALIDATION_PENDING
        )
        assert ch["state"] == CONN_STATE_VALIDATION_PENDING

        # VALIDATION_PENDING -> VALIDATED_BILATERALLY
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_VALIDATED_BILATERALLY
        )
        assert ch["state"] == CONN_STATE_VALIDATED_BILATERALLY

        # VALIDATED_BILATERALLY -> LINKED
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_LINKED
        )
        assert ch["state"] == CONN_STATE_LINKED

        # LINKED -> CHANNEL_ESTABLISHED
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_CHANNEL_ESTABLISHED
        )
        assert ch["state"] == CONN_STATE_CHANNEL_ESTABLISHED

        # CHANNEL_ESTABLISHED -> CHANNEL_OPERATIONAL
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_CHANNEL_OPERATIONAL
        )
        assert ch["state"] == CONN_STATE_CHANNEL_OPERATIONAL

        # CHANNEL_OPERATIONAL -> CONNECTION_INTERRUPTED
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_CONNECTION_INTERRUPTED
        )
        assert ch["state"] == CONN_STATE_CONNECTION_INTERRUPTED

        # CONNECTION_INTERRUPTED -> CHANNEL_OPERATIONAL
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_CHANNEL_OPERATIONAL
        )
        assert ch["state"] == CONN_STATE_CHANNEL_OPERATIONAL

        # CHANNEL_OPERATIONAL -> CONNECTION_REVOKED
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_CONNECTION_REVOKED
        )
        assert ch["state"] == CONN_STATE_CONNECTION_REVOKED

        # CONNECTION_REVOKED -> DISCOVERED
        ch = env.social.update_channel_state(
            "mur_peer_chan", CONN_STATE_DISCOVERED
        )
        assert ch["state"] == CONN_STATE_DISCOVERED

    def test_invalid_transition_rejected(self, env):
        env.social.create_or_get_channel("mur_peer_inv", endpoint="ws://x/ws")
        # Avanzar hasta CONNECTION_INTERRUPTED paso a paso
        env.social.update_channel_state("mur_peer_inv", CONN_STATE_IDENTIFIED)
        env.social.update_channel_state("mur_peer_inv", CONN_STATE_REQUEST_SENT)
        env.social.update_channel_state("mur_peer_inv", CONN_STATE_VALIDATION_PENDING)
        env.social.update_channel_state(
            "mur_peer_inv", CONN_STATE_VALIDATED_BILATERALLY
        )
        env.social.update_channel_state("mur_peer_inv", CONN_STATE_LINKED)
        env.social.update_channel_state(
            "mur_peer_inv", CONN_STATE_CHANNEL_ESTABLISHED
        )
        env.social.update_channel_state(
            "mur_peer_inv", CONN_STATE_CHANNEL_OPERATIONAL
        )
        env.social.update_channel_state(
            "mur_peer_inv", CONN_STATE_CONNECTION_INTERRUPTED
        )
        # INTERRUPTED -> REVOKED no es una transición directa permitida
        with pytest.raises(Exception):
            env.social.update_channel_state(
                "mur_peer_inv", CONN_STATE_CONNECTION_REVOKED
            )

    def test_list_channels(self, env):
        env.social.create_or_get_channel("mur_ch_1", endpoint="ws://1/ws")
        env.social.create_or_get_channel("mur_ch_2", endpoint="ws://2/ws")
        channels = env.social.list_channels()
        assert len(channels) == 2

        operational = env.social.list_channels(state=CONN_STATE_DISCOVERED)
        assert len(operational) == 2


class TestCommunicationRequests:
    def test_create_and_respond_request(self, env):
        req = env.social.create_communication_request(
            "mur_peer_req", purpose="hablar de proyecto", expires_in_hours=24
        )
        assert req["state"] == COMM_REQ_PENDING
        assert req["purpose"] == "hablar de proyecto"
        assert req["peer_mur_id"] == "mur_peer_req"

        # No se puede crear otra solicitud activa al mismo par
        with pytest.raises(Exception):
            env.social.create_communication_request(
                "mur_peer_req", purpose="otro tema", expires_in_hours=24
            )

        # Listar solicitudes
        requests = env.social.list_communication_requests()
        assert len(requests) == 1

        # Responder (ACEPTED)
        accepted = env.social.respond_communication_request(
            req["request_id"], COMM_REQ_ACCEPTED, "aceptada"
        )
        assert accepted["state"] == COMM_REQ_ACCEPTED
        assert accepted["response_reason"] == "aceptada"

        # No se puede responder dos veces
        with pytest.raises(Exception):
            env.social.respond_communication_request(
                req["request_id"], COMM_REQ_REJECTED, "tarde"
            )

    def test_all_states_defined(self):
        assert COMM_REQ_NEW in COMM_REQ_STATES
        assert COMM_REQ_PENDING in COMM_REQ_STATES
        assert COMM_REQ_ACCEPTED in COMM_REQ_STATES
        assert COMM_REQ_ACTIVE in COMM_REQ_STATES
        assert COMM_REQ_DEFERRED in COMM_REQ_STATES
        assert COMM_REQ_REJECTED in COMM_REQ_STATES
        assert COMM_REQ_BLOCKED in COMM_REQ_STATES
        assert COMM_REQ_EXPIRED in COMM_REQ_STATES

    def test_expire_requests(self, env):
        from datetime import timedelta

        from mur_kernel.clock import iso, utcnow

        # Crear solicitud ya expirada
        past = iso(utcnow() - timedelta(hours=1))
        env.social.create_communication_request(
            "mur_peer_exp", purpose="caducada", expires_in_hours=-1
        )
        expired_count = env.social.expire_communication_requests()
        assert expired_count >= 1

    def test_self_request_rejected(self, env):
        with pytest.raises(Exception):
            env.social.create_communication_request(
                env.identity.mur_id, purpose="auto", expires_in_hours=24
            )

    def test_blocked_peer_request_rejected(self, env):
        env.social.discover(
            {"mur_id": "mur_peer_blocked_req", "name": "B", "public_key": "ik"}
        )
        env.social.block("mur_peer_blocked_req")
        with pytest.raises(Exception):
            env.social.create_communication_request(
                "mur_peer_blocked_req", purpose="bloqueado", expires_in_hours=24
            )


class TestConversations:
    def test_open_and_close_conversation(self, env):
        # Primero crear canal y avanzar a OPERATIONAL paso a paso
        env.social.create_or_get_channel(
            "mur_peer_conv", endpoint="ws://conv/ws"
        )
        for st in [
            CONN_STATE_IDENTIFIED,
            CONN_STATE_REQUEST_SENT,
            CONN_STATE_VALIDATION_PENDING,
            CONN_STATE_VALIDATED_BILATERALLY,
            CONN_STATE_LINKED,
            CONN_STATE_CHANNEL_ESTABLISHED,
            CONN_STATE_CHANNEL_OPERATIONAL,
        ]:
            env.social.update_channel_state("mur_peer_conv", st)

        # Abrir conversación (estado OPENING)
        conv = env.social.open_conversation("mur_peer_conv")
        assert conv["state"] == CONVO_STATE_OPENING
        assert conv["initiator_mur_id"] == env.identity.mur_id
        assert conv["peer_mur_id"] == "mur_peer_conv"

        # No se puede abrir otra conversación abierta al mismo par
        with pytest.raises(Exception):
            env.social.open_conversation("mur_peer_conv")

        # El destinatario confirma (OPENING -> OPEN)
        confirmed = env.social.confirm_conversation_open(
            conv["conversation_id"], "mur_peer_conv"
        )
        assert confirmed["state"] == CONVO_STATE_OPEN

        # Cerrar conversación (OPEN -> CLOSED)
        closed = env.social.close_conversation(
            conv["conversation_id"], "mur_peer_conv", reason="finalizada"
        )
        assert closed["state"] == CONVO_STATE_CLOSED
        assert closed["close_reason"] == "finalizada"

    def test_conversation_states_defined(self):
        assert CONVO_STATE_OPENING in CONVO_STATES
        assert CONVO_STATE_OPEN in CONVO_STATES
        assert CONVO_STATE_CLOSING in CONVO_STATES
        assert CONVO_STATE_CLOSED in CONVO_STATES

    def test_close_nonexistent_conversation(self, env):
        with pytest.raises(Exception):
            env.social.close_conversation("no-existe", "mur_x", reason="x")

    def test_list_conversations(self, env):
        env.social.create_or_get_channel(
            "mur_peer_list", endpoint="ws://list/ws"
        )
        for st in [
            CONN_STATE_IDENTIFIED,
            CONN_STATE_REQUEST_SENT,
            CONN_STATE_VALIDATION_PENDING,
            CONN_STATE_VALIDATED_BILATERALLY,
            CONN_STATE_LINKED,
            CONN_STATE_CHANNEL_ESTABLISHED,
            CONN_STATE_CHANNEL_OPERATIONAL,
        ]:
            env.social.update_channel_state("mur_peer_list", st)
        conv = env.social.open_conversation("mur_peer_list")
        env.social.confirm_conversation_open(
            conv["conversation_id"], "mur_peer_list"
        )
        conversations = env.social.list_conversations()
        assert len(conversations) == 1

        open_convs = env.social.list_conversations(state=CONVO_STATE_OPEN)
        assert len(open_convs) == 1

    def test_get_conversation(self, env):
        env.social.create_or_get_channel(
            "mur_peer_get", endpoint="ws://get/ws"
        )
        for st in [
            CONN_STATE_IDENTIFIED,
            CONN_STATE_REQUEST_SENT,
            CONN_STATE_VALIDATION_PENDING,
            CONN_STATE_VALIDATED_BILATERALLY,
            CONN_STATE_LINKED,
            CONN_STATE_CHANNEL_ESTABLISHED,
            CONN_STATE_CHANNEL_OPERATIONAL,
        ]:
            env.social.update_channel_state("mur_peer_get", st)
        conv = env.social.open_conversation("mur_peer_get")
        fetched = env.social.get_conversation(conv["conversation_id"])
        assert fetched is not None
        assert fetched["conversation_id"] == conv["conversation_id"]
        assert env.social.get_conversation("no-existe") is None


class TestEstablishConnectionBilaterally:
    def test_full_bilateral_flow(self, env):
        result = env.social.establish_connection_bilaterally(
            "mur_peer_bilateral",
            peer_profile={
                "mur_id": "mur_peer_bilateral",
                "name": "Bilateral",
                "public_key": "ik-bilateral",
                "capabilities": ["translation", "review"],
            },
            presented_ik_b64="ik-bilateral",
            endpoint="ws://127.0.0.1:99/ws/node",
            auto_accept=True,
        )
        assert result["auto_accept"] is True
        assert result["relationship"].state == STATE_CONNECTED
        assert result["channel"]["state"] == CONN_STATE_CHANNEL_OPERATIONAL
        assert result["channel"]["peer_mur_id"] == "mur_peer_bilateral"

        # La relación y el canal persisten
        rel = env.social.get("mur_peer_bilateral")
        assert rel.state == STATE_CONNECTED
        ch = env.social.get_channel("mur_peer_bilateral")
        assert ch["state"] == CONN_STATE_CHANNEL_OPERATIONAL

    def test_bilateral_without_auto_accept(self, env):
        result = env.social.establish_connection_bilaterally(
            "mur_peer_manual",
            peer_profile={
                "mur_id": "mur_peer_manual",
                "name": "Manual",
                "public_key": "ik-manual",
            },
            presented_ik_b64="ik-manual",
            auto_accept=False,
        )
        assert result["auto_accept"] is False
        assert result["relationship"].state == STATE_CONNECTED
        # El canal queda en VALIDATION_PENDING (no operativo)
        assert result["channel"]["state"] == CONN_STATE_VALIDATION_PENDING

    def test_self_connection_rejected(self, env):
        with pytest.raises(Exception):
            env.social.establish_connection_bilaterally(
                env.identity.mur_id,
                peer_profile={
                    "mur_id": env.identity.mur_id,
                    "name": "Self",
                    "public_key": "ik-self",
                },
                presented_ik_b64="ik-self",
            )

    def test_blocked_peer_connection_rejected(self, env):
        env.social.discover(
            {
                "mur_id": "mur_peer_blocked_conn",
                "name": "Blocked",
                "public_key": "ik-blocked",
            }
        )
        env.social.block("mur_peer_blocked_conn")
        with pytest.raises(Exception):
            env.social.establish_connection_bilaterally(
                "mur_peer_blocked_conn",
                peer_profile={
                    "mur_id": "mur_peer_blocked_conn",
                    "name": "Blocked",
                    "public_key": "ik-blocked",
                },
                presented_ik_b64="ik-blocked",
            )

    def test_key_mismatch_rejected(self, env):
        env.social.discover(
            {
                "mur_id": "mur_peer_key_mismatch",
                "name": "Mismatch",
                "public_key": "ik-original",
            }
        )
        with pytest.raises(Exception):
            env.social.establish_connection_bilaterally(
                "mur_peer_key_mismatch",
                peer_profile={
                    "mur_id": "mur_peer_key_mismatch",
                    "name": "Mismatch",
                    "public_key": "ik-different",
                },
                presented_ik_b64="ik-different",
            )