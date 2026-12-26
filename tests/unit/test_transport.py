"""Pruebas unitarias de mur_transport con WebSockets falsos en memoria.

Cubren: handshakeentrante/saliente, entrega con ACK, fallo de entrega sin
ACK, replay de frames, deduplicación (idempotencia), rate limiting,
expiración, límites de tamaño, cierre unilateral y suplantación en el
handshake.
"""

import asyncio
import json
import os

import pytest

from mur_identity import IdentityStore
from mur_kernel.clock import iso, utcnow
from mur_kernel.errors import SecurityError
from mur_security.primitives import generate_identity_keys
from mur_transport import (
    DeliveryFailed,
    MessageType,
    MurTransport,
    TransportConfig,
)
from mur_transport.messages import MessagePayload


class FakeWS:
    """WebSocket en memoria: los textos enviados llegan a la bandeja del par."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.peer: "FakeWS | None" = None
        self._inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list[str] = []
        self.closed = False

    async def send_text(self, data: str) -> None:
        if self.closed or self.peer is None or self.peer.closed:
            raise ConnectionError("websocket cerrado o sin par")
        self.sent.append(data)
        await self.peer._inbox.put(data)

    async def receive_text(self) -> str:
        item = await self._inbox.get()
        if item is None:
            raise ConnectionError("el par cerró la conexión")
        return item

    async def close(self, code: int = 1000) -> None:
        self.closed = True
        if self.peer is not None:
            await self.peer._inbox.put(None)


def _fast_config(**overrides) -> TransportConfig:
    base = dict(
        handshake_timeout=2.0,
        ack_timeout=1.0,
        max_retries=1,
        retry_backoff_base=0.05,
        connect_timeout=1.0,
        heartbeat_interval=300.0,
        rate_limit_strikes_before_close=1000,
    )
    base.update(overrides)
    return TransportConfig(**base)


class NodePair:
    """Dos nodos MUR completos conectados por un par de FakeWS."""

    def __init__(self, tmp_path, config_a=None, config_b=None):
        store_a = IdentityStore(tmp_path / "a")
        store_b = IdentityStore(tmp_path / "b")
        self.id_a = store_a.load_or_create(name="A")
        self.id_b = store_b.load_or_create(name="B")

        self.ws_a = FakeWS("a")
        self.ws_b = FakeWS("b")
        self.ws_a.peer = self.ws_b
        self.ws_b.peer = self.ws_a

        self.events_a: list[tuple[str, dict]] = []
        self.events_b: list[tuple[str, dict]] = []
        self.incidents_a: list[dict] = []
        self.incidents_b: list[dict] = []

        async def connector_a(uri: str, timeout: float):
            return self.ws_a

        self.transport_a = MurTransport(
            keys=self.id_a.keys,
            mur_id=self.id_a.mur_id,
            config=config_a or _fast_config(),
            connector=connector_a,
            get_peer_public_key=lambda mid: (
                self.id_b.keys.ed25519_public_raw() if mid == self.id_b.mur_id else None
            ),
            get_peer_endpoint=lambda mid: "ws://test/ws" if mid == self.id_b.mur_id else None,
            on_event=lambda kind, detail: self.events_a.append((kind, detail)),
            on_incident=lambda cat, sev, detail: self.incidents_a.append(
                {"category": cat, "severity": sev, **detail}
            ),
        )
        self.transport_b = MurTransport(
            keys=self.id_b.keys,
            mur_id=self.id_b.mur_id,
            config=config_b or _fast_config(),
            get_peer_public_key=lambda mid: (
                self.id_a.keys.ed25519_public_raw() if mid == self.id_a.mur_id else None
            ),
            on_event=lambda kind, detail: self.events_b.append((kind, detail)),
            on_incident=lambda cat, sev, detail: self.incidents_b.append(
                {"category": cat, "severity": sev, **detail}
            ),
        )
        self.received_b: list = []
        self.received_a: list = []

        async def handler_b(envelope, conn):
            self.received_b.append(envelope)

        async def handler_a(envelope, conn):
            self.received_a.append(envelope)

        self.transport_a.register_handler(MessageType.MESSAGE, handler_a)
        self.transport_b.register_handler(MessageType.MESSAGE, handler_b)

    async def start_b_listener(self) -> asyncio.Task:
        return asyncio.create_task(self.transport_b.handle_incoming_ws(self.ws_b))

    async def connect(self) -> None:
        await self.transport_a.ensure_connection(self.id_b.mur_id)

    async def shutdown(self) -> None:
        await self.transport_a.shutdown()
        await self.transport_b.shutdown()


@pytest.fixture
def pair(tmp_path):
    return NodePair(tmp_path)


def _enc_frames(ws: FakeWS) -> list[dict]:
    return [json.loads(s) for s in ws.sent if json.loads(s).get("t") == "enc"]


async def _wait_received(received: list, count: int, timeout: float = 2.0) -> bool:
    """Espera a que los handlers desacoplados procesen N mensajes."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if len(received) >= count:
            return True
        await asyncio.sleep(0.02)
    return False


