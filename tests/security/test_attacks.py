"""Pruebas de seguridad: suplantación, secretos, acceso no autorizado y abusos.

Cubren los requisitos de la sección 20: suplantación, acceso no
autorizado, exposición de secretos e integridad de invitaciones.
"""

from __future__ import annotations

import base64
import json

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
        port=8299,
        mdns_enabled=False,
        name="Security",
        capabilities=["summarization"],
    )
    container = NodeContainer(config)
    app = create_app(container)
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {container.api_token}"
        yield client, container


class TestAccessControl:
    def test_no_token_rejected(self, node):
        client, _ = node
        client.headers.pop("Authorization", None)
        for path in ("/api/identity", "/api/social/relationships", "/api/goals", "/api/memory"):
            assert client.get(path).status_code == 401, path

    def test_wrong_token_rejected(self, node):
        client, _ = node
        client.headers["Authorization"] = "Bearer token-incorrecto"
        assert client.get("/api/identity").status_code == 401

    def test_health_public_but_minimal(self, node):
        client, _ = node
        client.headers.pop("Authorization", None)
        response = client.get("/api/system/health")
        assert response.status_code == 200
        body = response.json()
        # la salud no expone claves ni tokens
        assert "public_key" not in json.dumps(body)
        assert "token" not in json.dumps(body).lower()

    def test_unknown_resource_404(self, node):
        client, _ = node
        assert client.get("/api/tasks/no-existe").status_code == 404
        assert client.get("/api/knowledge/no-existe").status_code == 404
        # método no permitido en ruta existente: 405 (no filtra información)
        assert client.get("/api/memory/no-existe").status_code == 405


class TestInvitations:
    def test_tampered_invitation_rejected(self, node):
        client, container = node
        response = client.post(
            "/api/social/invitations",
            json={"endpoint": "ws://127.0.0.1:9/ws/node"},
        )
        code = response.json()["code"]
        payload_part, sig_part = code.split(".", 1)
        payload = json.loads(base64.urlsafe_b64decode(payload_part + "=" * (-len(payload_part) % 4)))
        payload["mur_id"] = "mur_impostor"
        tampered_part = base64.urlsafe_b64encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        response = client.post(
            "/api/social/connections/join", json={"code": f"{tampered_part}.{sig_part}"}
        )
        assert response.status_code == 400
        assert "inválid" in response.json()["detail"].lower() or "firma" in response.json()["detail"].lower()

    def test_expired_invitation_rejected(self, node):
        client, _ = node
        response = client.post(
            "/api/social/invitations",
            json={"endpoint": "ws://x/ws", "expires_in_hours": -1},
        )
        code = response.json()["code"]
        response = client.post("/api/social/connections/join", json={"code": code})
        assert response.status_code == 400
        assert "caducada" in response.json()["detail"].lower()

    def test_garbage_invitation_rejected(self, node):
        client, _ = node
        for bad in ["", "sin-puntos", "aaa.bbb", "!!!!.!!!!"]:
            response = client.post("/api/social/connections/join", json={"code": bad})
            assert response.status_code == 400, bad


