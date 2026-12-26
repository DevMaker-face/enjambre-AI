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

    def test_test_provider_tries_configured_models_in_order(self, node, monkeypatch):
        """Si el primer modelo configurado no existe, la prueba intenta el
        siguiente en vez de quedarse con un modelo no disponible."""
        from mur_providers.adapters import CompletionResponse

        client, container = node
        client.post(
            "/api/providers",
            json={
                "name": "multi",
                "type": "openai",
                "base_url": "http://127.0.0.1:9/v1",
                "api_key": "clavedefalso",
                "models": [{"id": "modelo-inexistente"}, {"id": "modelo-bueno"}],
            },
        )

        class _FakeAdapter:
            name = "multi"

            def __init__(self):
                self.calls = []

            async def complete(self, req):
                self.calls.append(req.model)
                if req.model == "modelo-inexistente":
                    return CompletionResponse(
                        ok=False,
                        error="HTTP 404: The model does not exist",
                        error_kind="invalid",
                        provider=self.name,
                        model=req.model,
                    )
                return CompletionResponse(ok=True, text="listo", provider=self.name, model=req.model)

            async def close(self):
                pass

        fake = _FakeAdapter()
        monkeypatch.setattr(
            container.provider_registry, "build_adapters_for", lambda name: fake
        )
        response = client.post("/api/providers/multi/test")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert data["model"] == "modelo-bueno"
        assert data["models_tried"] == ["modelo-inexistente", "modelo-bueno"]
        assert fake.calls == ["modelo-inexistente", "modelo-bueno"]

    def test_test_provider_specific_model_only(self, node, monkeypatch):
        from mur_providers.adapters import CompletionResponse

        client, container = node
        client.post(
            "/api/providers",
            json={
                "name": "multi2",
                "type": "openai",
                "base_url": "http://127.0.0.1:9/v1",
                "api_key": "clavedefalso",
                "models": [{"id": "a"}, {"id": "b"}],
            },
        )

        class _FakeAdapter:
            name = "multi2"

            def __init__(self):
                self.calls = []

            async def complete(self, req):
                self.calls.append(req.model)
                return CompletionResponse(
                    ok=False,
                    error="HTTP 404: The model does not exist",
                    error_kind="invalid",
                    provider=self.name,
                    model=req.model,
                )

            async def close(self):
                pass

        fake = _FakeAdapter()
        monkeypatch.setattr(
            container.provider_registry, "build_adapters_for", lambda name: fake
        )
        response = client.post("/api/providers/multi2/test", json={"model": "b"})
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is False
        assert fake.calls == ["b"]  # sólo el modelo pedido, sin recorrer la lista

    def test_test_provider_discovers_models_when_none_configured(self, node, monkeypatch):
        """Sin modelos configurados, la prueba descubre los reales del
        proveedor en vez de caer en el valor por defecto del adaptador."""
        from mur_providers.adapters import CompletionResponse

        client, container = node
        client.post(
            "/api/providers",
            json={
                "name": "sindesc",
                "type": "openai",
                "base_url": "http://127.0.0.1:9/v1",
                "api_key": "clavedefalso",
            },
        )

        class _FakeAdapter:
            name = "sindesc"

            def __init__(self):
                self.calls = []

            async def discover_models(self):
                return [{"id": "real-1"}, {"id": "real-2"}]

            async def complete(self, req):
                self.calls.append(req.model)
                if req.model == "real-1":
                    return CompletionResponse(
                        ok=False,
                        error="HTTP 404: The model does not exist",
                        error_kind="invalid",
                        provider=self.name,
                        model=req.model,
                    )
                return CompletionResponse(ok=True, text="listo", provider=self.name, model=req.model)

            async def close(self):
                pass

        fake = _FakeAdapter()
        monkeypatch.setattr(
            container.provider_registry, "build_adapters_for", lambda name: fake
        )
        response = client.post("/api/providers/sindesc/test")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert data["model"] == "real-2"
        assert data["models_tried"] == ["real-1", "real-2"]
        assert "descubiertos" in data.get("note", "")

    def test_test_provider_stops_on_auth_error(self, node, monkeypatch):
        """Un fallo de autenticación no se reintenta con otros modelos."""
        from mur_providers.adapters import CompletionResponse

        client, container = node
        client.post(
            "/api/providers",
            json={
                "name": "multi3",
                "type": "openai",
                "base_url": "http://127.0.0.1:9/v1",
                "api_key": "clavedefalso",
                "models": [{"id": "a"}, {"id": "b"}],
            },
        )

        class _FakeAdapter:
            name = "multi3"

            def __init__(self):
                self.calls = []

            async def complete(self, req):
                self.calls.append(req.model)
                return CompletionResponse(
                    ok=False,
                    error="autenticación rechazada",
                    error_kind="auth",
                    provider=self.name,
                    model=req.model,
                )

            async def close(self):
                pass

        fake = _FakeAdapter()
        monkeypatch.setattr(
            container.provider_registry, "build_adapters_for", lambda name: fake
        )
        response = client.post("/api/providers/multi3/test")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is False
        assert data["models_tried"] == ["a"]  # se detiene en el primer fallo de auth
        assert fake.calls == ["a"]