class TestHandshakeAndDelivery:
    async def test_handshake_then_message_with_ack(self, pair):
        listener = await pair.start_b_listener()
        await pair.connect()
        envelope = await pair.transport_a.send(
            pair.id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="hola B")
        )
        assert await _wait_received(pair.received_b, 1)
        assert pair.received_b[0].payload["text"] == "hola B"
        assert pair.received_b[0].id == envelope.id
        # send() sólo retorna si recibió el ACK (los frames van cifrados)
        assert len(_enc_frames(pair.ws_b)) >= 1
        await pair.shutdown()
        listener.cancel()

    async def test_bidirectional_reply_over_established_session(self, pair):
        listener = await pair.start_b_listener()
        await pair.connect()

        async def reply_handler(envelope, conn):
            await pair.transport_b.send(
                pair.id_a.mur_id,
                MessageType.MESSAGE,
                MessagePayload(text="eco: " + envelope.payload["text"]),
            )

        pair.transport_b.register_handler(MessageType.MESSAGE, reply_handler)
        await pair.transport_a.send(
            pair.id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="ping")
        )
        # esperar el eco (llega al handler A)
        for _ in range(50):
            if pair.received_a:
                break
            await asyncio.sleep(0.05)
        assert pair.received_a and pair.received_a[0].payload["text"] == "eco: ping"
        await pair.shutdown()
        listener.cancel()

    async def test_delivery_fails_without_listener(self, pair):
        # B no escucha: el handshake falla y la entrega agota los reintentos
        with pytest.raises(DeliveryFailed):
            await pair.transport_a.send(
                pair.id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="x")
            )

    async def test_inbound_impersonation_rejected(self, tmp_path):
        # B espera la clave pública de A, pero A presenta otra distinta
        store_a = IdentityStore(tmp_path / "a")
        store_b = IdentityStore(tmp_path / "b")
        id_a = store_a.load_or_create(name="A")
        id_b = store_b.load_or_create(name="B")
        ws_a, ws_b = FakeWS("a"), FakeWS("b")
        ws_a.peer, ws_b.peer = ws_b, ws_a
        incidents_b: list[dict] = []
        transport_a = MurTransport(
            keys=id_a.keys, mur_id=id_a.mur_id, config=_fast_config(),
            connector=lambda uri, timeout: asyncio.sleep(0, result=ws_a),
            get_peer_public_key=lambda mid: id_b.keys.ed25519_public_raw(),
            get_peer_endpoint=lambda mid: "ws://test/ws",
        )
        transport_b = MurTransport(
            keys=id_b.keys, mur_id=id_b.mur_id, config=_fast_config(),
            get_peer_public_key=lambda mid: os.urandom(32),  # clave equivocada
            on_incident=lambda cat, sev, detail: incidents_b.append({"cat": cat, **detail}),
        )
        listener = asyncio.create_task(transport_b.handle_incoming_ws(ws_b))
        await asyncio.sleep(0.1)
        with pytest.raises((DeliveryFailed, ConnectionError, OSError)):
            await transport_a.send(id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="x"))
        await asyncio.sleep(0.2)
        assert any("inbound_handshake" in str(i) for i in incidents_b)
        await transport_a.shutdown()
        await transport_b.shutdown()
        listener.cancel()


