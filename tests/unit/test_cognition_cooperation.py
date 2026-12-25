"""Pruebas unitarias del motor cognitivo, cooperación y conocimiento."""

import asyncio
from types import SimpleNamespace

import pytest

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_kernel.events import EventBus
from mur_kernel.errors import Conflict, GovernanceDenied, NotFound
from mur_identity import IdentityStore
from mur_cognition import (
    Evaluator,
    GoalInterpreter,
    GoalService,
    Planner,
    TaskEngine,
    ToolManager,
)
from mur_cognition.models import (
    TASK_COMPLETED,
    TASK_EXPIRED,
    TASK_FAILED,
    TaskSpec,
)
from mur_cooperation import CooperationService
from mur_governance import GovernanceService
from mur_knowledge import KnowledgeService
from mur_memory import MemoryRepository
from mur_providers.adapters import CompletionResponse
from mur_social import SocialService
from mur_transport import MessageType, build_envelope
from mur_transport.messages import CollabRequestPayload

import mur_cognition.models  # noqa: F401
import mur_cooperation.models  # noqa: F401
import mur_governance.models  # noqa: F401
import mur_knowledge.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_providers.models  # noqa: F401
import mur_social.models  # noqa: F401


class FakeRouter:
    def __init__(self, fail_times: int = 0, text: str = ""):
        self.calls: list[tuple[str, str]] = []
        self.fail_times = fail_times
        self.text = text

    async def complete(self, req, task_id: str = ""):
        self.calls.append((req.prompt, task_id))
        if len(self.calls) <= self.fail_times:
            return CompletionResponse(
                ok=False, error="fallo simulado", error_kind="network",
                provider="fake", model="fm",
            )
        text = self.text or f"resultado para: {req.prompt[:60]}"
        return CompletionResponse(
            ok=True, text=text, provider="fake", model="fm", units_used=1
        )


class FakeTransport:
    def __init__(self):
        self.sent: list[tuple[str, MessageType, object]] = []

    async def send(self, peer, msg_type, payload, conv_id=None, expect_ack=True, ttl_seconds=None):
        self.sent.append((peer, msg_type, payload))
        return build_envelope("mur_self", peer, msg_type, payload)


class _ObsSink:
    def __init__(self):
        self.events = []
        self.incidents = []

    def event(self, kind, **detail):
        self.events.append({"kind": kind, **detail})

    def incident(self, category, severity, detail, actor=""):
        self.incidents.append({"category": category, "severity": severity, **detail})


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    engine = create_engine_for(data_dir)
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    identity = IdentityStore(data_dir).load_or_create(
        name="Tester", capabilities=["translation", "summarization", "review"]
    )
    bus = EventBus()
    gov = GovernanceService(uow, identity.mur_id, bus)
    memory = MemoryRepository(uow)
    knowledge = KnowledgeService(uow, identity, gov, memory)
    social = SocialService(uow, identity, gov)
    obs = _ObsSink()
    router = FakeRouter()
    evaluator = Evaluator()
    tools = ToolManager()
    task_engine = TaskEngine(
        uow, identity.mur_id, router, tools, memory, evaluator, bus,
        knowledge=knowledge, governance=gov, policy_getter=gov.policy,
        poll_interval=0.05,
    )
    transport = FakeTransport()
    coop = CooperationService(
        uow, identity, transport, social, gov, task_engine, evaluator, bus,
        obs=obs, memory=memory,
        get_local_capabilities=lambda: identity.profile.capabilities,
    )
    from mur_transport import MessageStore

    return SimpleNamespace(
        data_dir=data_dir, uow=uow, identity=identity, bus=bus, gov=gov,
        memory=memory, knowledge=knowledge, social=social, obs=obs,
        router=router, evaluator=evaluator, tools=tools, engine=task_engine,
        transport=transport, coop=coop, messages=MessageStore(uow),
    )