class TestTable:
    def test_create_and_list_match(self, node):
        client, container = node
        mur_id = container.identity.mur_id
        # Crear coincidencia en tablón
        response = client.post("/api/knowledge/match", json={
            "post_id": "post-1",
            "matcher_mur_id": mur_id,
            "matched_mur_id": "mur_autor",
            "score": 85,
            "reason": "Tienes capacidades de logística",
        })
        assert response.status_code == 200
        data = response.json()
        assert data["post_id"] == "post-1"
        assert data["matcher_mur_id"] == mur_id

        # Listar coincidencias
        response = client.get("/api/knowledge/matches")
        assert response.status_code == 200
        matches = response.json()["matches"]
        assert len(matches) == 1
        assert matches[0]["post_id"] == "post-1"
        assert matches[0]["matcher_mur_id"] == mur_id

        # Listar coincidencias filtradas por post_id
        response = client.get("/api/knowledge/matches", params={"post_id": "post-1"})
        assert response.status_code == 200
        matches = response.json()["matches"]
        assert len(matches) == 1
        assert matches[0]["post_id"] == "post-1"

        # Listar coincidencias filtradas por post_id inexistente
        response = client.get("/api/knowledge/matches", params={"post_id": "post-999"})
        assert response.status_code == 200
        matches = response.json()["matches"]
        assert len(matches) == 0


