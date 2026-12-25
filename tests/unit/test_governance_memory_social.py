"""Pruebas unitarias de gobernanza, memoria y red social."""

from types import SimpleNamespace

import pytest

from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_kernel.errors import (
    Conflict,
    GovernanceDenied,
    NotFound,
    PeerBlocked,
    SecurityError,
)
from mur_kernel.events import EventBus
from mur_identity import IdentityStore
from mur_governance import GovernanceService
from mur_memory import MemoryRepository
from mur_memory.models import (
    CATEGORY_EPISODIC,
    CATEGORY_KNOWLEDGE,
    PRIVACY_PRIVATE,
    PRIVACY_SHARED,
)
from mur_social import SocialService

# Importar todos los modelos para que Base.metadata los conozca
import mur_governance.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_social.models  # noqa: F401


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    engine = create_engine_for(data_dir)
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    identity = IdentityStore(data_dir).load_or_create(name="Tester")
    bus = EventBus()
    gov = GovernanceService(uow, identity.mur_id, bus)
    return SimpleNamespace(
        data_dir=data_dir,
        engine=engine,
        uow=uow,
        identity=identity,
        gov=gov,
        bus=bus,
        memory=MemoryRepository(uow),
        social=SocialService(uow, identity, gov),
    )


class TestGovernance:
    def test_private_memory_never_shared(self, env):
        decision = env.gov.check("share_data", {"privacy": "PRIVATE"})
        assert not decision.allowed
        assert "privada" in decision.reason

    def test_shareable_data_allowed(self, env):
        decision = env.gov.check("share_data", {"privacy": "SHARED"})
        assert decision.allowed

    def test_tool_whitelist(self, env):
        assert env.gov.check("run_tool", {"tool": "echo"}).allowed
        denied = env.gov.check("run_tool", {"tool": "borrar_todo"})
        assert not denied.allowed

    def test_tools_can_be_disabled(self, env):
        env.gov.update(allow_tool_execution=False)
        assert not env.gov.check("run_tool", {"tool": "echo"}).allowed

    def test_connection_auto_accept_requires_policy(self, env):
        decision = env.gov.check(
            "auto_accept_connection", {"valid_invitation": True}
        )
        assert not decision.allowed
        assert decision.requires_user
        env.gov.update(auto_accept_connections=True)
        assert env.gov.check("auto_accept_connection", {"valid_invitation": True}).allowed
        # sin invitación válida nunca hay auto-aceptación
        assert not env.gov.check("auto_accept_connection", {"valid_invitation": False}).allowed

    def test_collab_budget_limits(self, env):
        assert env.gov.check("request_collab", {"budget_units": 10}).allowed
        too_big = env.gov.check("request_collab", {"budget_units": 10_000})
        assert not too_big.allowed
        assert too_big.rule == "policy:task-budget"
        daily = env.gov.check("request_collab", {"budget_units": 10, "daily_spent_units": 495})
        assert not daily.allowed
        assert daily.rule == "policy:daily-budget"

    def test_delegation_depth_and_participants(self, env):
        assert not env.gov.check("request_collab", {"delegation_depth": 2}).allowed
        assert not env.gov.check("request_collab", {"participants": 4}).allowed
        assert env.gov.check("request_collab", {"delegation_depth": 1}).allowed

    def test_cycle_detection_is_hard_rule(self, env):
        decision = env.gov.check("request_collab", {"cycle_in_path": True})
        assert not decision.allowed
        assert decision.rule == "hard:cycle"

    def test_block_prevails_over_everything(self, env):
        for action in ("accept_task", "request_collab", "share_data", "run_tool"):
            decision = env.gov.check(action, {"peer_blocked": True, "tool": "echo"})
            assert not decision.allowed
            assert decision.rule == "hard:block"

    def test_remote_code_execution_forbidden(self, env):
        assert not env.gov.check("run_tool", {"remote_code_execution": True}).allowed

    def test_unknown_policy_key_rejected(self, env):
        with pytest.raises(GovernanceDenied):
            env.gov.update(clave_inventada=1)

    def test_policy_can_set_arbitrary_participants_and_depth(self, env):
        """Sin límites duros: el operador puede configurar cualquier cantidad
        de participantes y profundidad de delegación."""
        env.gov.update(max_delegation_depth=99, max_collab_participants=99)
        policy = env.gov.policy()
        assert policy.get("max_delegation_depth") == 99
        assert policy.get("max_collab_participants") == 99

    def test_accept_task_requires_user_by_default(self, env):
        decision = env.gov.check("accept_task", {})
        assert not decision.allowed
        assert decision.requires_user
        env.gov.update(auto_accept_collabs=True)
        assert env.gov.check("accept_task", {}).allowed


