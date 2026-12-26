"""Integración de dos nodos MUR reales: sockets WebSocket reales.

Escenario completo entre dos instancias independientes (bases de datos,
identidades y procesos separados):

1. A genera una invitación firmada; B la usa para solicitar conexión.
2. A acepta manualmente; ambas relaciones quedan CONNECTED.
3. Mensajería directa B -> A con entrega confirmada (ACK).
4. Cooperación: A delega una tarea de traducción a B (capacidad que sólo
   anuncia B); B acepta (política auto-accept), la ejecuta con su propio
   proveedor simulador y entrega el resultado con evidencia; A verifica e
   integra.
5. Bloqueo: A bloquea a B; el tráfico entrante se descarta y se registra.
"""

from __future__ import annotations

import asyncio
import inspect
import socket
import threading
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Union

import httpx
import pytest
import uvicorn

from mur_node.app import create_app
from mur_node.config import NodeConfig
from mur_node.container import NodeContainer

Predicate = Union[Callable[[], bool], Callable[[], Awaitable[bool]]]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RunningNode:
    def __init__(
        self,
        name: str,
        data_dir: Path,
        capabilities: list[str],
        port: int | None = None,
    ) -> None:
        self.name = name
        self.port = port if port is not None else _free_port()
        self.config = NodeConfig(
            data_dir=data_dir,
            host="127.0.0.1",
            port=self.port,
            mdns_enabled=False,
            name=name,
            capabilities=capabilities,
        )
        self.container = NodeContainer(self.config)
        self.app = create_app(self.container)
        self.server = uvicorn.Server(
            uvicorn.Config(
                self.app, host="127.0.0.1", port=self.port, log_level="warning"
            )
        )
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.container.api_token}"}

    def start(self) -> None:
        self.thread.start()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                with httpx.Client(timeout=1.0) as client:
                    response = client.get(f"{self.base_url}/api/system/health")
                    if response.status_code == 200:
                        return
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        raise RuntimeError(f"el nodo {self.name} no arrancó a tiempo")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)


@pytest.fixture
def two_nodes(tmp_path):
    node_a = RunningNode("MUR-01", tmp_path / "node-a", capabilities=["summarization"])
    node_b = RunningNode("MUR-02", tmp_path / "node-b", capabilities=["translation"])
    node_a.start()
    node_b.start()
    try:
        yield node_a, node_b
    finally:
        node_a.stop()
        node_b.stop()


