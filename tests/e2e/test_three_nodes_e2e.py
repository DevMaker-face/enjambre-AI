"""E2E: tres instancias MUR independientes con ciclo completo de colaboración.

Demuestra los criterios de aceptación de la sección 22 sobre procesos
separados (bases de datos, identidades y puertos independientes):

existir → descubrirse (invitación) → autenticarse → relacionarse →
comunicarse → negociar → colaborar → resolver → compartir conocimiento →
reutilizar experiencias, con bloqueo, presupuestos y recuperación tras
reinicios.

Los modelos empleados son el simulador determinista (``sim-local``),
identificado como tal; la validación con proveedores reales es opt-in
(víase tests de integración con claves API).
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NodeProc:
    """Un proceso nodo MUR independiente (subprocess)."""

    def __init__(self, name: str, base_dir: Path, capabilities: list[str]) -> None:
        self.name = name
        self.data_dir = base_dir / name.lower()
        self.port = _free_port()
        self.capabilities = capabilities
        self.log_path = base_dir / f"{name.lower()}.log"
        self.proc: subprocess.Popen | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def token(self) -> str:
        return (self.data_dir / "api_token").read_text(encoding="utf-8").strip()

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def start(self) -> None:
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["MUR_MDNS_ENABLED"] = "false"
        log_handle = self.log_path.open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [
                sys.executable, "-m", "mur_node",
                "--data-dir", str(self.data_dir),
                "--host", "127.0.0.1",
                "--port", str(self.port),
                "--name", self.name,
                "--capabilities", ",".join(self.capabilities),
                "--no-mdns",
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"el nodo {self.name} terminó inesperadamente; ver {self.log_path}"
                )
            try:
                response = httpx.get(f"{self.base_url}/api/system/health", timeout=1.0)
                if response.status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(0.25)
        raise RuntimeError(f"el nodo {self.name} no arrancó a tiempo")

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _wait_for(predicate, timeout=60.0, interval=0.3) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


@pytest.fixture(scope="module")
def three_nodes(tmp_path_factory):
    base_dir = tmp_path_factory.mktemp("nodes")
    node_a = NodeProc("MUR-01", base_dir, ["summarization"])
    node_b = NodeProc("MUR-02", base_dir, ["translation"])
    node_c = NodeProc("MUR-03", base_dir, ["review"])
    nodes = [node_a, node_b, node_c]
    for node in nodes:
        node.start()
    try:
        yield node_a, node_b, node_c
    finally:
        for node in nodes:
            node.stop()


class TestThreeNodesE2E:
    def test_full_cycle(self, three_nodes):
        a, b, c = three_nodes
        with httpx.Client(timeout=10.0) as client:
            mur_a = client.get(f"{a.base_url}/api/system/health").json()["mur_id"]
            mur_b = client.get(f"{b.base_url}/api/system/health").json()["mur_id"]
            mur_c = client.get(f"{c.base_url}/api/system/health").json()["mur_id"]
            assert len({mur_a, mur_b, mur_c}) == 3  # identidades independientes

            # --- políticas explícitas para la demo -------------------------
            assert client.put(
                f"{a.base_url}/api/governance/policy",
                headers=a.headers,
                json={"changes": {"auto_accept_connections": True}},
            ).status_code == 200
            for node in (b, c):
                assert client.put(
                    f"{node.base_url}/api/governance/policy",
                    headers=node.headers,
                    json={"changes": {"auto_accept_collabs": True}},
                ).status_code == 200

            # --- descubrimiento por invitación + relaciones -----------------
            response = client.post(
                f"{a.base_url}/api/social/invitations",
                headers=a.headers,
                json={
                    "endpoint": f"ws://127.0.0.1:{a.port}/ws/node",
                    "expires_in_hours": 1,
                    "max_uses": 2,
                },
            )
            assert response.status_code == 200
            code = response.json()["code"]

            for node, mur in ((b, mur_b), (c, mur_c)):
                response = client.post(
                    f"{node.base_url}/api/social/connections/join",
                    headers=node.headers,
                    json={"code": code},
                )
                assert response.status_code == 200
                assert response.json()["peer"] == mur_a

            def contacts(node) -> dict:
                response = client.get(
                    f"{node.base_url}/api/social/contacts", headers=node.headers
                )
                return {r["peer_mur_id"]: r for r in response.json()["contacts"]}

            assert _wait_for(
                lambda: mur_a in contacts(b) and contacts(b)[mur_a]["state"] == "CONNECTED"
            )
            assert _wait_for(
                lambda: mur_a in contacts(c) and contacts(c)[mur_a]["state"] == "CONNECTED"
            )
            # A conoce capacidades anunciadas por B y C
            a_contacts = contacts(a)
            assert "translation" in a_contacts[mur_b]["capabilities"]
            assert "review" in a_contacts[mur_c]["capabilities"]

            # --- mensajería estructurada B -> A -----------------------------
            response = client.post(
                f"{b.base_url}/api/messages",
                headers=b.headers,
                json={"to": mur_a, "text": "coordinando demo de tres nodos"},
            )
            assert response.status_code == 200

            # --- objetivo distribuido: 1 subtarea local + 2 delegadas -------
            response = client.post(
                f"{a.base_url}/api/goals",
                headers=a.headers,
                json={
                    "text": "Producir el informe verificado",
                    "subtasks": [
                        {
                            "title": "Resumen local",
                            "instruction": "ECHO: RESUMEN-OK",
                            "capability_hint": "summarization",
                        }
                    ],
                },
            )
            assert response.status_code == 200
            goal_id = response.json()["goal"]["id"]

            response = client.post(
                f"{a.base_url}/api/tasks",
                headers=a.headers,
                json={
                    "title": "Traducción delegada",
                    "instruction": "ECHO: TRADUCCION-OK",
                    "goal_id": goal_id,
                    "capability_hint": "translation",
                    "assigned_mur_id": mur_b,
                    "budget_units": 2,
                },
            )
            assert response.status_code == 200
            task_translation = response.json()["id"]

            response = client.post(
                f"{a.base_url}/api/tasks",
                headers=a.headers,
                json={
                    "title": "Revisión delegada",
                    "instruction": "ECHO: REVISION-OK",
                    "goal_id": goal_id,
                    "capability_hint": "review",
                    "assigned_mur_id": mur_c,
                    "budget_units": 2,
                },
            )
            assert response.status_code == 200
            task_review = response.json()["id"]

            # El objetivo se completa cuando las tres tareas (local + 2
            # delegadas y verificadas) alcanzan estado terminal.
            def goal_state() -> dict:
                response = client.get(f"{a.base_url}/api/goals/{goal_id}", headers=a.headers)
                return response.json()

            assert _wait_for(
                lambda: goal_state()["goal"]["status"] == "COMPLETED", timeout=60
            ), "el objetivo distribuido no se completó"
            final_goal = goal_state()["goal"]
            integrated = final_goal["result"]["integrated"]
            # la integración incluye las salidas de los tres MURs
            assert "RESUMEN-OK" in integrated
            assert "TRADUCCION-OK" in integrated
            assert "REVISION-OK" in integrated
            assert len(final_goal["result"]["subtasks"]) == 3

            # A verificó la entrega delegada: evidencia real y verificada
            response = client.get(f"{a.base_url}/api/tasks/{task_translation}", headers=a.headers)
            translation_in_a = response.json()
            assert translation_in_a["status"] == "COMPLETED"
            assert translation_in_a["evidence"]["provider"] == "sim-local"
            assert translation_in_a["evidence"]["response_hash"]
            assert "TRADUCCION-OK" in translation_in_a["result"]["output"]

            response = client.get(f"{a.base_url}/api/tasks/{task_review}", headers=a.headers)
            review_in_a = response.json()
            assert review_in_a["status"] == "COMPLETED"
            assert "REVISION-OK" in review_in_a["result"]["output"]

            # B y C ejecutaron con sus propios motores (owner = A)
            def task_on(node, task_id) -> dict:
                response = client.get(f"{node.base_url}/api/tasks/{task_id}", headers=node.headers)
                assert response.status_code == 200
                return response.json()

            task_b = task_on(b, task_translation)
            assert task_b["status"] == "COMPLETED"
            assert task_b["owner_mur_id"] == mur_a
            assert task_b["assigned_mur_id"] == mur_b
            assert task_b["delegation_depth"] == 1
            assert task_b["evidence"]["kind"] == "model_response"

            task_c = task_on(c, task_review)
            assert task_c["status"] == "COMPLETED"
            assert task_c["owner_mur_id"] == mur_a

            # --- conocimiento compartido con procedencia --------------------
            response = client.post(
                f"{a.base_url}/api/knowledge",
                headers=a.headers,
                json={
                    "title": "Procedimiento de verificación",
                    "body": "Verificar evidencia con hashes prompt/response.",
                    "tags": ["verification"],
                    "permissions": ["use", "share"],
                },
            )
            assert response.status_code == 200
            knowledge_id = response.json()["id"]
            response = client.post(
                f"{a.base_url}/api/knowledge/{knowledge_id}/share",
                headers=a.headers,
                json={"peer_mur_id": mur_b},
            )
            assert response.status_code == 200
            assert _wait_for(
                lambda: any(
                    item["id"] == knowledge_id and item["source"] == "received"
                    for item in client.get(f"{b.base_url}/api/knowledge", headers=b.headers).json()["knowledge"]
                ),
                timeout=20,
            )
            received = next(
                item
                for item in client.get(f"{b.base_url}/api/knowledge", headers=b.headers).json()["knowledge"]
                if item["id"] == knowledge_id
            )
            assert received["author_mur_id"] == mur_a
            assert mur_a in received["provenance"]["chain"]

            # --- bloqueo: prevalece sobre la mensajería ---------------------
            response = client.post(
                f"{a.base_url}/api/social/connections/{mur_c}/block",
                headers=a.headers,
            )
            assert response.status_code == 200
            client.post(
                f"{c.base_url}/api/messages",
                headers=c.headers,
                json={"to": mur_a, "text": "¿alguien ve esto?"},
            )
            assert _wait_for(
                lambda: any(
                    (i.get("detail") or {}).get("stage") == "message_from_blocked_peer"
                    for i in client.get(f"{a.base_url}/api/system/incidents", headers=a.headers).json()["incidents"]
                ),
                timeout=20,
            )

            # --- presupuestos: consumo registrado ---------------------------
            for node in (a, b, c):
                usage = client.get(
                    f"{node.base_url}/api/providers/usage", headers=node.headers
                ).json()["usage"]
                assert any(record["ok"] for record in usage), f"sin consumo en {node.name}"

    def test_recovery_after_restart(self, three_nodes, tmp_path_factory):
        a, b, _c = three_nodes
        with httpx.Client(timeout=10.0) as client:
            mur_b_before = client.get(f"{b.base_url}/api/system/health").json()["mur_id"]
            mur_a = client.get(f"{a.base_url}/api/system/health").json()["mur_id"]
            tasks_before = client.get(f"{b.base_url}/api/tasks", headers=b.headers).json()["tasks"]
            completed_before = [t["id"] for t in tasks_before if t["status"] == "COMPLETED"]

        # reinicio del nodo B con el mismo data_dir
        b.stop()
        time.sleep(1.0)
        b.port = _free_port()
        b.start()

        with httpx.Client(timeout=10.0) as client:
            assert _wait_for(
                lambda: client.get(f"{b.base_url}/api/system/health").status_code == 200,
                timeout=45,
            )
            health = client.get(f"{b.base_url}/api/system/health").json()
            assert health["mur_id"] == mur_b_before  # identidad persistente
            # las tareas completadas siguen completadas (sin duplicación)
            tasks_after = client.get(f"{b.base_url}/api/tasks", headers=b.headers).json()["tasks"]
            completed_after = {t["id"] for t in tasks_after if t["status"] == "COMPLETED"}
            assert set(completed_before) <= completed_after
            # la relación con A sobrevive al reinicio
            contacts = client.get(
                f"{b.base_url}/api/social/contacts", headers=b.headers
            ).json()["contacts"]
            assert any(r["peer_mur_id"] == mur_a and r["state"] == "CONNECTED" for r in contacts)