async def wait_until(predicate, timeout: float = 5.0, interval: float = 0.05):
    deadline = utcnow().timestamp() + timeout
    while utcnow().timestamp() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return False


class TestInterpreter:
    async def test_explicit_subtasks(self):
        interpreter = GoalInterpreter()
        draft = await interpreter.interpret(
            "objetivo completo",
            subtasks=[
                {"title": "A", "instruction": "hacer A", "capability_hint": "translation"},
                {"title": "B", "instruction": "hacer B"},
            ],
        )
        assert len(draft.subtasks) == 2
        assert draft.subtasks[0].capability_hint == "translation"

    async def test_invalid_subtask_rejected(self):
        interpreter = GoalInterpreter()
        with pytest.raises(Conflict):
            await interpreter.interpret("x", subtasks=[{"title": "sin instrucción"}])

    async def test_single_task_fallback(self):
        interpreter = GoalInterpreter()
        draft = await interpreter.interpret("resume el informe")
        assert len(draft.subtasks) == 1

    async def test_llm_planning_with_fallback(self):
        async def llm(prompt: str) -> str:
            return 'Aquí el plan: [{"title": "Paso 1", "instruction": "hacer paso 1"}]'

        interpreter = GoalInterpreter(llm_planner=llm, use_llm=True)
        draft = await interpreter.interpret("descompón esto")
        assert len(draft.subtasks) == 1
        assert draft.subtasks[0].title == "Paso 1"

        async def bad_llm(prompt: str) -> str:
            return "no tengo plan"

        interpreter2 = GoalInterpreter(llm_planner=bad_llm, use_llm=True)
        draft2 = await interpreter2.interpret("descompón esto")
        assert len(draft2.subtasks) == 1  # degradación determinista


class TestTools:
    async def test_echo_and_stats(self):
        tools = ToolManager()
        result = await tools.run("echo", {"text": "hola"})
        assert result.ok and result.output == "hola"
        stats = await tools.run("text_stats", {"text": "una dos tres"})
        assert stats.ok and '"words": 3' in stats.output

    async def test_unknown_tool(self):
        tools = ToolManager()
        result = await tools.run("borrar_sistema", {})
        assert not result.ok

    async def test_memory_search_tool(self, env):
        env.memory.add("EPISODIC", title="Recuerdo de prueba", text_content="alpha beta")
        result = await env.tools.run(
            "memory_search", {"query": "alpha"}, context={"memory": env.memory}
        )
        assert result.ok and "Recuerdo de prueba" in result.output


class TestEvaluator:
    def _task(self, **overrides):
        task = {
            "id": "t1", "collab_id": "c1", "owner_mur_id": "mur_a",
            "expected_contains": "",
        }
        task.update(overrides)
        return task

    def _result(self, output="salida de prueba", response_hash=None):
        import hashlib

        return {
            "ok": True,
            "output": output,
            "evidence": {
                "kind": "model_response",
                "provider": "fake",
                "model": "fm",
                "prompt_hash": "ph",
                "response_hash": response_hash
                or hashlib.sha256(output.encode()).hexdigest(),
                "executed_at": iso(utcnow()),
            },
        }

    def test_valid_result_passes(self):
        evaluation = Evaluator().evaluate(self._task(), self._result())
        assert evaluation["ok"], evaluation["issues"]

    def test_missing_evidence_fails(self):
        result = self._result()
        result["evidence"] = {}
        evaluation = Evaluator().evaluate(self._task(), result)
        assert not evaluation["ok"]
        assert any("evidencia" in i for i in evaluation["issues"])

    def test_inconsistent_response_hash_fails(self):
        result = self._result(response_hash="0" * 64)
        evaluation = Evaluator().evaluate(self._task(), result)
        assert not evaluation["ok"]
        assert any("inconsistente" in i for i in evaluation["issues"])

    def test_expected_contains(self):
        task = self._task(expected_contains="XYZ")
        evaluation = Evaluator().evaluate(task, self._result("salida sin el fragmento"))
        assert not evaluation["ok"]
        evaluation2 = Evaluator().evaluate(task, self._result("salida con XYZ incluido"))
        assert evaluation2["ok"], evaluation2["issues"]

    def test_verify_delegation_id_mismatch(self):
        delivery = {"task_id": "otro", "collab_id": "c1", "result": self._result()}
        verification = Evaluator().verify_delegation(delivery, self._task(), "mur_a")
        assert not verification["ok"]

    def test_verify_delegation_valid(self):
        delivery = {"task_id": "t1", "collab_id": "c1", "result": self._result()}
        verification = Evaluator().verify_delegation(delivery, self._task(), "mur_a")
        assert verification["ok"], verification["issues"]


