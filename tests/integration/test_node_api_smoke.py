"""Smoke test de integración: nodo MUR completo vía API REST.

Valida el cableado del monolito modular: identidad (migraciones + claves),
API local con token, gobernanza, memoria, conocimiento, proveedores
(simulador determinista), objetivos con ejecución real del motor cognitivo
y sesiones de transporte.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from mur_node.app import create_app
from mur_node.config import NodeConfig
from mur_node.container import NodeContainer


@pytest.fixture
def node(tmp_path):
    config = NodeConfig(
        data_dir=tmp_path / "data",
        host="127.0.0.1",
        port=8199,
        mdns_enabled=False,
        name="Smoke",
        capabilities=["summarization"],
    )
    container = NodeContainer(config)
    app = create_app(container)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {container.api_token}"
        yield client, container


def _wait_for(predicate, timeout=15.0, interval=0.1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


class TestHealthAndAuth:
    def test_health_is_public(self, node):
        client, container = node
        response = client.get("/api/system/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["mur_id"] == container.mur_id

    def test_api_requires_token(self, node):
        client, _container = node
        client.headers.pop("Authorization", None)
        response = client.get("/api/identity")
        assert response.status_code == 401
        client.headers["Authorization"] = "Bearer incorrecto"
        assert client.get("/api/identity").status_code == 401


class TestIdentity:
    def test_identity_profile_and_update(self, node):
        client, container = node
        response = client.get("/api/identity")
        assert response.status_code == 200
        profile = response.json()["profile"]
        assert profile["name"] == "Smoke"
        assert "summarization" in profile["capabilities"]
        assert profile["protocol_version"] == "1.0"

        response = client.patch("/api/identity", json={"capabilities": ["summarization", "review"]})
        assert response.status_code == 200
        assert "review" in response.json()["profile"]["capabilities"]
        # persiste tras recargar
        assert "review" in container.identity_store.load().profile.capabilities

    def test_export_import_roundtrip_via_api(self, node, tmp_path):
        client, container = node
        response = client.post("/api/identity/export", json={"passphrase": "smoke-test-pass"})
        assert response.status_code == 200
        assert b"smoke-test-pass" not in response.content
        import base64

        archive_b64 = base64.b64encode(response.content).decode()
        response = client.post(
            "/api/identity/import",
            json={"archive_b64": archive_b64, "passphrase": "smoke-test-pass"},
        )
        assert response.status_code == 200
        assert response.json()["identity"]["mur_id"] == container.mur_id


class TestCognitiveFlow:
    def test_goal_executes_with_simulator(self, node):
        client, container = node
        response = client.post(
            "/api/goals",
            json={
                "text": "Probar el flujo cognitivo",
                "subtasks": [
                    {"title": "Subtarea 1", "instruction": "hacer algo 1"},
                    {"title": "Subtarea 2", "instruction": "hacer algo 2"},
                ],
            },
        )
        assert response.status_code == 200
        data = response.json()
        goal_id = data["goal"]["id"]
        assert len(data["tasks"]) == 2

        assert _wait_for(
            lambda: client.get(f"/api/goals/{goal_id}").json()["goal"]["status"] == "COMPLETED"
        ), "el objetivo no se completó a tiempo"
        final = client.get(f"/api/goals/{goal_id}").json()
        assert "Subtarea 1" in final["goal"]["result"]["integrated"]
        for task in final["tasks"]:
            assert task["status"] == "COMPLETED"
            assert task["evidence"]["kind"] == "model_response"
            assert task["evidence"]["provider"] == "sim-local"

    def test_manual_task_and_cancel(self, node):
        client, _container = node
        response = client.post(
            "/api/tasks",
            json={"title": "Tarea manual", "instruction": "eco: hola"},
        )
        assert response.status_code == 200
        task_id = response.json()["id"]
        # cancelar una tarea terminal debe fallar con 409
        assert _wait_for(
            lambda: client.get(f"/api/tasks/{task_id}").json()["status"] in ("COMPLETED", "FAILED")
        )
        response = client.post(f"/api/tasks/{task_id}/cancel", json={"reason": "x"})
        assert response.status_code == 409


class TestSocialAndMessaging:
    def test_invitation_lifecycle(self, node):
        client, _container = node
        response = client.post(
            "/api/social/invitations",
            json={"endpoint": "ws://127.0.0.1:9/ws/node", "expires_in_hours": 2},
        )
        assert response.status_code == 200
        data = response.json()
        code = data["code"]
        assert data["invitation"]["state"] == "ACTIVE"
        # el código es verificable localmente
        from mur_social import SocialService

        payload = SocialService.parse_invitation(code)
        assert payload["endpoint"] == "ws://127.0.0.1:9/ws/node"
        # revocación
        response = client.post(f"/api/social/invitations/{data['invitation']['invite_id']}/revoke")
        assert response.status_code == 200
        assert client.get("/api/social/invitations").json()["invitations"][0]["state"] == "REVOKED"


class TestGovernanceAndMemory:
    def test_policy_roundtrip(self, node):
        client, _container = node
        response = client.get("/api/governance/policy")
        assert response.json()["policy"]["auto_accept_connections"] is False
        response = client.put(
            "/api/governance/policy",
            json={"changes": {"auto_accept_connections": True, "daily_budget_units": 800}},
        )
        assert response.status_code == 200
        policy = response.json()["policy"]
        assert policy["auto_accept_connections"] is True
        assert policy["daily_budget_units"] == 800
        # sin límites duros: el operador puede configurar cualquier cantidad
        # de participantes
        response = client.put(
            "/api/governance/policy",
            json={"changes": {"max_collab_participants": 99}},
        )
        assert response.json()["policy"]["max_collab_participants"] == 99

    def test_governance_check_endpoint(self, node):
        client, _container = node
        response = client.post(
            "/api/governance/check",
            json={"action": "share_data", "context": {"privacy": "PRIVATE"}},
        )
        assert response.json()["allowed"] is False

    def test_memory_crud_and_search(self, node):
        client, _container = node
        response = client.post(
            "/api/memory",
            json={
                "category": "EPISODIC",
                "title": "Recuerdo de humo",
                "text": "chromium y widgets",
            },
        )
        assert response.status_code == 200
        memory_id = response.json()["id"]
        results = client.get("/api/memory/search", params={"q": "widgets"}).json()["results"]
        assert results and results[0]["title"] == "Recuerdo de humo"
        assert client.delete(f"/api/memory/{memory_id}").status_code == 200

    def test_knowledge_publish(self, node):
        client, _container = node
        response = client.post(
            "/api/knowledge",
            json={
                "title": "Procedimiento de prueba",
                "body": "Paso 1, paso 2.",
                "tags": ["test"],
                "permissions": ["use", "share"],
            },
        )
        assert response.status_code == 200
        assert response.json()["source"] == "created"


class TestProviders:
    def test_simulator_registered_and_testable(self, node):
        client, _container = node
        providers = client.get("/api/providers").json()["providers"]
        assert any(p["name"] == "sim-local" for p in providers)
        response = client.post("/api/providers/sim-local/test", json={"prompt": "ECHO: listo"})
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] and data["simulated"] and data["text"] == "listo"

    def test_unknown_provider_404(self, node):
        client, _container = node
        response = client.post("/api/providers/no-existe/test")
        assert response.status_code == 404