class TestMemory:
    def test_add_list_get_delete(self, env):
        record = env.memory.add(
            CATEGORY_EPISODIC, kind="resultado", title="Tarea 1 completada",
            body={"score": 3}, text_content="la tarea 1 terminó bien",
        )
        assert env.memory.get(record.id).title == "Tarea 1 completada"
        assert len(env.memory.list()) == 1
        env.memory.delete(record.id)
        assert env.memory.list() == []
        with pytest.raises(NotFound):
            env.memory.get(record.id)

    def test_search_by_text(self, env):
        env.memory.add(CATEGORY_EPISODIC, title="Informe bioinformática", text_content="secuencias genómicas")
        env.memory.add(CATEGORY_EPISODIC, title="Notas varias", text_content="compra pan")
        results = env.memory.search("genómicas")
        assert results and results[0]["title"] == "Informe bioinformática"
        assert env.memory.search("pan")[0]["title"] == "Notas varias"

    def test_invalid_category_rejected(self, env):
        with pytest.raises(ValueError):
            env.memory.add("CATEGORIA_FALSA", title="x")

    def test_privacy_default_is_private_and_filters_sharing(self, env):
        record = env.memory.add(CATEGORY_KNOWLEDGE, title="k", privacy=PRIVACY_PRIVATE)
        shared_record = env.memory.add(CATEGORY_KNOWLEDGE, title="k2", privacy=PRIVACY_SHARED)
        assert not env.memory.shareable(record)
        assert env.memory.shareable(shared_record)

    def test_expired_records_purged(self, env):
        env.memory.add(CATEGORY_EPISODIC, title="caduco", expires_at="2020-01-01T00:00:00Z")
        assert env.memory.list() == []
        assert env.memory.purge_expired() == 1