class TestTaskEngine:
    async def test_execute_local_task(self, env):
        await env.engine.start()
        try:
            task = env.engine.submit_task(
                title="Tarea local", instruction="resume el informe diario",
                budget_units=5,
            )
            assert await wait_until(
                lambda: env.engine.get_task(task["id"])["status"] == TASK_COMPLETED
            )
            done = env.engine.get_task(task["id"])
            assert done["result"]["output"]
            evidence = done["evidence"]
            assert evidence["kind"] == "model_response"
            assert evidence["prompt_hash"] and evidence["response_hash"]
            assert done["spent_units"] == 1
            # memoria episódica creada
            assert env.memory.search("Tarea local", categories=["EPISODIC"])
        finally:
            await env.engine.stop()

    async def test_retry_then_success(self, env):
        env.router = FakeRouter(fail_times=1)
        env.engine._router = env.router
        await env.engine.start()
        try:
            task = env.engine.submit_task(
                title="Con reintentos", instruction="tarea", max_attempts=2
            )
            assert await wait_until(
                lambda: env.engine.get_task(task["id"])["status"] == TASK_COMPLETED
            )
            assert env.engine.get_task(task["id"])["attempt"] == 2
        finally:
            await env.engine.stop()

    async def test_exhausted_attempts_fail(self, env):
        env.router = FakeRouter(fail_times=99)
        env.engine._router = env.router
        await env.engine.start()
        try:
            task = env.engine.submit_task(
                title="Siempre falla", instruction="tarea", max_attempts=2
            )
            assert await wait_until(
                lambda: env.engine.get_task(task["id"])["status"] == TASK_FAILED
            )
            failed = env.engine.get_task(task["id"])
            assert len(failed["error_log"]) >= 2
        finally:
            await env.engine.stop()

    async def test_expired_deadline(self, env):
        await env.engine.start()
        try:
            past = iso(utcnow() - __import__("datetime").timedelta(hours=1))
            task = env.engine.submit_task(
                title="Caducada", instruction="tarea", deadline=past
            )
            assert await wait_until(
                lambda: env.engine.get_task(task["id"])["status"] == TASK_EXPIRED
            )
            assert env.router.calls == []
        finally:
            await env.engine.stop()

    async def test_budget_insufficient(self, env):
        await env.engine.start()
        try:
            task = env.engine.submit_task(
                title="Cara", instruction="x" * 5000, budget_units=1
            )
            assert await wait_until(
                lambda: env.engine.get_task(task["id"])["status"] == TASK_FAILED
            )
            assert any("presupuesto" in e["error"] for e in env.engine.get_task(task["id"])["error_log"])
        finally:
            await env.engine.stop()

    async def test_delegated_task_not_executed_locally(self, env):
        events = []
        env.bus.subscribe("task.pending_delegation", lambda p: events.append(p))
        await env.engine.start()
        try:
            task = env.engine.submit_task(
                title="Delegada", instruction="tarea", assigned_mur_id="mur_otro"
            )
            await asyncio.sleep(0.2)
            assert env.engine.get_task(task["id"])["status"] in ("CREATED", "PENDING")
            assert env.router.calls == []  # no se ejecuta localmente
            assert events and events[0]["task_id"] == task["id"]
        finally:
            await env.engine.stop()

    async def test_recovery_after_restart_no_duplicates(self, env):
        # primera "vida": la tarea se completa
        await env.engine.start()
        task = env.engine.submit_task(title="Persistente", instruction="tarea")
        assert await wait_until(
            lambda: env.engine.get_task(task["id"])["status"] == TASK_COMPLETED
        )
        calls_after_first = len(env.router.calls)
        await env.engine.stop()
        # segundo "nodo reiniciado": la COMPLETED no se reprocesa
        engine2 = TaskEngine(
            env.uow, env.identity.mur_id, FakeRouter(), env.tools, env.memory,
            env.evaluator, env.bus, poll_interval=0.05,
        )
        await engine2.start()
        try:
            await asyncio.sleep(0.3)
            assert env.engine.get_task(task["id"])["status"] == TASK_COMPLETED
            assert len(env.router.calls) == calls_after_first
        finally:
            await engine2.stop()

    async def test_recovery_requeues_running(self, env):
        # simular un reinicio con una tarea RUNNING a medias
        with env.uow.session() as session:
            row = TaskSpec(
                id="t-recuperada", goal_id="", kind="solve", title="A medias",
                instruction="tarea interrumpida", status="RUNNING", priority=0,
                owner_mur_id=env.identity.mur_id, assigned_mur_id="",
                participants=[], budget_units=5, spent_units=0, deadline="",
                created_at=iso(utcnow()), updated_at=iso(utcnow()),
                result={}, error_log=[], attempt=1, max_attempts=2,
                delegation_depth=0, path=[], evidence={},
            )
            session.add(row)
        await env.engine.start()
        try:
            assert await wait_until(
                lambda: env.engine.get_task("t-recuperada")["status"] == TASK_COMPLETED
            )
        finally:
            await env.engine.stop()

    async def test_cancel_task(self, env):
        env.engine._poll_interval = 30.0  # el worker no alcanza a recogerla
        task = env.engine.submit_task(title="Cancelada", instruction="tarea")
        env.engine.cancel_task(task["id"], "prueba")
        assert env.engine.get_task(task["id"])["status"] == "CANCELLED"
        with pytest.raises(Conflict):
            env.engine.cancel_task(task["id"])