class TestNotifications:
    def test_create_and_list_notifications(self, node):
        client, _container = node
        # Crear notificación
        response = client.post("/api/notifications", json={
            "category": "help_request",
            "title": "Necesito ayuda con mudanza",
            "body": "Alguien puede ayudarme a mudarme este sábado",
            "source_mur_id": "mur_vecino",
            "source_type": "social",
            "source_id": "contact_123",
            "priority": "high",
            "audible": True,
        })
        assert response.status_code == 200
        data = response.json()
        assert data["category"] == "help_request"
        assert data["title"] == "Necesito ayuda con mudanza"
        assert data["state"] == "NEW"
        assert data["audible"] is True

        # Listar notificaciones
        response = client.get("/api/notifications")
        assert response.status_code == 200
        notifications = response.json()["notifications"]
        assert len(notifications) == 1
        assert notifications[0]["notification_id"] == data["notification_id"]

    def test_count_unread(self, node):
        client, _container = node
        assert client.get("/api/notifications/unread/count").json()["count"] == 0

        client.post("/api/notifications", json={
            "category": "contact_request",
            "title": "Solicitud de contacto",
            "body": "Alguien quiere agregarte",
            "priority": "normal",
        })
        client.post("/api/notifications", json={
            "category": "emergency",
            "title": "Emergencia",
            "body": "Se necesita ayuda urgente",
            "priority": "critical",
            "audible": True,
        })
        assert client.get("/api/notifications/unread/count").json()["count"] == 2

    def test_mark_read_and_dismiss(self, node):
        client, _container = node
        # Crear notificación
        response = client.post("/api/notifications", json={
            "category": "direct_message",
            "title": "Mensaje directo",
            "body": "Hola, ¿cómo estás?",
            "priority": "normal",
        })
        assert response.status_code == 200
        notification_id = response.json()["notification_id"]

        # Marcar como leída
        response = client.post(f"/api/notifications/{notification_id}/read")
        assert response.status_code == 200
        assert response.json()["state"] == "READ"
        assert response.json()["read_at"] is not None

        # Contar no leídas disminuyó
        assert client.get("/api/notifications/unread/count").json()["count"] == 0

        # Descartar
        response = client.post(f"/api/notifications/{notification_id}/dismiss")
        assert response.status_code == 200
        assert response.json()["state"] == "DISMISSED"

    def test_silence_notification(self, node):
        client, _container = node
        # Crear notificación audible
        response = client.post("/api/notifications", json={
            "category": "emergency",
            "title": "Emergencia audible",
            "body": "Esta es una emergencia",
            "priority": "critical",
            "audible": True,
        })
        assert response.status_code == 200
        notification_id = response.json()["notification_id"]
        assert response.json()["audible"] is True

        # Silenciar
        response = client.post(f"/api/notifications/{notification_id}/silence")
        assert response.status_code == 200
        assert response.json()["state"] == "SILENCED"

    def test_archive_notification(self, node):
        client, _container = node
        response = client.post("/api/notifications", json={
            "category": "trade_opportunity",
            "title": "Oportunidad de compraventa",
            "body": "Vendo bicicleta",
            "priority": "low",
        })
        notification_id = response.json()["notification_id"]

        # Archivar
        response = client.post(f"/api/notifications/{notification_id}/archive")
        assert response.status_code == 200
        assert response.json()["state"] == "ARCHIVED"

    def test_dismiss_selective(self, node):
        client, _container = node
        # Crear múltiples notificaciones
        n1 = client.post("/api/notifications", json={
            "category": "contact_request",
            "title": "Contacto 1",
            "body": "",
        }).json()["notification_id"]
        n2 = client.post("/api/notifications", json={
            "category": "contact_request",
            "title": "Contacto 2",
            "body": "",
        }).json()["notification_id"]
        n3 = client.post("/api/notifications", json={
            "category": "emergency",
            "title": "Emergencia",
            "body": "",
            "priority": "critical",
        }).json()["notification_id"]

        # Descartar selectivamente dos de tres
        response = client.post("/api/notifications/dismiss/selective", json=[n1, n3])
        assert response.status_code == 200
        dismissed = response.json()["dismissed"]
        assert len(dismissed) == 2

        # Quedó una no leída
        assert client.get("/api/notifications/unread/count").json()["count"] == 1

    def test_dismiss_all(self, node):
        client, _container = node
        client.post("/api/notifications", json={
            "category": "contact_request",
            "title": "A",
            "body": "",
        })
        client.post("/api/notifications", json={
            "category": "contact_request",
            "title": "B",
            "body": "",
        })

        response = client.post("/api/notifications/dismiss/all")
        assert response.status_code == 200
        assert len(response.json()["dismissed"]) == 2
        assert client.get("/api/notifications/unread/count").json()["count"] == 0

    def test_expire_notifications(self, node):
        client, _container = node
        # Crear notificación con expiración en el pasado
        from datetime import datetime, timedelta
        past = (datetime.utcnow() - timedelta(hours=1)).isoformat()
        response = client.post("/api/notifications", json={
            "category": "contact_request",
            "title": "Caducada",
            "body": "",
            "expires_in_hours": -1,
        })
        assert response.status_code == 200

        # Expirar notificaciones
        response = client.post("/api/notifications/expire")
        assert response.status_code == 200
        assert response.json()["expired"] >= 1

        # Ya no aparece como no leída
        assert client.get("/api/notifications/unread/count").json()["count"] == 0

    def test_preferences(self, node):
        client, _container = node
        # Obtener preferencias
        response = client.get("/api/notifications/preferences")
        assert response.status_code == 200
        prefs = response.json()["preferences"]
        assert "voice_enabled" in prefs

        # Cambiar preferencia
        response = client.post("/api/notifications/preferences", json={
            "key": "voice_enabled",
            "value": "false",
        })
        assert response.status_code == 200
        assert response.json()["key"] == "voice_enabled"
        assert response.json()["value"] == "false"

        # Verificar que se guardó
        response = client.get("/api/notifications/preferences")
        assert response.status_code == 200
        assert response.json()["preferences"]["voice_enabled"] == "false"