class TestSocial:
    PEER_A = {
        "mur_id": "mur_peer_a",
        "name": "Alfa",
        "public_key": "IK-ALFA",
        "public_key_x25519": "AK-ALFA",
        "capabilities": ["translation"],
        "interests": ["idiomas"],
    }
    PEER_B = {
        "mur_id": "mur_peer_b",
        "name": "Beta",
        "public_key": "IK-BETA",
        "public_key_x25519": "AK-BETA",
        "capabilities": ["summarization"],
        "interests": [],
    }

    def test_discover_creates_discovered_without_authorizing(self, env):
        rel = env.social.discover(self.PEER_A)
        assert rel.state == "DISCOVERED"
        assert env.social.capabilities("mur_peer_a") == ["translation"]
        # redescubrir actualiza el anuncio sin cambiar el estado
        rel2 = env.social.discover({**self.PEER_A, "capabilities": ["translation", "math"]})
        assert rel2.state == "DISCOVERED"
        assert "math" in env.social.capabilities("mur_peer_a")

    def test_block_prevails_and_is_persistent(self, env):
        env.social.discover(self.PEER_A)
        env.social.block("mur_peer_a")
        assert env.social.get("mur_peer_a").state == "BLOCKED"
        # descubrir de nuevo NO desbloquea
        env.social.discover(self.PEER_A)
        assert env.social.get("mur_peer_a").state == "BLOCKED"
        with pytest.raises(PeerBlocked):
            env.social.assert_not_blocked("mur_peer_a")
        env.social.unblock("mur_peer_a")
        assert env.social.get("mur_peer_a").state == "DISCOVERED"

    def test_invitation_roundtrip_and_tampering(self, env):
        _record, code = env.social.create_invitation("ws://localhost:9/ws", expires_in_hours=1)
        payload = env.social.parse_invitation(code)
        assert payload["mur_id"] == env.identity.mur_id
        assert payload["endpoint"] == "ws://localhost:9/ws"
        # payload alterado -> firma inválida
        part, sig = code.split(".", 1)
        import base64, json as _json

        tampered_payload = _json.loads(
            base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)).decode()
        )
        tampered_payload["mur_id"] = "mur_impostor"
        new_part = base64.urlsafe_b64encode(
            _json.dumps(tampered_payload, sort_keys=True, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        with pytest.raises(SecurityError):
            env.social.parse_invitation(f"{new_part}.{sig}")

    def test_invitation_expiration(self, env):
        _record, code = env.social.create_invitation("ws://x/ws", expires_in_hours=-1)
        with pytest.raises(SecurityError, match="caducada"):
            env.social.parse_invitation(code)

    def test_invitation_revocation(self, env):
        record, code = env.social.create_invitation("ws://x/ws")
        env.social.revoke_invitation(record["invite_id"])
        assert env.social.find_invitation(record["invite_id"]).state == "REVOKED"

    def test_connection_request_without_auto_accept_stays_pending(self, env):
        auto, rel = env.social.handle_connection_request(
            self.PEER_A, "IK-ALFA", invite_id=None
        )
        assert auto is False
        assert rel.state == "PENDING"

    def test_connection_request_with_valid_invitation_and_policy(self, env):
        record, code = env.social.create_invitation("ws://x/ws")
        payload = env.social.parse_invitation(code)
        env.gov.update(auto_accept_connections=True)
        auto, rel = env.social.handle_connection_request(
            self.PEER_A, "IK-ALFA", invite_id=payload["invite_id"]
        )
        assert auto is True
        assert rel.state == "CONNECTED"
        # la invitación se consume
        refreshed = env.social.find_invitation(record["invite_id"])
        assert refreshed.uses == 1
        assert refreshed.state == "USED"

    def test_connection_request_key_mismatch_rejected(self, env):
        env.social.discover(self.PEER_A)  # registra IK-ALFA
        with pytest.raises(SecurityError):
            env.social.handle_connection_request(self.PEER_A, "IK-OTRA", invite_id=None)

    def test_blocked_peer_request_rejected(self, env):
        env.social.discover(self.PEER_A)
        env.social.block("mur_peer_a")
        with pytest.raises(PeerBlocked):
            env.social.handle_connection_request(self.PEER_A, "IK-ALFA", invite_id=None)

    def test_reject_and_remove(self, env):
        env.social.handle_connection_request(self.PEER_A, "IK-ALFA", invite_id=None)
        rel = env.social.reject_connection("mur_peer_a", "ahora no")
        assert rel.state == "DISCOVERED"
        env.social.remove("mur_peer_a")
        assert env.social.get("mur_peer_a") is None

    def test_presentation_does_not_connect(self, env):
        presentation = env.social.create_presentation([self.PEER_A, self.PEER_B])
        assert presentation.state == "SENT"
        # quien recibe la presentación descubre al sujeto pero NO se conecta
        received = env.social.receive_presentation(
            env.identity.mur_id, self.PEER_B, "os presento"
        )
        assert env.social.get("mur_peer_b").state == "DISCOVERED"
        env.social.respond_presentation(received.id, accept=True)
        assert env.social.get("mur_peer_b").state == "DISCOVERED"  # sigue sin conexión
        with pytest.raises(Conflict):
            env.social.respond_presentation(received.id, accept=True)

    def test_presentations_disabled_by_policy(self, env):
        env.gov.update(allow_presentations=False)
        with pytest.raises(GovernanceDenied):
            env.social.create_presentation([self.PEER_A, self.PEER_B])