class TestMaintenance:
    def test_prune_terminal_tasks_keeps_recent(self, env):
        from datetime import timedelta

        from mur_cognition.models import TaskSpec

        old_ts = iso(utcnow() - timedelta(days=10))
        new_ts = iso(utcnow())
        with env.uow.session() as session:
            session.add(
                TaskSpec(
                    id="t-vieja", goal_id="", kind="solve", title="Vieja",
                    instruction="x", status="COMPLETED", priority=0,
                    owner_mur_id=env.identity.mur_id, assigned_mur_id="",
                    participants=[], budget_units=1, spent_units=0, deadline="",
                    created_at=old_ts, updated_at=old_ts, result={},
                    error_log=[], attempt=1, max_attempts=2, delegation_depth=0,
                    path=[], evidence={},
                )
            )
            session.add(
                TaskSpec(
                    id="t-reciente", goal_id="", kind="solve", title="Reciente",
                    instruction="x", status="COMPLETED", priority=0,
                    owner_mur_id=env.identity.mur_id, assigned_mur_id="",
                    participants=[], budget_units=1, spent_units=0, deadline="",
                    created_at=new_ts, updated_at=new_ts, result={},
                    error_log=[], attempt=1, max_attempts=2, delegation_depth=0,
                    path=[], evidence={},
                )
            )
        removed = env.engine.prune_terminal_tasks(retention_days=7.0, max_terminal=5000)
        assert removed == 1
        assert env.engine.get_task("t-reciente")["status"] == "COMPLETED"
        with pytest.raises(NotFound):
            env.engine.get_task("t-vieja")

    def test_prune_never_touches_active_tasks(self, env):
        task = env.engine.submit_task(title="Activa", instruction="x")
        removed = env.engine.prune_terminal_tasks(retention_days=0.0, max_terminal=0)
        assert removed == 0
        assert env.engine.get_task(task["id"])["status"] in ("CREATED", "PENDING")

    def test_message_store_prune(self, env):
        from datetime import timedelta

        from mur_transport import build_envelope, MessageType

        old_ts = iso(utcnow() - timedelta(days=40))
        with env.uow.session() as session:
            from mur_transport.models import MessageRecord

            session.add(
                MessageRecord(
                    id="m-viejo", conv_id="", peer_mur_id="mur_x", direction="in",
                    msg_type="MESSAGE", text="hola", payload={}, ts=old_ts, delivered=True,
                )
            )
        removed = env.messages.prune(keep=0, max_age_days=30.0)
        assert removed == 1
        assert env.messages.list() == []