class TestMessageValidation:
    async def test_replayed_frame_rejected(self, pair):
        listener = await pair.start_b_listener()
        await pair.connect()
        await pair.transport_a.send(
            pair.id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="uno")
        )
        frames = _enc_frames(pair.ws_a)
        assert frames, "debe existir al menos un frame cifrado"
        # reinyectar un frame capturado (replay a nivel de sesión)
        await pair.ws_b._inbox.put(json.dumps(frames[0]))
        await asyncio.sleep(0.2)
        assert any(
            i.get("stage") == "frame_open" for i in pair.incidents_b
        ), "el replay debe generar un incidente de seguridad"
        await pair.shutdown()
        listener.cancel()

    async def test_duplicate_envelope_is_idempotent(self, pair):
        listener = await pair.start_b_listener()
        await pair.connect()
        await pair.transport_a.send(
            pair.id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="dedup")
        )
        assert await _wait_received(pair.received_b, 1)
        conn_b = pair.transport_b._established_conn(pair.id_a.mur_id)
        assert conn_b is not None
        env_dict = pair.received_b[0].model_dump(by_alias=True, mode="json")
        frames_before = len(_enc_frames(pair.ws_b))
        # reentrega del mismo envelope (mismo id): no se reprocesa, se re-ACK
        await pair.transport_b._dispatch(env_dict, conn_b)
        await pair.transport_b._dispatch(env_dict, conn_b)
        assert len(pair.received_b) == 1
        frames_after = _enc_frames(pair.ws_b)
        assert len(frames_after) == frames_before + 2  # dos ACK nuevos
        await pair.shutdown()
        listener.cancel()

    async def test_expired_envelope_rejected(self, pair):
        listener = await pair.start_b_listener()
        await pair.connect()
        with pytest.raises(DeliveryFailed):
            await pair.transport_a.send(
                pair.id_b.mur_id,
                MessageType.MESSAGE,
                MessagePayload(text="tarde"),
                ttl_seconds=-30,
            )
        assert any(
            "caducado" in str(i.get("error", "")) for i in pair.incidents_b
        )
        await pair.shutdown()
        listener.cancel()

    async def test_oversized_message_rejected(self, tmp_path):
        pair = NodePair(
            tmp_path,
            config_a=_fast_config(max_message_bytes=1_000_000),
            config_b=_fast_config(max_message_bytes=100),
        )
        listener = await pair.start_b_listener()
        await pair.connect()
        with pytest.raises(DeliveryFailed):
            await pair.transport_a.send(
                pair.id_b.mur_id,
                MessageType.MESSAGE,
                MessagePayload(text="x" * 2000),
            )
        assert any(
            i.get("stage") in ("frame_size", "envelope") for i in pair.incidents_b
        )
        await pair.shutdown()
        listener.cancel()

    async def test_rate_limit_drops_excess(self, tmp_path):
        pair = NodePair(
            tmp_path,
            config_b=_fast_config(rate_limit_per_min=3),
        )
        listener = await pair.start_b_listener()
        await pair.connect()
        delivered = 0
        for i in range(6):
            try:
                await pair.transport_a.send(
                    pair.id_b.mur_id, MessageType.MESSAGE, MessagePayload(text=f"m{i}")
                )
                delivered += 1
            except DeliveryFailed:
                break
        assert delivered == 3
        assert await _wait_received(pair.received_b, 3)
        assert len(pair.received_b) == 3
        assert any(i.get("stage") == "rate_limit" for i in pair.incidents_b)
        await pair.shutdown()
        listener.cancel()


class TestSessionLifecycle:
    async def test_unilateral_close(self, pair):
        listener = await pair.start_b_listener()
        await pair.connect()
        await pair.transport_a.close_peer(pair.id_b.mur_id, "adiós")
        await asyncio.sleep(0.2)
        assert any(
            kind == "session.closed_remote" for kind, _ in pair.events_b
        ), "B debe respetar el cierre unilateral"
        status = pair.transport_b.connections_status()
        assert all(c["state"] == "closed" for c in status) or not status
        await pair.shutdown()
        listener.cancel()

    async def test_outbound_cross_check_rejects_wrong_key(self, tmp_path):
        # A espera una clave de B distinta a la real -> el handshake saliente falla
        store_a = IdentityStore(tmp_path / "a")
        store_b = IdentityStore(tmp_path / "b")
        id_a = store_a.load_or_create(name="A")
        id_b = store_b.load_or_create(name="B")
        ws_a, ws_b = FakeWS("a"), FakeWS("b")
        ws_a.peer, ws_b.peer = ws_b, ws_a
        transport_a = MurTransport(
            keys=id_a.keys, mur_id=id_a.mur_id, config=_fast_config(),
            connector=lambda uri, timeout: asyncio.sleep(0, result=ws_a),
            get_peer_public_key=lambda mid: os.urandom(32),  # clave equivocada
            get_peer_endpoint=lambda mid: "ws://test/ws",
        )
        transport_b = MurTransport(keys=id_b.keys, mur_id=id_b.mur_id, config=_fast_config())
        listener = asyncio.create_task(transport_b.handle_incoming_ws(ws_b))
        await asyncio.sleep(0.1)
        with pytest.raises((DeliveryFailed, SecurityError, ConnectionError)):
            await transport_a.send(id_b.mur_id, MessageType.MESSAGE, MessagePayload(text="x"))
        await transport_a.shutdown()
        await transport_b.shutdown()
        listener.cancel()


