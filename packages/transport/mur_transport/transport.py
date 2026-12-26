"""Transporte entre nodos MUR: WebSocket + sesiones cifradas + entrega fiable.

Responsabilidades:
- Aceptar conexiones entrantes y ejecutar el handshake respondedor.
- Dial y handshake iniciador hacia endpoints conocidos.
- Entrega al menos una vez con ACK, reintentos acotados y deduplicación
  por id de envelope (idempotencia).
- Protección contra replay (capa de sesión), abuso de solicitudes
  (rate limit por par) y mensajes fuera de tamaño/caducados.
- Reconexión con backoff exponencial tras caídas.
- Cierre unilateral de sesión sin depender del consentimiento remoto.

No depende de FastAPI: define ``WebSocketLike`` y un ``connector``
inyectable, lo que permite probarlo con sockets falsos en memoria.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Protocol

from mur_kernel.clock import iso, utcnow
from mur_kernel.errors import ProtocolError, SecurityError
from mur_kernel.ids import new_uuid
from mur_security.handshake import (
    build_hello_ack_v2,
    build_hello_v2,
    complete_initiator_v2,
    complete_responder_v2,
    cross_check_public_key,
    verify_hello_ack_v2,
    verify_hello_v2,
)
from mur_security.primitives import IdentityKeyMaterial
from mur_security.session import SecureSession
from mur_transport.messages import (
    Envelope,
    MessageType,
    SYSTEM_TYPES,
    AckPayload,
    ErrorPayload,
    PongPayload,
    SessionClosePayload,
    build_envelope,
    parse_envelope,
)

log = logging.getLogger("mur.transport")


class WebSocketLike(Protocol):
    """Interfaz mínima de WebSocket que necesita el transporte."""

    async def send_text(self, data: str) -> None: ...

    async def receive_text(self) -> str: ...

    async def close(self, code: int = 1000) -> None: ...


class DeliveryFailed(Exception):
    """No fue posible entregar un mensaje tras los reintentos."""

    def __init__(self, peer_mur_id: str, envelope_id: str, reason: str) -> None:
        super().__init__(f"entrega fallida a {peer_mur_id} [{envelope_id}]: {reason}")
        self.peer_mur_id = peer_mur_id
        self.envelope_id = envelope_id
        self.reason = reason


@dataclass
class TransportConfig:
    handshake_timeout: float = 10.0
    ack_timeout: float = 8.0
    max_retries: int = 3
    retry_backoff_base: float = 0.5
    heartbeat_interval: float = 30.0
    connect_timeout: float = 8.0
    max_message_bytes: int = 262144
    rate_limit_per_min: int = 60
    rate_limit_strikes_before_close: int = 5
    dedup_ttl: float = 600.0
    max_reconnect_backoff: float = 60.0
    dedup_max_entries: int = 5000
    reconnect_backoff_base: float = 2.0
    # --- señalización / relay (opcional) ---
    # Cuando se configura, el transporte reenvía frames cifrados a través
    # del servidor de señalización en lugar de dialar directamente al par.
    # El handshake MUR-HS-V2 sigue ocurriendo end-to-end; el relay solo ve
    # frames cifrados y nunca accede a claves privadas ni contenido.
    relay_endpoint: str | None = None
    relay_reconnect_interval: float = 5.0
    relay_max_retries: int = 5
    # --- rotación de claves de sesión (opcional) ---
    # Intervalo (segundos) tras el cual se dispara un re-handshake MUR-HS-V2
    # para derivar nuevas claves de sesión efímeras. 0 = desactivado.
    session_key_rotation_interval: float = 0.0


@dataclass
class _Pending:
    envelope: Envelope
    event: asyncio.Event
    attempts: int = 0
    failed: bool = False
    error: str = ""


@dataclass
class PeerConnection:
    peer_mur_id: str
    ws: WebSocketLike
    session: SecureSession
    direction: str = "out"  # "out" (dial) | "in" (aceptada)
    established_at: str = field(default_factory=lambda: iso(utcnow()))
    closed: bool = False
    last_pong: float = field(default_factory=time.monotonic)
    # clave Ed25519 (raw) presentada y verificada en el handshake
    peer_ed25519_pub: bytes = b""
    _heartbeat_task: asyncio.Task | None = field(default=None, repr=False)


Connector = Callable[[str, float], Awaitable[WebSocketLike]]
EventHandler = Callable[[Envelope, PeerConnection], Awaitable[None]]


async def _default_connector(uri: str, timeout: float) -> WebSocketLike:
    """Conector de producción basado en la librería ``websockets``."""
    import websockets

    conn = await asyncio.wait_for(
        websockets.connect(
            uri,
            max_size=2**20,
            ping_interval=20,
            ping_timeout=20,
            open_timeout=timeout,
        ),
        timeout=timeout + 2,
    )
    return _WebsocketsAdapter(conn)


class _WebsocketsAdapter:
    def __init__(self, ws: Any) -> None:
        self._ws = ws

    async def send_text(self, data: str) -> None:
        from websockets.exceptions import ConnectionClosed

        try:
            await self._ws.send(data)
        except ConnectionClosed as exc:
            raise ConnectionError("websocket cerrado") from exc

    async def receive_text(self) -> str:
        from websockets.exceptions import ConnectionClosed

        try:
            message = await self._ws.recv()
        except ConnectionClosed as exc:
            raise ConnectionError("websocket cerrado") from exc
        if not isinstance(message, str):
            raise ConnectionError("frame binario no soportado por el protocolo MUR")
        return message

    async def close(self, code: int = 1000) -> None:
        await self._ws.close(code)


class _RelayWSAdapter:
    """WebSocketLike que envía/recibe a través del servidor de señalización.

    send_text reenvía un frame cifrado a un par concreto vía señalización.
    receive_text espera en una cola de mensajes recibidos del señalizador
    dirigidos a este par.
    """

    def __init__(self, transport: "MurTransport", peer_mur_id: str) -> None:
        self._transport = transport
        self._peer_mur_id = peer_mur_id
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self._closed = False

    async def send_text(self, data: str) -> None:
        if self._closed:
            raise ConnectionError("relay cerrado")
        try:
            frame = json.loads(data)
        except (json.JSONDecodeError, ValueError):
            raise ConnectionError("frame no es JSON válido") from None
        await self._transport._send_via_relay(self._peer_mur_id, frame)

    async def receive_text(self) -> str:
        if self._closed:
            raise ConnectionError("relay cerrado")
        item = await self._queue.get()
        if item is None:
            raise ConnectionError("relay cerrado por el par")
        return item

    async def close(self, code: int = 1000) -> None:
        self._closed = True
        try:
            await self._queue.put(None)
        except Exception:
            pass

    def _deliver(self, frame_json: str) -> None:
        """Llamado por el bucle de relay cuando llega un frame de este par."""
        if not self._closed:
            self._queue.put_nowait(frame_json)


class MurTransport:
    """Gestiona las sesiones cifradas y la entrega de mensajes del nodo."""

    def __init__(
        self,
        keys: IdentityKeyMaterial,
        mur_id: str,
        config: TransportConfig | None = None,
        connector: Connector | None = None,
        get_peer_public_key: Callable[[str], bytes | None] | None = None,
        get_peer_endpoint: Callable[[str], str | None] | None = None,
        allow_reconnect: Callable[[str], bool] | None = None,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
        on_incident: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self._keys = keys
        self._mur_id = mur_id
        self._cfg = config or TransportConfig()
        self._connector = connector or _default_connector
        self._get_peer_public_key = get_peer_public_key
        self._get_peer_endpoint = get_peer_endpoint
        self._allow_reconnect = allow_reconnect
        self._on_event = on_event or (lambda kind, detail: None)
        self._on_incident = on_incident or (lambda category, severity, detail: None)
        # Pares cerrados explícitamente (close_peer): no se reconectan
        # automáticamente hasta un envío explícito nuevo.
        self._closed_peers: set[str] = set()

        self._handlers: dict[MessageType, EventHandler] = {}
        self._connections: dict[str, list[PeerConnection]] = {}
        self._pending: dict[str, _Pending] = {}
        self._seen: dict[str, float] = {}
        self._rate: dict[str, deque[float]] = {}
        self._strikes: dict[str, tuple[int, float]] = {}
        self._reconnect_tasks: dict[str, asyncio.Task] = {}
        self._reconnect_attempts: dict[str, int] = {}
        self._handler_tasks: set[asyncio.Task] = set()
        self._shutdown = False
        self._conn_lock = asyncio.Lock()
        self._temp_handshake_handlers: dict[str, EventHandler] = {}
        self._pending_hs2: dict[str, tuple[asyncio.Event, dict]] = {}
        # --- estado de relay (señalización) ---
        self._relay_endpoint = self._cfg.relay_endpoint
        self._relay_ws: WebSocketLike | None = None
        self._relay_task: asyncio.Task | None = None
        self._relay_pending: dict[str, asyncio.Event] = {}
        self._relay_pending_lock = asyncio.Lock()
        self._relay_connected = asyncio.Event()
        self._relay_shutdown = False

    # ------------------------------------------------------------ registro
    @property
    def mur_id(self) -> str:
        return self._mur_id

    def register_handler(self, msg_type: MessageType, handler: EventHandler) -> None:
        if msg_type in SYSTEM_TYPES:
            raise ProtocolError(f"el tipo de sistema {msg_type} está reservado al transporte")
        self._handlers[msg_type] = handler

    # ------------------------------------------------------- conexiones
    def _register_conn(self, conn: PeerConnection) -> None:
        self._connections.setdefault(conn.peer_mur_id, []).append(conn)

    def _unregister_conn(self, conn: PeerConnection) -> None:
        conns = self._connections.get(conn.peer_mur_id, [])
        if conn in conns:
            conns.remove(conn)
        if not conns:
            self._connections.pop(conn.peer_mur_id, None)

    def _established_conn(self, peer_mur_id: str) -> PeerConnection | None:
        for conn in self._connections.get(peer_mur_id, ()):
            if not conn.closed and conn.session is not None:
                return conn
        return None

    def connections_status(self) -> list[dict[str, Any]]:
        """Estado de las sesiones activas (para la API local)."""
        result = []
        for peer, conns in self._connections.items():
            for conn in conns:
                result.append(
                    {
                        "peer_mur_id": peer,
                        "state": "closed" if conn.closed else "established",
                        "direction": conn.direction,
                        "cid": conn.session.cid if conn.session else "",
                        "established_at": conn.established_at,
                        "seq_send": conn.session.seq_send if conn.session else 0,
                        "seq_recv_last": conn.session.seq_recv_last if conn.session else -1,
                    }
                )
        return result

    async def handle_incoming_ws(self, ws: WebSocketLike) -> None:
        """Punto de entrada del endpoint WebSocket del nodo (lado respondedor)."""
        conn: PeerConnection | None = None
        try:
            first = await asyncio.wait_for(ws.receive_text(), self._cfg.handshake_timeout)
            message = json.loads(first)
            if not isinstance(message, dict) or message.get("t") != "hs1":
                await self._safe_close(ws, 1002)
                return
            peer_mid, ik, _ak_static, peer_ek = verify_hello_v2(message)
            stored = self._get_peer_public_key(peer_mid) if self._get_peer_public_key else None
            cross_check_public_key(peer_mid, ik, stored)
            ack, responder_ephemeral = build_hello_ack_v2(
                message["cid"], message, self._keys, self._mur_id
            )
            await ws.send_text(json.dumps(ack))
            session = complete_responder_v2(
                message["cid"], message, ack, self._keys, self._mur_id, responder_ephemeral
            )
            conn = PeerConnection(
                peer_mur_id=peer_mid, ws=ws, session=session, direction="in",
                peer_ed25519_pub=ik,
            )
            self._register_conn(conn)
            self._on_event(
                "connection.established", {"peer": peer_mid, "direction": "in"}
            )
            await self._read_loop(conn)
        except asyncio.CancelledError:
            raise
        except (SecurityError, ProtocolError) as exc:
            self._on_incident(
                "security",
                "warning",
                {"stage": "inbound_handshake", "error": str(exc)},
            )
            await self._safe_close(ws, 1008)
        except (ConnectionError, asyncio.TimeoutError, OSError, ValueError):
            pass  # caída normal de la conexión
        finally:
            if conn is not None:
                conn.closed = True
                self._unregister_conn(conn)
                self._on_event("connection.closed", {"peer": conn.peer_mur_id, "direction": "in"})

    async def ensure_connection(self, peer_mur_id: str, endpoint: str | None = None) -> PeerConnection:
        """Devuelve una sesión establecida con el par; diala si no existe.

        Cuando ``relay_endpoint`` está configurado, la conexión se establece
        a través del servidor de señalización en lugar de dialar directamente
        al par. El handshake MUR-HS-V2 ocurre end-to-end; el relay solo ve
        frames cifrados.
        """
        async with self._conn_lock:
            existing = self._established_conn(peer_mur_id)
            if existing is not None:
                return existing
            if self._shutdown:
                raise DeliveryFailed(peer_mur_id, "", "transporte en cierre")
            if self._relay_endpoint:
                return await self._ensure_via_relay(peer_mur_id)
            endpoint = endpoint or (
                self._get_peer_endpoint(peer_mur_id) if self._get_peer_endpoint else None
            )
            if not endpoint:
                raise DeliveryFailed(peer_mur_id, "", "no se conoce el endpoint del par")
            ws = await self._connector(endpoint, self._cfg.connect_timeout)
            try:
                conn = await self._dial_and_handshake(peer_mur_id, ws)
            except BaseException:
                await self._safe_close(ws, 1002)
                raise
            self._reconnect_attempts.pop(peer_mur_id, None)
            self._closed_peers.discard(peer_mur_id)
            return conn

    async def _dial_and_handshake(self, peer_mur_id: str, ws: WebSocketLike) -> PeerConnection:
        cid = new_uuid()
        hello, initiator_ephemeral = build_hello_v2(cid, self._keys, self._mur_id)
        await ws.send_text(json.dumps(hello))
        ack_raw = await asyncio.wait_for(ws.receive_text(), self._cfg.handshake_timeout)
        ack = json.loads(ack_raw)
        peer_mid, ik, _ak_static, peer_ek = verify_hello_ack_v2(ack, hello)
        if peer_mid != peer_mur_id:
            raise SecurityError(
                f"el handshake respondió como {peer_mid}, se esperaba {peer_mur_id}"
            )
        stored = (
            self._get_peer_public_key(peer_mid) if self._get_peer_public_key else None
        )
        cross_check_public_key(peer_mid, ik, stored)
        session = complete_initiator_v2(
            cid, hello, ack, self._keys, self._mur_id, initiator_ephemeral
        )
        conn = PeerConnection(
            peer_mur_id=peer_mur_id, ws=ws, session=session, direction="out",
            peer_ed25519_pub=ik,
        )
        self._register_conn(conn)
        conn._heartbeat_task = asyncio.create_task(self._heartbeat_loop(conn))
        # El read loop de la conexión saliente consume ACK, respuestas y
        # mensajes entrantes del par.
        asyncio.create_task(self._read_loop(conn))
        self._on_event(
            "connection.established", {"peer": peer_mur_id, "direction": "out"}
        )
        return conn

    async def _heartbeat_loop(self, conn: PeerConnection) -> None:
        try:
            while not conn.closed and not self._shutdown:
                await asyncio.sleep(self._cfg.heartbeat_interval)
                if conn.closed:
                    break
                staleness = time.monotonic() - conn.last_pong
                if staleness > 3 * self._cfg.heartbeat_interval + self._cfg.ack_timeout:
                    log.info("heartbeat: conexión con %s estancada", conn.peer_mur_id)
                    await self._safe_close(conn.ws, 1000)
                    break
                await conn.ws.send_text(json.dumps({"t": "ping"}))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - la caída se gestiona en el read loop
            pass

    # ------------------------------------------------------------- envío
    async def send(
        self,
        peer_mur_id: str,
        msg_type: MessageType,
        payload: Any,
        conv_id: str | None = None,
        expect_ack: bool = True,
        ttl_seconds: float | None = None,
    ) -> Envelope:
        """Envía un mensaje validado; con ``expect_ack`` espera confirmación."""
        envelope = build_envelope(
            self._mur_id,
            peer_mur_id,
            msg_type,
            payload,
            conv_id=conv_id,
            ttl_seconds=ttl_seconds,
        )
        await self._deliver(peer_mur_id, envelope, expect_ack=expect_ack)
        return envelope

    async def _deliver(self, peer_mur_id: str, envelope: Envelope, expect_ack: bool) -> None:
        pending: _Pending | None = None
        if expect_ack:
            pending = _Pending(envelope=envelope, event=asyncio.Event())
            self._pending[envelope.id] = pending

        last_error = "desconocido"
        for attempt in range(self._cfg.max_retries + 1):
            if self._shutdown:
                last_error = "transporte en cierre"
                break
            try:
                conn = await self.ensure_connection(peer_mur_id)
            except (DeliveryFailed, SecurityError, OSError, asyncio.TimeoutError) as exc:
                last_error = f"conexión: {exc}"
                await asyncio.sleep(self._retry_delay(attempt))
                continue
            # Rotación de claves de sesión si el intervalo está configurado
            # y ha transcurrido desde el establecimiento de la sesión.
            # La rotación cierra la conexión actual y establece una nueva
            # (nuevo dial + handshake MUR-HS-V2 con claves efímeras nuevas).
            if self._cfg.session_key_rotation_interval > 0:
                rotated = await self._rotate_session_if_needed(conn, peer_mur_id)
                if rotated:
                    conn = await self.ensure_connection(peer_mur_id)
            wire_envelope = envelope.model_dump(by_alias=True, mode="json")
            frame = conn.session.seal(wire_envelope)
            try:
                await conn.ws.send_text(json.dumps(frame))
            except (ConnectionError, OSError) as exc:
                conn.closed = True
                self._unregister_conn(conn)
                last_error = f"envío: {exc}"
                await asyncio.sleep(self._retry_delay(attempt))
                continue
            if not expect_ack:
                return
            try:
                await asyncio.wait_for(pending.event.wait(), self._cfg.ack_timeout)  # type: ignore[union-attr]
                if pending.failed:  # type: ignore[union-attr]
                    last_error = pending.error  # type: ignore[union-attr]
                    await asyncio.sleep(self._retry_delay(attempt))
                    continue
                return
            except asyncio.TimeoutError:
                last_error = f"sin ACK de {peer_mur_id} en {self._cfg.ack_timeout}s"
                await asyncio.sleep(self._retry_delay(attempt))

        if pending is not None:
            pending.failed = True
            self._pending.pop(envelope.id, None)
            raise DeliveryFailed(peer_mur_id, envelope.id, last_error)

    async def _rotate_session_if_needed(
        self, conn: PeerConnection, peer_mur_id: str
    ) -> bool:
        """Cierra la conexión actual si ha superado el intervalo de rotación,
        para que la próxima entrega establezca una nueva sesión MUR-HS-V2
        con claves efímeras nuevas (forward secrecy por rotación).

        Devuelve True si se cerró la conexión (rotación ejecutada), False si
        no fue necesario rotar.
        """
        interval = self._cfg.session_key_rotation_interval
        if interval <= 0:
            return False
        try:
            established = conn.established_at
        except AttributeError:
            return False
        try:
            established_dt = datetime.fromisoformat(established)
        except (ValueError, TypeError):
            return False
        elapsed = (datetime.now(timezone.utc) - established_dt).total_seconds()
        if elapsed < interval:
            return False

        self._on_event(
            "session.rotation.start",
            {"peer": peer_mur_id, "elapsed_s": elapsed, "interval_s": interval},
        )

        # Cerrar la conexión actual; ensure_connection creará una nueva.
        conn.closed = True
        self._unregister_conn(conn)
        try:
            await self._safe_close(conn.ws, 1000)
        except Exception:  # noqa: BLE001
            pass

        self._on_event(
            "session.rotation.completed",
            {"peer": peer_mur_id},
        )
        return True

    def _retry_delay(self, attempt: int) -> float:
        return (
            min(8.0, self._cfg.retry_backoff_base * (2**attempt))
            + random.uniform(0, 0.2)
        )

    async def close_peer(self, peer_mur_id: str, reason: str = "cierre local") -> None:
        """Cierra unilateralmente la sesión con un par (sin consentimiento remoto)."""
        self._closed_peers.add(peer_mur_id)
        self._reconnect_attempts.pop(peer_mur_id, None)
        task = self._reconnect_tasks.pop(peer_mur_id, None)
        if task:
            task.cancel()
        for conn in list(self._connections.get(peer_mur_id, ())):
            conn.closed = True
            try:
                envelope = build_envelope(
                    self._mur_id,
                    peer_mur_id,
                    MessageType.SESSION_CLOSE,
                    SessionClosePayload(reason=reason),
                )
                frame = conn.session.seal(envelope.model_dump(by_alias=True, mode="json"))
                await conn.ws.send_text(json.dumps(frame))
            except Exception:  # noqa: BLE001 - best effort
                pass
            await self._safe_close(conn.ws, 1000)
            self._unregister_conn(conn)
        self._on_event("session.closed_local", {"peer": peer_mur_id, "reason": reason})


    async def shutdown(self) -> None:
        self._shutdown = True
        await self.stop_relay()
        for task in list(self._reconnect_tasks.values()):
            task.cancel()
        self._reconnect_tasks.clear()
        for task in list(self._handler_tasks):
            task.cancel()
        if self._handler_tasks:
            await asyncio.gather(*self._handler_tasks, return_exceptions=True)
        self._handler_tasks.clear()
        for conns in list(self._connections.values()):
            for conn in conns:
                conn.closed = True
                if conn._heartbeat_task:
                    conn._heartbeat_task.cancel()
                await self._safe_close(conn.ws, 1000)
        self._connections.clear()
        for pending in self._pending.values():
            pending.failed = True
            pending.error = "transporte en cierre"
            pending.event.set()
        self._pending.clear()


    # ---------------------------------------------------------- señalización / relay
    async def start_relay(self) -> None:
        if not self._relay_endpoint:
            return
        if self._relay_task is not None:
            return
        self._relay_shutdown = False
        self._relay_task = asyncio.create_task(self._relay_loop())

    async def stop_relay(self) -> None:
        self._relay_shutdown = True
        if self._relay_task is not None:
            self._relay_task.cancel()
            self._relay_task = None
        if self._relay_ws is not None:
            try:
                await self._relay_ws.close(1000)
            except Exception:
                pass
            self._relay_ws = None
        self._relay_connected.clear()

    async def _relay_loop(self) -> None:
        while not self._relay_shutdown:
            try:
                ws = await self._connector(self._relay_endpoint, self._cfg.connect_timeout)
                self._relay_ws = ws
                self._relay_connected.set()
                self._on_event("relay.connected", {"endpoint": self._relay_endpoint})
                while not self._relay_shutdown:
                    try:
                        raw = await ws.receive_text()
                    except (ConnectionError, OSError):
                        break
                    try:
                        message = json.loads(raw)
                    except (json.JSONDecodeError, ValueError):
                        continue
                    if not isinstance(message, dict):
                        continue
                    from_peer = message.get("from", "")
                    frame = message.get("frame")
                    if not from_peer or frame is None:
                        continue
                    await self._relay_receive_frame(from_peer, frame)
            except (ConnectionError, OSError, asyncio.TimeoutError) as exc:
                self._relay_connected.clear()
                self._on_incident(
                    "connectivity", "warning",
                    {"stage": "relay_connect", "error": str(exc)},
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("error en el bucle de relay")
            if not self._relay_shutdown:
                await asyncio.sleep(self._cfg.relay_reconnect_interval)
        self._relay_connected.clear()
        self._relay_ws = None

    async def _relay_receive_frame(self, from_peer: str, frame: dict) -> None:
        frame_type = frame.get("t", "")
        # Si es un hs2 y estamos esperando hs2 de este par, entregarlo al pending.
        if frame_type == "hs2":
            pending = self._pending_hs2.get(from_peer)
            if pending is not None:
                event, hello = pending
                hello_from_peer = hello  # el hello original enviado
                event.set()
                # Guardamos el ack para que _ensure_via_relay lo lea
                self._pending_hs2[from_peer] = (event, hello, frame)
                return
            # hs2 sin quién lo espere: ignorar (no iniciamos handshake como
            # respondedor ante un hs2 no solicitado).
            return

        conn = self._established_conn(from_peer)
        if conn is None:
            if frame_type == "hs1":
                try:
                    ack, responder_ephemeral = build_hello_ack_v2(
                        frame.get("cid", new_uuid()), frame, self._keys, self._mur_id
                    )
                    await self._send_via_relay(from_peer, ack)
                    session = complete_responder_v2(
                        frame.get("cid", new_uuid()), frame, ack, self._keys, self._mur_id,
                        responder_ephemeral,
                    )
                    conn = PeerConnection(
                        peer_mur_id=from_peer,
                        ws=_RelayWSAdapter(self, from_peer),
                        session=session,
                        direction="in",
                    )
                    self._register_conn(conn)
                    self._on_event(
                        "connection.established",
                        {"peer": from_peer, "direction": "in", "via": "relay"},
                    )
                except (SecurityError, ProtocolError) as exc:
                    self._on_incident(
                        "security", "warning",
                        {
                            "stage": "relay_inbound_handshake",
                            "peer": from_peer,
                            "error": str(exc),
                        },
                    )
                    return
            else:
                # Frame sin tipo conocido y sin sesión: ignorar.
                return
        await self._handle_frame(json.dumps(frame), conn)

    async def _send_via_relay(self, peer_mur_id: str, frame: dict) -> None:
        if self._relay_ws is None or not self._relay_connected.is_set():
            raise DeliveryFailed(peer_mur_id, "", "relay no conectado")
        message = json.dumps({"to": peer_mur_id, "frame": frame})
        try:
            await self._relay_ws.send_text(message)
        except (ConnectionError, OSError) as exc:
            self._relay_connected.clear()
            raise DeliveryFailed(peer_mur_id, "", f"relay send: {exc}") from exc

    async def _ensure_via_relay(self, peer_mur_id: str) -> PeerConnection:
        async with self._conn_lock:
            existing = self._established_conn(peer_mur_id)
            if existing is not None:
                return existing
            if self._shutdown:
                raise DeliveryFailed(peer_mur_id, "", "transporte en cierre")
            await self.start_relay()
            for _ in range(int(self._cfg.connect_timeout / 0.25)):
                if self._relay_connected.is_set():
                    break
                await asyncio.sleep(0.25)
            if not self._relay_connected.is_set():
                raise DeliveryFailed(peer_mur_id, "", "relay no disponible")

            cid = new_uuid()
            hello, initiator_ephemeral = build_hello_v2(cid, self._keys, self._mur_id)
            await self._send_via_relay(peer_mur_id, hello)

            event = asyncio.Event()
            self._pending_hs2[peer_mur_id] = (event, hello)

            try:
                await asyncio.wait_for(event.wait(), self._cfg.handshake_timeout)
            except asyncio.TimeoutError as exc:
                self._pending_hs2.pop(peer_mur_id, None)
                raise DeliveryFailed(peer_mur_id, "", "timeout esperando hs2 del relay") from exc

            pending = self._pending_hs2.pop(peer_mur_id, None)
            if pending is None or len(pending) < 3:
                raise DeliveryFailed(peer_mur_id, "", "hs2 no recibido por relay")
            ack_dict = pending[2]

            from mur_security.handshake import (
                verify_hello_ack_v2, complete_initiator_v2, cross_check_public_key,
            )
            peer_mid, ik, _ak_static, peer_ek = verify_hello_ack_v2(ack_dict, hello)
            if peer_mid != peer_mur_id:
                raise DeliveryFailed(peer_mur_id, "", f"relay respondió como {peer_mid}")
            stored = self._get_peer_public_key(peer_mid) if self._get_peer_public_key else None
            cross_check_public_key(peer_mid, ik, stored)
            session = complete_initiator_v2(
                cid, hello, ack_dict, self._keys, self._mur_id, initiator_ephemeral
            )
            conn = PeerConnection(
                peer_mur_id=peer_mur_id,
                ws=_RelayWSAdapter(self, peer_mur_id),
                session=session,
                direction="out",
            )
            self._register_conn(conn)
            self._reconnect_attempts.pop(peer_mur_id, None)
            self._closed_peers.discard(peer_mur_id)
            self._on_event(
                "connection.established",
                {"peer": peer_mur_id, "direction": "out", "via": "relay"},
            )
            return conn

        self._shutdown = True
        for task in list(self._reconnect_tasks.values()):
            task.cancel()
        self._reconnect_tasks.clear()
        for task in list(self._handler_tasks):
            task.cancel()
        if self._handler_tasks:
            await asyncio.gather(*self._handler_tasks, return_exceptions=True)
        self._handler_tasks.clear()
        for conns in list(self._connections.values()):
            for conn in conns:
                conn.closed = True
                if conn._heartbeat_task:
                    conn._heartbeat_task.cancel()
                await self._safe_close(conn.ws, 1000)
        self._connections.clear()
        for pending in self._pending.values():
            pending.failed = True
            pending.error = "transporte en cierre"
            pending.event.set()
        self._pending.clear()

    # ---------------------------------------------------------- recepción
    async def _read_loop(self, conn: PeerConnection) -> None:
        try:
            while not conn.closed and not self._shutdown:
                raw = await conn.ws.receive_text()
                await self._handle_frame(raw, conn)
        except asyncio.CancelledError:
            raise
        except (ConnectionError, OSError):
            pass
        except Exception:  # noqa: BLE001
            log.exception("read loop inesperado con %s", conn.peer_mur_id)
        finally:
            conn.closed = True
            if conn._heartbeat_task:
                conn._heartbeat_task.cancel()
            self._unregister_conn(conn)
            self._on_event(
                "connection.closed", {"peer": conn.peer_mur_id, "direction": conn.direction}
            )
            self._maybe_schedule_reconnect(conn.peer_mur_id)

    async def _handle_frame(self, raw: str, conn: PeerConnection) -> None:
        # Límite de tamaño del frame (margen por base64 y cabecera JSON).
        if len(raw) > self._cfg.max_message_bytes * 2 + 512:
            self._on_incident(
                "protocol",
                "warning",
                {"stage": "frame_size", "peer": conn.peer_mur_id, "bytes": len(raw)},
            )
            return
        try:
            frame = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            self._on_incident(
                "protocol", "warning", {"stage": "frame_json", "peer": conn.peer_mur_id}
            )
            return
        if not isinstance(frame, dict):
            return
        frame_type = frame.get("t")
        if frame_type == "enc":
            try:
                envelope_dict = conn.session.open(frame)
            except SecurityError as exc:
                self._on_incident(
                    "security",
                    "warning",
                    {"stage": "frame_open", "peer": conn.peer_mur_id, "error": str(exc)},
                )
                await self._safe_close(conn.ws, 1008)
                conn.closed = True
                return
            await self._dispatch(envelope_dict, conn)
        elif frame_type == "ping":
            try:
                await conn.ws.send_text(json.dumps({"t": "pong"}))
            except (ConnectionError, OSError):
                conn.closed = True

    async def _dispatch(self, envelope_dict: dict[str, Any], conn: PeerConnection) -> None:
        peer = conn.peer_mur_id
        # 1) Rate limit por par (protección contra abuso de solicitudes).
        if not self._allow_rate(peer):
            self._register_strike(peer)
            self._on_incident(
                "security",
                "warning",
                {"stage": "rate_limit", "peer": peer},
            )
            if self._strikes.get(peer, (0, 0))[0] >= self._cfg.rate_limit_strikes_before_close:
                await self._safe_close(conn.ws, 1008)
                conn.closed = True
            return
        # 2) Validación exhaustiva del envelope.
        try:
            envelope = parse_envelope(envelope_dict, self._mur_id, self._cfg.max_message_bytes)
        except ProtocolError as exc:
            self._on_incident(
                "protocol", "warning", {"stage": "envelope", "peer": peer, "error": str(exc)}
            )
            return
        # 3) Deduplicación (idempotencia por id).
        self._prune_seen()
        if envelope.id in self._seen:
            # Duplicado: no se reprocesa, pero se re-ACK (puede haberse
            # perdido el ACK original).
            if envelope.type not in SYSTEM_TYPES:
                await self._send_ack(conn, envelope.id)
            return
        self._seen[envelope.id] = time.monotonic()
        # 4) Mensajes de sistema.
        if envelope.type in SYSTEM_TYPES:
            await self._handle_system(envelope, conn)
            return
        # 5) ACK de entrega y despacho al handler registrado. El handler se
        #    ejecuta DESACOPLEADO del read loop: si un handler responde por
        #    la misma conexión esperando ACK, el read loop debe seguir
        #    consumiendo frames (si no, deadlock garantizado).
        await self._send_ack(conn, envelope.id)
        handler = self._handlers.get(envelope.type)
        if handler is None:
            await self._send_error(
                conn, envelope.id, "unknown_type", f"sin handler para {envelope.type}"
            )
            return
        self._schedule_handler(handler, envelope, conn)

    def _schedule_handler(
        self, handler: EventHandler, envelope: Envelope, conn: PeerConnection
    ) -> None:
        task = asyncio.create_task(self._run_handler(handler, envelope, conn))
        self._handler_tasks.add(task)
        task.add_done_callback(self._handler_tasks.discard)

    async def _run_handler(
        self, handler: EventHandler, envelope: Envelope, conn: PeerConnection
    ) -> None:
        try:
            await handler(envelope, conn)
            self._on_event(
                "message.received",
                {"peer": conn.peer_mur_id, "type": str(envelope.type)},
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("handler falló para %s de %s", envelope.type, conn.peer_mur_id)
            self._on_incident(
                "protocol",
                "error",
                {"stage": "handler", "type": str(envelope.type), "peer": conn.peer_mur_id},
            )
            await self._send_error(
                conn, envelope.id, "handler_error", "error interno"
            )

    async def _handle_system(self, envelope: Envelope, conn: PeerConnection) -> None:
        msg_type = envelope.type
        if msg_type == MessageType.ACK:
            ref = envelope.payload.get("ref", "")
            pending = self._pending.get(ref)
            if pending is not None:
                self._pending.pop(ref, None)
                pending.event.set()
        elif msg_type == MessageType.PING:
            try:
                pong = build_envelope(self._mur_id, conn.peer_mur_id, MessageType.PONG, PongPayload())
                frame = conn.session.seal(pong.model_dump(by_alias=True, mode="json"))
                await conn.ws.send_text(json.dumps(frame))
            except (ConnectionError, OSError):
                conn.closed = True
        elif msg_type == MessageType.PONG:
            conn.last_pong = time.monotonic()
        elif msg_type == MessageType.ERROR:
            ref = envelope.payload.get("ref") or ""
            pending = self._pending.get(ref)
            if pending is not None:
                self._pending.pop(ref, None)
                pending.failed = True
                pending.error = envelope.payload.get("message", "error remoto")
                pending.event.set()
        elif msg_type == MessageType.SESSION_CLOSE:
            # Cierre unilateral respetado de inmediato.
            self._on_event(
                "session.closed_remote",
                {"peer": conn.peer_mur_id, "reason": envelope.payload.get("reason", "")},
            )
            conn.closed = True
            await self._safe_close(conn.ws, 1000)

    async def _send_ack(self, conn: PeerConnection, ref: str) -> None:
        try:
            ack = build_envelope(self._mur_id, conn.peer_mur_id, MessageType.ACK, AckPayload(ref=ref))
            frame = conn.session.seal(ack.model_dump(by_alias=True, mode="json"))
            await conn.ws.send_text(json.dumps(frame))
        except (ConnectionError, OSError):
            conn.closed = True

    async def _send_error(
        self, conn: PeerConnection, ref: str, code: str, message: str
    ) -> None:
        try:
            error = build_envelope(
                self._mur_id,
                conn.peer_mur_id,
                MessageType.ERROR,
                ErrorPayload(code=code, message=message, ref=ref),
            )
            frame = conn.session.seal(error.model_dump(by_alias=True, mode="json"))
            await conn.ws.send_text(json.dumps(frame))
        except (ConnectionError, OSError):
            conn.closed = True

    # -------------------------------------------------- rate limit / dedup
    def _allow_rate(self, peer_mur_id: str) -> bool:
        now = time.monotonic()
        window = 60.0
        bucket = self._rate.setdefault(peer_mur_id, deque())
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= self._cfg.rate_limit_per_min:
            return False
        bucket.append(now)
        return True

    def _register_strike(self, peer_mur_id: str) -> None:
        now = time.monotonic()
        count, started = self._strikes.get(peer_mur_id, (0, now))
        if now - started > 120.0:
            count, started = 0, now
        self._strikes[peer_mur_id] = (count + 1, started)

    def _prune_seen(self) -> None:
        if len(self._seen) <= self._cfg.dedup_max_entries:
            return
        now = time.monotonic()
        expired = [key for key, ts in self._seen.items() if now - ts > self._cfg.dedup_ttl]
        for key in expired:
            self._seen.pop(key, None)
        # Si sigue siendo demasiado grande, eliminar los más antiguos.
        if len(self._seen) > self._cfg.dedup_max_entries:
            ordered = sorted(self._seen.items(), key=lambda item: item[1])
            for key, _ts in ordered[: len(ordered) // 2]:
                self._seen.pop(key, None)

    # --------------------------------------------------------- reconexión
    def _reconnect_allowed(self, peer_mur_id: str) -> bool:
        if peer_mur_id in self._closed_peers:
            return False
        if self._allow_reconnect is not None and not self._allow_reconnect(peer_mur_id):
            return False
        return True

    def _maybe_schedule_reconnect(self, peer_mur_id: str) -> None:
        if self._shutdown:
            return
        if self._established_conn(peer_mur_id) is not None:
            return
        if peer_mur_id in self._reconnect_tasks:
            return
        if not self._reconnect_allowed(peer_mur_id):
            return
        endpoint = (
            self._get_peer_endpoint(peer_mur_id) if self._get_peer_endpoint else None
        )
        if not endpoint:
            return
        self._reconnect_attempts[peer_mur_id] = 0
        self._reconnect_tasks[peer_mur_id] = asyncio.create_task(
            self._reconnect_loop(peer_mur_id)
        )

    async def _reconnect_loop(self, peer_mur_id: str) -> None:
        attempt = 0
        try:
            while not self._shutdown:
                attempt += 1
                self._reconnect_attempts[peer_mur_id] = attempt
                backoff = min(
                    self._cfg.max_reconnect_backoff,
                    self._cfg.reconnect_backoff_base * (2 ** (attempt - 1))
                    + random.uniform(0, 1.0),
                )
                await asyncio.sleep(backoff)
                if self._shutdown or self._established_conn(peer_mur_id) is not None:
                    break
                if not self._reconnect_allowed(peer_mur_id):
                    break  # el par fue bloqueado o cerrado explícitamente
                try:
                    await self.ensure_connection(peer_mur_id)
                    log.info("reconexión establecida con %s", peer_mur_id)
                    break
                except Exception:  # noqa: BLE001 - se reintenta con backoff
                    log.debug("reconexión con %s falló (intento %s)", peer_mur_id, attempt)
        except asyncio.CancelledError:
            raise
        finally:
            self._reconnect_tasks.pop(peer_mur_id, None)

    # ------------------------------------------------------------- varios
    async def _safe_close(self, ws: WebSocketLike, code: int = 1000) -> None:
        try:
            await ws.close(code)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def peer_public_key_from_profile(profile: dict[str, Any]) -> bytes | None:
        """Extrae la clave Ed25519 (raw) de un perfil de anuncio."""
        from mur_security.primitives import b64d

        public_key = profile.get("public_key")
        if not public_key:
            return None
        try:
            return b64d(public_key)
        except Exception:  # noqa: BLE001
            return None