class TestGoalService:
    async def test_goal_lifecycle_local(self, env):
        goals = GoalService(
            env.uow, env.identity.mur_id, GoalInterpreter(), Planner(),
            env.engine, env.bus, memory=env.memory,
        )
        await env.engine.start()
        try:
            goal = await goals.create_goal(
                "Produce un informe",
                subtasks=[
                    {"title": "Redactar", "instruction": "redacta el informe"},
                    {"title": "Revisar", "instruction": "revisa el informe"},
                ],
            )
            goal_id = goal["id"]
            assert await wait_until(
                lambda: goals.get_goal(goal_id)["status"] == "COMPLETED", timeout=8.0
            )
            final = goals.get_goal(goal_id)
            assert final["result"]["integrated"]
            assert len(final["result"]["subtasks"]) == 2
        finally:
            await env.engine.stop()


class TestCooperation:
    PEER_ID = "mur_peer"
    PEER_PROFILE = {
        "mur_id": "mur_peer", "name": "Peer", "public_key": "IK",
        "capabilities": ["translation"],
    }

    def _connect_peer(self, env, state="CONNECTED"):
        env.social.discover(self.PEER_PROFILE)
        if state == "CONNECTED":
            with env.uow.session() as session:
                from mur_social.models import Relationship

                rel = (
                    session.query(Relationship)
                    .filter(Relationship.peer_mur_id == self.PEER_ID)
                    .one()
                )
                rel.state = "CONNECTED"

    def _collab_request(self, env, **overrides):
        payload = {
            "collab_id": "collab-1",
            "goal_id": "goal-1",
            "task_id": "task-remota",
            "title": "Traducir texto",
            "instruction": "traduce el siguiente texto",
            "capability_hint": "translation",
            "budget_units": 2,
            "deadline": iso(utcnow() + __import__("datetime").timedelta(hours=1)),
            "depth": 0,
            "path": ["mur_origin"],
            "origin_mur_id": "mur_origin",
            "participants": ["mur_origin", "mur_peer"],
            "kind": "solve",
        }
        payload.update(overrides)
        return build_envelope(
            self.PEER_ID, env.identity.mur_id, MessageType.COLLAB_REQUEST,
            CollabRequestPayload(**payload),
        )

    async def test_executor_accepts_and_executes(self, env):
        self._connect_peer(env)
        env.gov.update(auto_accept_collabs=True)
        envelope = self._collab_request(env)
        await env.coop.handle_collab_request(envelope, None)
        # respondió ACCEPT
        responses = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_RESPONSE]
        assert responses and responses[0][2].decision == "accept"
        # creó la tarea local delegada (owner = origin)
        tasks = env.engine.list_tasks()
        delegated = [t for t in tasks if t["collab_id"] == "collab-1"]
        assert len(delegated) == 1
        task = delegated[0]
        assert task["assigned_mur_id"] == env.identity.mur_id
        assert task["owner_mur_id"] == "mur_origin"
        assert task["delegation_depth"] == 1
        # al completarse, entrega el resultado al coordinador
        env.engine.record_delegated_result(
            task["id"], {"ok": True, "output": "traducción lista", "evidence": {}}
        )
        await asyncio.sleep(0.1)
        deliveries = [s for s in env.transport.sent if s[1] == MessageType.TASK_DELIVERY]
        assert deliveries and deliveries[0][0] == self.PEER_ID

    async def test_executor_rejects_missing_capability(self, env):
        self._connect_peer(env)
        env.gov.update(auto_accept_collabs=True)
        envelope = self._collab_request(env, capability_hint="fusion_de_nucleos")
        await env.coop.handle_collab_request(envelope, None)
        responses = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_RESPONSE]
        assert responses and responses[0][2].decision == "reject"
        assert "capacidad" in responses[0][2].reason.lower()

    async def test_executor_rejects_cycle(self, env):
        self._connect_peer(env)
        env.gov.update(auto_accept_collabs=True)
        envelope = self._collab_request(env, path=["mur_origin", env.identity.mur_id])
        await env.coop.handle_collab_request(envelope, None)
        responses = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_RESPONSE]
        assert responses and responses[0][2].decision == "reject"
        assert "ciclo" in responses[0][2].reason.lower()

    async def test_executor_rejects_excessive_depth(self, env):
        self._connect_peer(env)
        env.gov.update(auto_accept_collabs=True)  # max_delegation_depth=1
        envelope = self._collab_request(env, depth=1)  # profundidad resultante 2 > 1
        await env.coop.handle_collab_request(envelope, None)
        responses = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_RESPONSE]
        assert responses and responses[0][2].decision == "reject"

    async def test_blocked_peer_rejected(self, env):
        self._connect_peer(env)
        env.gov.update(auto_accept_collabs=True)
        env.social.block(self.PEER_ID)
        envelope = self._collab_request(env)
        await env.coop.handle_collab_request(envelope, None)
        responses = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_RESPONSE]
        assert responses and responses[0][2].decision == "reject"
        assert "bloqueado" in responses[0][2].reason.lower()

    async def test_manual_mode_postpones(self, env):
        self._connect_peer(env)
        # auto_accept_collabs=False (por defecto) -> requiere decisión del usuario
        envelope = self._collab_request(env)
        await env.coop.handle_collab_request(envelope, None)
        responses = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_RESPONSE]
        assert responses and responses[0][2].decision == "postpone"
        assert "usuario" in responses[0][2].reason.lower()

    async def test_coordinator_requests_collaboration(self, env):
        self._connect_peer(env)
        task = env.engine.submit_task(
            title="Necesito traducción",
            instruction="traduce esto",
            capability_hint="translation",
            assigned_mur_id=self.PEER_ID,
            budget_units=2,
        )
        await env.coop.request_collaboration(task["id"], self.PEER_ID)
        requests = [s for s in env.transport.sent if s[1] == MessageType.COLLAB_REQUEST]
        assert len(requests) == 1
        payload = requests[0][2]
        assert payload.task_id == task["id"]
        assert payload.capability_hint == "translation"
        assert env.identity.mur_id in payload.path

    async def test_coordinator_capability_mismatch_fails_task(self, env):
        self._connect_peer(env)  # peer sólo anuncia translation
        task = env.engine.submit_task(
            title="Revisión", instruction="revisa", capability_hint="review",
            assigned_mur_id=self.PEER_ID,
        )
        await env.coop.request_collaboration(task["id"], self.PEER_ID)
        assert env.engine.get_task(task["id"])["status"] == TASK_FAILED
        assert not [s for s in env.transport.sent if s[1] == MessageType.COLLAB_REQUEST]

    async def test_coordinator_verifies_delivery(self, env):
        self._connect_peer(env)
        import hashlib

        task = env.engine.submit_task(
            title="Delegada propia", instruction="haz algo",
            assigned_mur_id=self.PEER_ID, collab_id="collab-v",
        )
        output = "resultado verificado"
        delivery_payload = {
            "collab_id": "collab-v",
            "task_id": task["id"],
            "origin_mur_id": env.identity.mur_id,
            "result": {
                "ok": True,
                "output": output,
                "evidence": {
                    "kind": "model_response",
                    "provider": "sim",
                    "model": "s",
                    "prompt_hash": "ph",
                    "response_hash": hashlib.sha256(output.encode()).hexdigest(),
                    "executed_at": iso(utcnow()),
                },
            },
        }
        envelope = build_envelope(
            self.PEER_ID, env.identity.mur_id, MessageType.TASK_DELIVERY, delivery_payload
        )
        await env.coop.handle_task_delivery(envelope, None)
        done = env.engine.get_task(task["id"])
        assert done["status"] == TASK_COMPLETED
        assert done["result"]["output"] == output

    async def test_coordinator_rejects_bad_evidence(self, env):
        self._connect_peer(env)
        task = env.engine.submit_task(
            title="Delegada fraudulenta", instruction="haz algo",
            assigned_mur_id=self.PEER_ID, collab_id="collab-b",
        )
        delivery_payload = {
            "collab_id": "collab-b",
            "task_id": task["id"],
            "origin_mur_id": env.identity.mur_id,
            "result": {
                "ok": True,
                "output": "afirmo que lo ejecuté",
                "evidence": {
                    "kind": "model_response",
                    "provider": "sim",
                    "model": "s",
                    "prompt_hash": "ph",
                    "response_hash": "0" * 64,  # hash que no corresponde
                    "executed_at": iso(utcnow()),
                },
            },
        }
        envelope = build_envelope(
            self.PEER_ID, env.identity.mur_id, MessageType.TASK_DELIVERY, delivery_payload
        )
        await env.coop.handle_task_delivery(envelope, None)
        assert env.engine.get_task(task["id"])["status"] == TASK_FAILED
        assert env.obs.incidents  # se registró el incidente