class TestReconnectionBackoff:
    async def _transport(self, tmp_path, **cfg):
        store = IdentityStore(tmp_path / "r")
        identity = store.load_or_create(name="R")
        return MurTransport(
            keys=identity.keys,
            mur_id=identity.mur_id,
            config=_fast_config(
                reconnect_backoff_base=0.01, max_reconnect_backoff=0.05, **cfg
            ),
            get_peer_endpoint=lambda mid: "ws://peer/ws/node",
        )

    async def test_reconnect_loop_retries_with_backoff_until_success(self, tmp_path):
        transport = await self._transport(tmp_path)
        calls: list[str] = []

        async def flaky(peer_mur_id, endpoint=None):
            calls.append(peer_mur_id)
            if len(calls) < 3:
                raise ConnectionRefusedError("par caído")
            return object()

        transport.ensure_connection = flaky  # type: ignore[method-assign]
        transport._maybe_schedule_reconnect("mur_peer")

        async def finished() -> bool:
            return "mur_peer" not in transport._reconnect_tasks and len(calls) >= 3

        deadline = asyncio.get_event_loop().time() + 5
        while asyncio.get_event_loop().time() < deadline and not await finished():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        assert calls == ["mur_peer", "mur_peer", "mur_peer"]
        assert "mur_peer" not in transport._reconnect_tasks
        assert transport._reconnect_attempts["mur_peer"] == 3
        await transport.shutdown()

    async def test_blocked_peer_is_never_scheduled_for_reconnect(self, tmp_path):
        store = IdentityStore(tmp_path / "r")
        identity = store.load_or_create(name="R")
        transport = MurTransport(
            keys=identity.keys,
            mur_id=identity.mur_id,
            config=_fast_config(),
            get_peer_endpoint=lambda mid: "ws://peer/ws/node",
            allow_reconnect=lambda mid: False,
        )
        transport._maybe_schedule_reconnect("mur_bloqueado")
        assert "mur_bloqueado" not in transport._reconnect_tasks
        await transport.shutdown()

    async def test_local_close_cancels_reconnect_and_prevents_new_ones(self, tmp_path):
        store = IdentityStore(tmp_path / "r")
        identity = store.load_or_create(name="R")
        transport = MurTransport(
            keys=identity.keys,
            mur_id=identity.mur_id,
            config=_fast_config(
                reconnect_backoff_base=30.0, max_reconnect_backoff=60.0
            ),
            get_peer_endpoint=lambda mid: "ws://peer/ws/node",
            connector=lambda uri, timeout: asyncio.sleep(0, result=None),
        )
        transport._maybe_schedule_reconnect("mur_peer")
        task = transport._reconnect_tasks["mur_peer"]
        await transport.close_peer("mur_peer", "cierre local")
        await asyncio.sleep(0.05)
        assert task.cancelled() or task.done()
        assert "mur_peer" not in transport._reconnect_tasks
        transport._maybe_schedule_reconnect("mur_peer")
        assert "mur_peer" not in transport._reconnect_tasks
        await transport.shutdown()