class TestSecrets:
    def test_api_key_masked_and_not_logged(self, node):
        client, container = node
        secret = "sk-TEST-SECRETO-NO-DEBE-FILTRAR-123"
        response = client.post(
            "/api/providers",
            json={
                "name": "openai-test",
                "type": "openai",
                "base_url": "https://api.openai.com/v1",
                "api_key": secret,
                "models": [{"id": "gpt-4o-mini", "tags": ["general"]}],
            },
        )
        assert response.status_code == 200
        # la respuesta y el estado del proveedor no contienen el secreto
        assert secret not in response.text
        status_text = json.dumps(client.get("/api/providers").json())
        assert secret not in status_text
        assert "***" in status_text  # enmascarado presente
        # el secreto vive en el almacén local, no en la configuración
        assert container.secrets.get("provider.openai-test.key") == secret
        # ni en la base de datos
        db_dump = (container.config.data_dir / "mur.db").read_bytes()
        assert secret.encode() not in db_dump
        # forzamos actividad y comprobamos el log JSON
        client.get("/api/system/activity")
        client.post("/api/governance/check", json={"action": "run_tool", "context": {"tool": "echo"}})
        log_file = container.config.data_dir / "logs" / "mur.log"
        if log_file.exists():
            assert secret not in log_file.read_text(encoding="utf-8", errors="replace")

    def test_identity_export_is_encrypted(self, node):
        client, _ = node
        passphrase = "una-passphrase-muy-larga"
        response = client.post("/api/identity/export", json={"passphrase": passphrase})
        assert response.status_code == 200
        content = response.content
        assert passphrase.encode() not in content
        assert b"ed25519_seed" not in content  # claves privadas cifradas
        assert b"x25519_seed" not in content
        assert b"private" not in content
        # el archivo sigue siendo un MURKEY1 estructurado
        blob = json.loads(content.decode())
        assert blob["magic"] == "MURKEY1"
        assert blob["cipher"]["alg"] == "aes-256-gcm"

    def test_import_with_wrong_passphrase_rejected(self, node):
        client, _ = node
        response = client.post("/api/identity/export", json={"passphrase": "correcta-larga-1"})
        archive_b64 = base64.b64encode(response.content).decode()
        response = client.post(
            "/api/identity/import",
            json={"archive_b64": archive_b64, "passphrase": "incorrecta-larga-2"},
        )
        assert response.status_code == 400


class TestGovernanceEnforcement:
    def test_private_memory_never_shareable(self, node):
        client, _ = node
        response = client.post(
            "/api/governance/check",
            json={"action": "share_data", "context": {"privacy": "PRIVATE"}},
        )
        assert response.json()["allowed"] is False

    def test_private_knowledge_publish_denied(self, node):
        client, _ = node
        # la API de conocimiento publica siempre SHARED; la gobernanza
        # deniega explícitamente PRIVATE en el chequeo seco
        response = client.post(
            "/api/governance/check",
            json={"action": "publish_knowledge", "context": {"privacy": "PRIVATE", "permissions": ["use"]}},
        )
        assert response.json()["allowed"] is False

    def test_policy_hard_limits(self, node):
        client, _ = node
        response = client.put(
            "/api/governance/policy",
            json={"changes": {"max_delegation_depth": 99, "max_collab_participants": 50}},
        )
        policy = response.json()["policy"]
        assert policy["max_delegation_depth"] <= 2
        assert policy["max_collab_participants"] <= 3

    def test_unauthorized_tool_denied(self, node):
        client, _ = node
        response = client.post(
            "/api/governance/check",
            json={"action": "run_tool", "context": {"tool": "ejecutar_remoto"}},
        )
        assert response.json()["allowed"] is False

    def test_self_connection_denied(self, node):
        client, container = node
        response = client.post(
            "/api/social/discover", json={"mur_id": container.mur_id}
        )
        assert response.status_code == 409


class TestTaskIntegrity:
    def test_cannot_cancel_completed_task(self, node):
        client, _ = node
        response = client.post(
            "/api/tasks", json={"title": "T", "instruction": "ECHO: listo"}
        )
        task_id = response.json()["id"]
        import time

        for _ in range(100):
            status = client.get(f"/api/tasks/{task_id}").json()["status"]
            if status in ("COMPLETED", "FAILED"):
                break
            time.sleep(0.1)
        response = client.post(f"/api/tasks/{task_id}/cancel", json={"reason": "x"})
        assert response.status_code == 409

    def test_results_cannot_be_forged_via_api(self, node):
        client, _ = node
        # no existe endpoint para inyectar resultados: sólo submit/cancel
        response = client.put("/api/tasks/alguna", json={"status": "COMPLETED"})
        assert response.status_code in (404, 405)