class TestKnowledge:
    def test_publish_and_receive_with_provenance(self, env):
        published = env.knowledge.publish(
            "Procedimiento de traducción", "Paso 1: analizar; Paso 2: veredar.",
            tags=["translation"], permissions=["use", "share"],
        )
        assert published["source"] == "created"
        # recibir de otro MUR
        received = env.knowledge.receive(
            {
                "knowledge_id": "k-externo",
                "title": "Método de resumen",
                "body": "Resume por secciones.",
                "author_mur_id": "mur_autor",
                "permissions": ["use"],
                "tags": ["summarization"],
                "provenance": {"origin_mur_id": "mur_autor", "chain": ["mur_autor"]},
            }
        )
        assert received["source"] == "received"
        assert received["provenance"]["chain"][-1] == "mur_autor"
        assert received["provenance"]["received_by"] == env.identity.mur_id
        # duplicado rechazado
        with pytest.raises(Conflict):
            env.knowledge.receive({"knowledge_id": "k-externo", "title": "x", "body": "y"})

    def test_share_requires_permission(self, env):
        item = env.knowledge.publish("Solo uso", "cuerpo", permissions=["use"])
        with pytest.raises(GovernanceDenied):
            env.knowledge.share_payload(item)

    def test_search(self, env):
        env.knowledge.publish("Guía de bioinformática", "secuencias y genomas", tags=["bio"])
        results = env.knowledge.search("genomas")
        assert results and results[0]["title"] == "Guía de bioinformática"

    def test_private_knowledge_cannot_be_published(self, env):
        # la gobernanza deniega publicar privacidad PRIVATE
        decision = env.gov.check("publish_knowledge", {"privacy": "PRIVATE", "permissions": ["use"]})
        assert not decision.allowed