class TestRelaySignaling:
    """Pruebas del modo relay (señalización) sin servidor real."""

    def _transport_with_relay(self, tmp_path, relay_endpoint: str | None = None):
        store = IdentityStore(tmp_path / "r")
        identity = store.load_or_create(name="R")
        return MurTransport(
            keys=identity.keys,
            mur_id=identity.mur_id,
            config=_fast_config(
                reconnect_backoff_base=0.01,
                max_reconnect_backoff=0.05,
                relay_endpoint=relay_endpoint or "",
            ),
            get_peer_endpoint=lambda mid: "ws://peer/ws/node",
        )

    async def test_relay_endpoint_empty_is_noop(self, tmp_path):
        transport = self._transport_with_relay(tmp_path, None)
        assert transport._relay_endpoint == ""
        await transport.start_relay()  # no debe lanzar ni crear tarea
        assert transport._relay_task is None
        await transport.stop_relay()
        await transport.shutdown()

    async def test_send_via_relay_without_connection_fails(self, tmp_path):
        transport = self._transport_with_relay(tmp_path, "ws://relay/signal")
        try:
            with pytest.raises(DeliveryFailed):
                await transport._send_via_relay("mur_peer", {"t": "enc", "c": "x", "s": 0, "d": "y"})
        finally:
            await transport.shutdown()

    async def test_relay_receive_hs2_without_pending_is_ignored(self, tmp_path):
        transport = self._transport_with_relay(tmp_path, "ws://relay/signal")
        try:
            # hs2 sin quién lo espere: debe ignorarse, no lanzar
            await transport._relay_receive_frame(
                "mur_peer",
                {"t": "hs2", "cid": "c1", "mid": "mur_peer", "ik": "ik", "ak": "ak",
                 "ek": "ek", "ts": "t", "hs1": "h", "nonce": "n", "sig": "s"},
            )
            # No debe haber creado conexión ni pending
            assert transport._established_conn("mur_peer") is None
            assert "mur_peer" not in transport._pending_hs2
        finally:
            await transport.shutdown()

    async def test_relay_receive_unknown_frame_type_ignored(self, tmp_path):
        transport = self._transport_with_relay(tmp_path, "ws://relay/signal")
        try:
            await transport._relay_receive_frame("mur_peer", {"t": "desconocido"})
            assert transport._established_conn("mur_peer") is None
        finally:
            await transport.shutdown()

    async def test_ensure_connection_uses_relay_when_configured(self, tmp_path, monkeypatch):
        """ensure_connection con relay_endpoint llama a _ensure_via_relay."""
        transport = self._transport_with_relay(tmp_path, "ws://relay/signal")
        try:
            called = []

            async def fake_ensure_via_relay(peer_mur_id):
                called.append(peer_mur_id)
                raise DeliveryFailed(peer_mur_id, "", "simulado")

            transport._ensure_via_relay = fake_ensure_via_relay  # type: ignore[method-assign]
            with pytest.raises(DeliveryFailed):
                await transport.ensure_connection("mur_peer")
            assert called == ["mur_peer"]
        finally:
            await transport.shutdown()