async def _wait_for(predicate: Predicate, timeout: float = 20.0, interval: float = 0.15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if inspect.isawaitable(result):
            result = await result
        if result:
            return True
        await asyncio.sleep(interval)
    return False


class TestTwoNodes:
    async def test_full_collaboration_cycle(self, two_nodes):
        node_a, node_b = two_nodes
        mur_a = node_a.container.mur_id
        mur_b = node_b.container.mur_id
        async with httpx.AsyncClient(timeout=10.0) as client:

            async def rel_state(node: RunningNode, peer: str) -> str | None:
                response = await client.get(
                    f"{node.base_url}/api/social/relationships", headers=node.headers
                )
                for relationship in response.json()["relationships"]:
                    if relationship["peer_mur_id"] == peer:
                        return relationship["state"]
                return None

            # 1) A crea invitación firmada
            response = await client.post(
                f"{node_a.base_url}/api/social/invitations",
                headers=node_a.headers,
                json={
                    "endpoint": f"ws://127.0.0.1:{node_a.port}/ws/node",
                    "expires_in_hours": 1,
                },
            )
            assert response.status_code == 200
            code = response.json()["code"]

            # 2) B usa la invitación -> CONNECTION_REQUEST a A
            response = await client.post(
                f"{node_b.base_url}/api/social/connections/join",
                headers=node_b.headers,
                json={"code": code},
            )
            assert response.status_code == 200
            assert response.json()["peer"] == mur_a

            # A queda PENDIENTE (sin auto-aceptación por defecto)
            async def a_pending() -> bool:
                return await rel_state(node_a, mur_b) == "PENDING"

            assert await _wait_for(a_pending)

            # 3) A acepta manualmente -> ambas CONNECTED
            response = await client.post(
                f"{node_a.base_url}/api/social/connections/{mur_b}/accept",
                headers=node_a.headers,
            )
            assert response.status_code == 200

            async def a_connected() -> bool:
                return await rel_state(node_a, mur_b) == "CONNECTED"

            async def b_connected() -> bool:
                return await rel_state(node_b, mur_a) == "CONNECTED"

            assert await _wait_for(a_connected)
            assert await _wait_for(b_connected)

            # 4) Mensajería B -> A con confirmación de entrega
            response = await client.post(
                f"{node_b.base_url}/api/messages",
                headers=node_b.headers,
                json={"to": mur_a, "text": "hola desde MUR-02"},
            )
            assert response.status_code == 200
            assert response.json()["status"] == "delivered"

            async def message_arrived() -> bool:
                response = await client.get(
                    f"{node_a.base_url}/api/messages",
                    headers=node_a.headers,
                    params={"peer": mur_b},
                )
                return any(
                    m["text"] == "hola desde MUR-02" for m in response.json()["messages"]
                )

            assert await _wait_for(message_arrived)

            # 5) B activa auto-aceptación de colaboración (política explícita)
            response = await client.put(
                f"{node_b.base_url}/api/governance/policy",
                headers=node_b.headers,
                json={"changes": {"auto_accept_collabs": True}},
            )
            assert response.status_code == 200

            # 6) A delega a B una tarea de traducción (capacidad sólo de B)
            response = await client.post(
                f"{node_a.base_url}/api/tasks",
                headers=node_a.headers,
                json={
                    "title": "Traducir mensaje",
                    "instruction": "traduce al inglés: hola mundo",
                    "capability_hint": "translation",
                    "assigned_mur_id": mur_b,
                    "budget_units": 2,
                },
            )
            assert response.status_code == 200
            task_id = response.json()["id"]

            async def task_status_a() -> str:
                response = await client.get(
                    f"{node_a.base_url}/api/tasks/{task_id}", headers=node_a.headers
                )
                return response.json()["status"]

            async def a_task_completed() -> bool:
                return await task_status_a() == "COMPLETED"

            assert await _wait_for(
                a_task_completed, timeout=25
            ), "la tarea delegada no se completó en A"
            task_a = (
                await client.get(f"{node_a.base_url}/api/tasks/{task_id}", headers=node_a.headers)
            ).json()
            assert task_a["evidence"]["provider"] == "sim-local"
            assert task_a["evidence"]["response_hash"]
            assert task_a["evidence"]["prompt_hash"]

            # B: ejecutó la tarea con su propio motor (owner = A)
            async def task_b_state() -> dict | None:
                response = await client.get(
                    f"{node_b.base_url}/api/tasks", headers=node_b.headers
                )
                for task in response.json()["tasks"]:
                    if task["id"] == task_id:
                        return task
                return None

            async def b_task_completed() -> bool:
                task = await task_b_state()
                return bool(task) and task.get("status") == "COMPLETED"

            assert await _wait_for(b_task_completed, timeout=10)
            task_b = await task_b_state()
            assert task_b["owner_mur_id"] == mur_a
            assert task_b["assigned_mur_id"] == mur_b
            assert task_b["delegation_depth"] == 1

            # La colaboración quedó registrada en ambos nodos
            collabs_a = (
                await client.get(f"{node_a.base_url}/api/collabs", headers=node_a.headers)
            ).json()["collabs"]
            assert collabs_a and collabs_a[0]["local_role"] == "coordinator"

            # 7) A bloquea a B: el tráfico entrante se descarta con incidente
            response = await client.post(
                f"{node_a.base_url}/api/social/connections/{mur_b}/block",
                headers=node_a.headers,
            )
            assert response.status_code == 200
            response = await client.post(
                f"{node_b.base_url}/api/messages",
                headers=node_b.headers,
                json={"to": mur_a, "text": "¿sigues ahí?"},
            )
            # B puede intentar enviar, pero A lo descarta: se registra el incidente
            async def blocked_incident() -> bool:
                response = await client.get(
                    f"{node_a.base_url}/api/system/incidents", headers=node_a.headers
                )
                return any(
                    (i.get("detail") or {}).get("stage") == "message_from_blocked_peer"
                    for i in response.json()["incidents"]
                )

            assert await _wait_for(blocked_incident, timeout=15)
            # y la relación queda bloqueada en A
            async def a_blocked() -> bool:
                return await rel_state(node_a, mur_b) == "BLOCKED"

            assert await _wait_for(a_blocked)

    async def test_identity_persistence_across_restart(self, two_nodes, tmp_path):
        node_a, _node_b = two_nodes
        mur_id = node_a.container.mur_id
        ed_pub = node_a.container.identity.ed25519_public_b64
        # detener y reiniciar el nodo A con el mismo data_dir
        node_a.stop()
        restarted = RunningNode("MUR-01", tmp_path / "node-a", capabilities=["summarization"])
        restarted.start()
        try:
            assert restarted.container.mur_id == mur_id
            assert restarted.container.identity.ed25519_public_b64 == ed_pub
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{restarted.base_url}/api/system/health",
                    headers=restarted.headers,
                )
                assert response.status_code == 200
                assert response.json()["mur_id"] == mur_id
        finally:
            restarted.stop()

    async def test_reconnects_after_peer_restart_same_endpoint(self, two_nodes):
        """Recuperación de conexión: B cae y vuelve en el mismo endpoint/datos.

        A (lado que queda vivo) detecta la caída, la reconexión automática
        rehace el handshake criptográfico con el B reiniciado y la mensajería
        vuelve a funcionar sin intervención manual.
        """
        node_a, node_b = two_nodes
        mur_a = node_a.container.mur_id
        mur_b = node_b.container.mur_id
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.put(
                f"{node_a.base_url}/api/governance/policy",
                headers=node_a.headers,
                json={"changes": {"auto_accept_connections": True}},
            )
            assert response.status_code == 200
            response = await client.post(
                f"{node_a.base_url}/api/social/invitations",
                headers=node_a.headers,
                json={
                    "endpoint": f"ws://127.0.0.1:{node_a.port}/ws/node",
                    "expires_in_hours": 1,
                },
            )
            assert response.status_code == 200
            code = response.json()["code"]
            response = await client.post(
                f"{node_b.base_url}/api/social/connections/join",
                headers=node_b.headers,
                json={"code": code},
            )
            assert response.status_code == 200

            async def state_of(node: RunningNode, peer: str) -> str | None:
                response = await client.get(
                    f"{node.base_url}/api/social/relationships", headers=node.headers
                )
                for rel in response.json()["relationships"]:
                    if rel["peer_mur_id"] == peer:
                        return rel["state"]
                return None

            async def a_connected() -> bool:
                return await state_of(node_a, mur_b) == "CONNECTED"

            async def b_connected() -> bool:
                return await state_of(node_b, mur_a) == "CONNECTED"

            assert await _wait_for(a_connected)
            assert await _wait_for(b_connected)

        # Caída de B (mismo puerto y data_dir para el reinicio)
        b_port = node_b.port
        b_data_dir = node_b.config.data_dir
        node_b.stop()
        time.sleep(1.0)

        restarted_b = RunningNode(
            "MUR-02", b_data_dir, capabilities=["translation"], port=b_port
        )
        restarted_b.start()
        try:
            def reconnected() -> bool:
                return any(
                    c["peer_mur_id"] == mur_b and c["state"] == "established"
                    for c in node_a.container.transport.connections_status()
                )

            assert await _wait_for(reconnected, timeout=30), (
                "A no reconectó con B tras el reinicio"
            )

            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{restarted_b.base_url}/api/messages",
                    headers=restarted_b.headers,
                    json={"to": mur_a, "text": "de vuelta tras reinicio"},
                )
                assert response.status_code == 200
                assert response.json()["status"] == "delivered"

                async def message_arrived() -> bool:
                    response = await client.get(
                        f"{node_a.base_url}/api/messages",
                        headers=node_a.headers,
                        params={"peer": mur_b},
                    )
                    return any(
                        m["text"] == "de vuelta tras reinicio"
                        for m in response.json()["messages"]
                    )

                assert await _wait_for(message_arrived, timeout=15)
        finally:
            restarted_b.stop()