class TestSessionKeyRotation:
    """Pruebas de rotación de claves de sesión (re-handshake MUR-HS-V2
    periódico)."""

    async def _connected_pair(self, tmp_path, rotation_interval: float = 1.0):
        """Dos transportes conectados mediante FakeWS."""
        store_a = IdentityStore(tmp_path / "a")
        store_b = IdentityStore(tmp_path / "b")
        id_a = store_a.load_or_create(name="A")
        id_b = store_b.load_or_create(name="B")

        ws_a, ws_b = FakeWS("a"), FakeWS("b")
        ws_a.peer, ws_b.peer = ws_b, ws_a

        transport_a = MurTransport(
            keys=id_a.keys,
            mur_id=id_a.mur_id,
            config=_fast_config(
                session_key_rotation_interval=rotation_interval,
                handshake_timeout=2.0,
                ack_timeout=1.0,
                max_retries=1,
            ),
            connector=lambda uri, timeout: asyncio.sleep(0, result=ws_a),
            get_peer_public_key=lambda mid: (
                id_b.keys.ed25519_public_raw() if mid == id_b.mur_id else None
            ),
            get_peer_endpoint=lambda mid: "ws://test/ws",
        )
        transport_b = MurTransport(
            keys=id_b.keys,
            mur_id=id_b.mur_id,
            config=_fast_config(
                session_key_rotation_interval=rotation_interval,
                handshake_timeout=2.0,
                ack_timeout=1.0,
                max_retries=1,
            ),
            connector=lambda uri, timeout: asyncio.sleep(0, result=ws_b),
            get_peer_public_key=lambda mid: (
                id_a.keys.ed25519_public_raw() if mid == id_a.mur_id else None
            ),
            get_peer_endpoint=lambda mid: "ws://test/ws",
        )

        transport_a.register_handler(MessageType.MESSAGE, lambda e, c: asyncio.sleep(0))
        transport_b.register_handler(MessageType.MESSAGE, lambda e, c: asyncio.sleep(0))

        listener_b = asyncio.create_task(transport_b.handle_incoming_ws(ws_b))
        await transport_a.ensure_connection(id_b.mur_id)
        await asyncio.sleep(0.1)
        return transport_a, transport_b, id_a, id_b, ws_a, ws_b, listener_b

    async def test_rotation_disabled_by_default(self, tmp_path):
        """Por defecto, session_key_rotation_interval es 0 (desactivado)."""
        transport_a, transport_b, id_a, id_b, ws_a, ws_b, listener_b = (
            await self._connected_pair(tmp_path, 0.0)
        )
        try:
            assert transport_a._cfg.session_key_rotation_interval == 0.0
            frame = transport_a._established_conn(id_b.mur_id).session.seal(
                {"type": "MESSAGE", "payload": {"text": "test"}}
            )
            env = transport_b._established_conn(id_a.mur_id).session.open(frame)
            assert env["payload"]["text"] == "test"
        finally:
            await transport_a.shutdown()
            await transport_b.shutdown()
            listener_b.cancel()

    async def test_rotate_session_if_needed_false_when_recent(self, tmp_path):
        """Si la sesión es reciente, _rotate_session_if_needed devuelve False
        y no cierra la conexión."""
        transport_a, transport_b, id_a, id_b, ws_a, ws_b, listener_b = (
            await self._connected_pair(tmp_path, rotation_interval=3600.0)
        )
        try:
            conn_a = transport_a._established_conn(id_b.mur_id)
            # Sesión recién creada: no debe rotar.
            rotated = await transport_a._rotate_session_if_needed(
                conn_a, id_b.mur_id
            )
            assert rotated is False
            # La conexión sigue establecida.
            assert transport_a._established_conn(id_b.mur_id) is not None
        finally:
            await transport_a.shutdown()
            await transport_b.shutdown()
            listener_b.cancel()

    async def test_rotate_session_if_needed_true_when_old(self, tmp_path):
        """Si la sesión supera el intervalo, _rotate_session_if_needed devuelve
        True y cierra la conexión (fuerza nuevo handshake en el próximo envío)."""
        transport_a, transport_b, id_a, id_b, ws_a, ws_b, listener_b = (
            await self._connected_pair(tmp_path, rotation_interval=1.0)
        )
        try:
            conn_a = transport_a._established_conn(id_b.mur_id)
            old_cid = conn_a.session.cid
            # Forzar la sesión como antigua (supera el intervalo de 1s).
            conn_a.established_at = iso(
                utcnow() - __import__("datetime", fromlist=["timedelta"]).timedelta(seconds=3600)
            )

            rotated = await transport_a._rotate_session_if_needed(
                conn_a, id_b.mur_id
            )
            assert rotated is True
            # La conexión debe estar cerrada y desregistrada.
            assert transport_a._established_conn(id_b.mur_id) is None
            assert conn_a.closed is True

        finally:
            await transport_a.shutdown()
            await transport_b.shutdown()
            listener_b.cancel()

    async def test_rotation_interval_zero_returns_false(self, tmp_path):
        """Con intervalo 0, _rotate_session_if_needed nunca rota aunque la
        sesión sea antigua."""
        transport_a, transport_b, id_a, id_b, ws_a, ws_b, listener_b = (
            await self._connected_pair(tmp_path, rotation_interval=0.0)
        )
        try:
            conn_a = transport_a._established_conn(id_b.mur_id)
            # Forzar la sesión como antigua.
            conn_a.established_at = iso(
                utcnow() - __import__("datetime", fromlist=["timedelta"]).timedelta(seconds=3600)
            )
            rotated = await transport_a._rotate_session_if_needed(
                conn_a, id_b.mur_id
            )
            assert rotated is False
            assert transport_a._established_conn(id_b.mur_id) is not None
        finally:
            await transport_a.shutdown()
            await transport_b.shutdown()
            listener_b.cancel()