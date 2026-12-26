"""NodeContainer — monolito modular de un nodo MUR.

Cablea identidad, persistencia, servicios de dominio, transporte, motor
cognitivo, cooperación, conocimiento, proveedores y descubrimiento mDNS.
Un contenedor = una instancia independiente (data_dir propio).
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import secrets as pysecrets
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.config import restrict_file_permissions
from mur_kernel.db import Base, UnitOfWork, create_engine_for, run_migrations
from mur_kernel.errors import Conflict, MurError, SecurityError
from mur_kernel.events import EventBus
from mur_kernel.ids import fingerprint
from mur_cognition import (
    Evaluator,
    GoalInterpreter,
    GoalService,
    Planner,
    TaskEngine,
    ToolManager,
)
from mur_cooperation import CooperationService
from mur_discovery import DiscoveredPeer, MdnsAnnouncer, MdnsBrowser
from mur_governance import GovernanceService
from mur_identity import IdentityStore
from mur_knowledge import KnowledgeService
from mur_memory import MemoryRepository
from mur_notifications import NotificationService
from mur_observability import ObservabilityService
from mur_providers import BudgetService, ModelRouter, ProviderRegistry
from mur_security.primitives import b64d, b64e
from mur_security.secrets_store import SecretsStore
from mur_social import SocialService
from mur_transport import (
    MessageStore,
    MessageType,
    MurTransport,
    TransportConfig,
)
from mur_node.config import NodeConfig

log = logging.getLogger("mur.node")

def _encontrar_raiz_repo() -> Path:
    """Raíz del repositorio (donde viven alembic.ini y migrations/).

    En un empaquetado sin esos archivos (APK con Chaquopy) no existe tal raíz:
    se devuelve una ruta inocua para que las comprobaciones ``is_file()`` y
    ``exists()`` den negativo y el nodo use el modo degradado (create_all).
    """
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "alembic.ini").is_file() and (parent / "migrations").is_dir():
            return parent
    return here.parents[2] if len(here.parents) > 2 else here.parent


REPO_ROOT = _encontrar_raiz_repo()


class NodeContainer:
    """Instancia viva de un nodo MUR."""

    def __init__(self, config: NodeConfig) -> None:
        from mur_observability import configure_logging

        config.data_dir.mkdir(parents=True, exist_ok=True)
        configure_logging(config.data_dir)
        config.load_persistent()
        self.config = config
        self.started_at = time.monotonic()

        # --- persistencia -------------------------------------------------
        self.engine_db = create_engine_for(config.data_dir)
        alembic_ini = REPO_ROOT / "alembic.ini"
        if alembic_ini.is_file() and (REPO_ROOT / "migrations").is_dir():
            try:
                run_migrations(config.data_dir, alembic_ini)
            except Exception:  # noqa: BLE001 - fallback para entornos sin alembic.ini
                log.warning("migraciones no disponibles; usando create_all", exc_info=True)
                Base.metadata.create_all(self.engine_db)
        else:
            # APK/Chaquopy: sin carpeta migrations; base nueva con create_all.
            Base.metadata.create_all(self.engine_db)
        self.uow = UnitOfWork(self.engine_db)

        # --- identidad -----------------------------------------------------
        self.bus = EventBus()
        self.identity_store = IdentityStore(config.data_dir)
        self.identity = self.identity_store.load_or_create(
            name=config.name or None,
            description=config.description or None,
            capabilities=config.capabilities or None,
            interests=config.interests or None,
        )
        self.obs = ObservabilityService(self.uow, self.bus, self.identity.mur_id)
        self.notification_service = NotificationService(self.uow, self.identity.mur_id, self.bus, self.obs)
        self._ensure_api_token()

        # --- servicios de dominio -------------------------------------------
        self.gov = GovernanceService(self.uow, self.identity.mur_id, self.bus)
        self.memory = MemoryRepository(self.uow)
        self.social = SocialService(self.uow, self.identity, self.gov, self.obs)
        self.secrets = SecretsStore(config.data_dir)
        self.provider_registry = ProviderRegistry(self.uow, self.secrets)
        self.budget = BudgetService(self.uow)
        self.knowledge = KnowledgeService(
            self.uow, self.identity, self.gov, self.memory, self.obs
        )
        self.messages = MessageStore(self.uow)
        self.tools = ToolManager()
        self.evaluator = Evaluator()
        self.router = ModelRouter(
            lambda: self.provider_registry.build_adapters(),
            self.budget,
            obs=self.obs,
            daily_budget_getter=lambda: int(self.gov.policy().get("daily_budget_units", 500)),
            task_budget_getter=lambda: int(self.gov.policy().get("task_budget_units", 50)),
        )
        self.task_engine = TaskEngine(
            self.uow,
            self.identity.mur_id,
            self.router,
            self.tools,
            self.memory,
            self.evaluator,
            self.bus,
            knowledge=self.knowledge,
            governance=self.gov,
            budget=self.budget,
            policy_getter=self.gov.policy,
        )
        self.goals = GoalService(
            self.uow,
            self.identity.mur_id,
            GoalInterpreter(use_llm=config.llm_planning),
            Planner(),
            self.task_engine,
            self.bus,
            memory=self.memory,
        )
        self.transport = MurTransport(
            keys=self.identity.keys,
            mur_id=self.identity.mur_id,
            config=TransportConfig(
                max_message_bytes=int(self.gov.policy().get("max_message_bytes", 262144)),
                rate_limit_per_min=int(
                    self.gov.policy().get("rate_limit_messages_per_min", 60)
                ),
                relay_endpoint=os.environ.get("MUR_RELAY_ENDPOINT", ""),
            ),
            get_peer_public_key=self._peer_public_key,
            get_peer_endpoint=self._peer_endpoint,
            allow_reconnect=self._peer_reconnect_allowed,
            on_event=self._transport_event,
            on_incident=self._transport_incident,
        )
        self.coop = CooperationService(
            self.uow,
            self.identity,
            self.transport,
            self.social,
            self.gov,
            self.task_engine,
            self.evaluator,
            self.bus,
            obs=self.obs,
            memory=self.memory,
            budget=self.budget,
            notification_service=self.notification_service,
            get_local_capabilities=lambda: list(self.identity.profile.capabilities),
        )
        self._register_message_handlers()
        self._mdns_fingerprints: dict[str, str] = {}
        self.mdns_announcer: MdnsAnnouncer | None = None
        self.mdns_browser: MdnsBrowser | None = None
        self._maintenance_task: asyncio.Task | None = None

    # ---------------------------------------------------------- ciclo vida
    async def start(self) -> None:
        self._ensure_default_providers()
        await self.task_engine.start()
        self.coop.bind_loop(asyncio.get_running_loop())
        self._start_mdns()
        await self.transport.start_relay()
        self._maintenance_task = asyncio.create_task(self._maintenance_loop())
        self.obs.event(
            "node.started",
            mur_id=self.identity.mur_id,
            port=self.config.port,
            endpoint=self.config.ws_endpoint,
        )
        log.info(
            "nodo MUR %s (%s) escuchando en %s:%s",
            self.identity.profile.name,
            self.identity.mur_id,
            self.config.host,
            self.config.port,
        )

    async def stop(self) -> None:
        self.obs.event("node.stopping")
        if getattr(self, "_maintenance_task", None) is not None:
            self._maintenance_task.cancel()
            try:
                await self._maintenance_task
            except asyncio.CancelledError:
                pass
        if self.mdns_browser is not None:
            self.mdns_browser.stop()
        if self.mdns_announcer is not None:
            self.mdns_announcer.stop()
        await self.task_engine.stop()
        await self.transport.shutdown()
        for adapter in self.provider_registry.build_adapters():
            await adapter.close()

    async def _maintenance_loop(self, interval_seconds: float = 3600.0) -> None:
        """Mantenimiento periódico: la cola y el historial no crecen
        indefinidamente (sección 17 de la especificación)."""
        try:
            while True:
                await asyncio.sleep(interval_seconds)
                try:
                    self.task_engine.prune_terminal_tasks(retention_days=7.0, max_terminal=5000)
                    self.memory.purge_expired()
                    self.messages.prune(keep=5000, max_age_days=30.0)
                except Exception:  # noqa: BLE001 - el mantenimiento nunca rompe el nodo
                    log.exception("fallo en el mantenimiento periódico")
        except asyncio.CancelledError:
            raise

    # ------------------------------------------------------------- varios
    @property
    def mur_id(self) -> str:
        return self.identity.mur_id

    @property
    def api_token(self) -> str:
        return self.config.api_token

    def _ensure_api_token(self) -> None:
        if self.config.api_token:
            return
        token_file = self.config.token_file()
        if token_file.exists():
            self.config.api_token = token_file.read_text(encoding="utf-8").strip()
            return
        token = pysecrets.token_urlsafe(32)
        token_file.write_text(token, encoding="utf-8")
        restrict_file_permissions(token_file)
        self.config.api_token = token
        log.info("token de API REST creado en %s", token_file)

    def _ensure_default_providers(self) -> None:
        """Registración mínima para que el nodo funcione sin configuración."""
        existing = {c["name"] for c in self.provider_registry.list_configs()}
        if "sim-local" not in existing:
            self.provider_registry.upsert_config(
                {
                    "name": "sim-local",
                    "type": "simulator",
                    "priority": 100,
                    "privacy_tier": "local",
                    "models": [{"id": "mur-sim-1", "tags": ["general"], "cost_units": 1}],
                }
            )
            log.info("proveedor simulador 'sim-local' registrado (pruebas/demo determinista)")
        import os

        ollama_url = os.environ.get("MUR_OLLAMA_BASE_URL")
        if ollama_url and "ollama-local" not in existing:
            self.provider_registry.upsert_config(
                {
                    "name": "ollama-local",
                    "type": "ollama",
                    "base_url": ollama_url,
                    "priority": 50,
                    "privacy_tier": "local",
                    "models": [
                        {
                            "id": os.environ.get("MUR_OLLAMA_MODEL", "llama3.2"),
                            "tags": ["general"],
                        }
                    ],
                }
            )

    def _peer_public_key(self, peer_mur_id: str) -> bytes | None:
        relationship = self.social.get(peer_mur_id)
        if relationship and relationship.peer_ed25519_pub:
            try:
                return b64d(relationship.peer_ed25519_pub)
            except Exception:  # noqa: BLE001
                return None
        return None

    def _peer_endpoint(self, peer_mur_id: str) -> str | None:
        endpoint = self.social.peer_endpoint(peer_mur_id)
        return endpoint or None

    def _peer_reconnect_allowed(self, peer_mur_id: str) -> bool:
        """No se reconecta automáticamente con pares bloqueados."""
        relationship = self.social.get(peer_mur_id)
        return relationship is None or relationship.state != "BLOCKED"

    def _transport_event(self, kind: str, detail: dict[str, Any]) -> None:
        self.obs.event(f"transport.{kind}", **detail)

    def _transport_incident(
        self, category: str, severity: str, detail: dict[str, Any]
    ) -> None:
        self.obs.incident(category, severity, detail)

    # ------------------------------------------------------------- mDNS
    def _start_mdns(self) -> None:
        if not self.config.mdns_enabled:
            log.info("mDNS desactivado por configuración")
            return
        try:
            self.mdns_announcer = MdnsAnnouncer(
                mur_id=self.identity.mur_id,
                name=self.identity.profile.name,
                port=self.config.port,
                public_key_raw=self.identity.keys.ed25519_public_raw(),
                private_key_raw=self.identity.keys.ed25519_private_raw(),
                enabled=True,
            )
            self.mdns_announcer.start()
            loop = asyncio.get_running_loop()
            self.mdns_browser = MdnsBrowser(
                self.identity.mur_id, self._on_mdns_discover, loop=loop
            )
            self.mdns_browser.start()
        except Exception:  # noqa: BLE001 - mDNS es best-effort
            log.exception("mDNS no disponible; el nodo continúa sin descubrimiento LAN")

    def _on_mdns_discover(self, peer: DiscoveredPeer) -> None:
        # Si el anuncio trae la clave pública, debe corresponder a la huella
        # anunciada; si no coincide, el anuncio es inconsistente y se ignora.
        if peer.public_key and peer.fingerprint:
            try:
                computed = fingerprint(b64d(peer.public_key).hex(), 16)
            except Exception:  # noqa: BLE001 - anuncio corrupto
                computed = ""
            if computed != peer.fingerprint:
                self.obs.incident(
                    "security",
                    "warning",
                    {
                        "stage": "mdns_fingerprint_mismatch",
                        "peer": peer.mur_id,
                        "expected": peer.fingerprint,
                    },
                )
                return
        self._mdns_fingerprints[peer.mur_id] = peer.fingerprint
        # Si el par ya fue registrado con una huella/clave distinta, el nuevo
        # anuncio es incompatible (posible suplantación): se rechaza con
        # incidente de seguridad y no se actualiza el registro.
        existing = self.social.get(peer.mur_id)
        if existing is not None and existing.peer_ed25519_pub:
            try:
                existing_fp = fingerprint(
                    b64d(existing.peer_ed25519_pub).hex(), 16
                )
            except Exception:  # noqa: BLE001
                existing_fp = None
            if existing_fp is not None and existing_fp != peer.fingerprint:
                self.obs.incident(
                    "security",
                    "warning",
                    {
                        "stage": "mdns_identity_incompatible",
                        "peer": peer.mur_id,
                        "registered_fp": existing_fp,
                        "announced_fp": peer.fingerprint,
                    },
                )
                return
        profile = {
            "mur_id": peer.mur_id,
            "name": peer.name,
            "endpoint": peer.endpoint,
            "public_key": peer.public_key,
            "capabilities": [],
            "mdns_fp": peer.fingerprint,
        }
        try:
            self.social.discover(profile)
            self.social.set_peer_endpoint(peer.mur_id, peer.endpoint)
            self.obs.event(
                "discovery.mdns", peer=peer.mur_id, endpoint=peer.endpoint
            )
        except Conflict:
            pass

    # ------------------------------------------------- handlers de mensajes
    def _register_message_handlers(self) -> None:
        transport = self.transport
        transport.register_handler(MessageType.CONNECTION_REQUEST, self._on_connection_request)
        transport.register_handler(MessageType.CONNECTION_ACCEPT, self._on_connection_accept)
        transport.register_handler(MessageType.CONNECTION_REJECT, self._on_connection_reject)
        transport.register_handler(MessageType.MESSAGE, self._on_message)
        transport.register_handler(MessageType.PROFILE_UPDATE, self._on_profile_update)
        transport.register_handler(MessageType.CAPABILITY_ANNOUNCE, self._on_capability_announce)
        transport.register_handler(MessageType.PRESENTATION, self._on_presentation)
        transport.register_handler(
            MessageType.PRESENTATION_RESPONSE, self._on_presentation_response
        )
        transport.register_handler(MessageType.COLLAB_REQUEST, self.coop.handle_collab_request)
        transport.register_handler(MessageType.COLLAB_RESPONSE, self.coop.handle_collab_response)
        transport.register_handler(MessageType.TASK_DELIVERY, self.coop.handle_task_delivery)
        transport.register_handler(MessageType.TASK_CANCEL, self.coop.handle_task_cancel)
        transport.register_handler(MessageType.KNOWLEDGE_SHARE, self._on_knowledge_share)
        transport.register_handler(MessageType.KNOWLEDGE_QUERY, self._on_knowledge_query)
        transport.register_handler(MessageType.KNOWLEDGE_RESPONSE, self._on_knowledge_response)
        # --- conversaciones y solicitudes de comunicación ---
        transport.register_handler(
            MessageType.CONVERSATION_OPEN_REQUEST, self._on_conversation_open_request
        )
        transport.register_handler(
            MessageType.CONVERSATION_OPEN_ACCEPT, self._on_conversation_open_accept
        )
        transport.register_handler(
            MessageType.CONVERSATION_OPEN_REJECT, self._on_conversation_open_reject
        )
        transport.register_handler(
            MessageType.CONVERSATION_CLOSE_REQUEST, self._on_conversation_close_request
        )
        transport.register_handler(
            MessageType.CONVERSATION_CLOSE_ACCEPT, self._on_conversation_close_accept
        )
        transport.register_handler(
            MessageType.COMMUNICATION_REQUEST, self._on_communication_request
        )
        transport.register_handler(
            MessageType.COMMUNICATION_RESPONSE, self._on_communication_response
        )

    async def _on_connection_request(self, envelope: Any, conn: Any) -> None:
        peer = envelope.from_
        profile = envelope.payload.get("profile", {})
        invite_id = envelope.payload.get("invite_id")
        presented_ik = b64e(conn.peer_ed25519_pub) if conn.peer_ed25519_pub else ""

        # Anti-suplantación: el perfil anunciado debe corresponder a la
        # identidad criptográfica con la que se estableció la sesión.
        claimed_id = profile.get("mur_id", "")
        if claimed_id != peer or claimed_id == self.mur_id:
            self.obs.incident(
                "security",
                "critical",
                {
                    "stage": "impersonation_attempt",
                    "peer": peer,
                    "claimed_mur_id": claimed_id,
                },
            )
            await self.transport.send(
                peer,
                MessageType.CONNECTION_REJECT,
                {"reason": "identidad del perfil no coincide con la sesión"},
                expect_ack=False,
            )
            return

        # Verificación TOFU contra la huella anunciada por mDNS.
        stored_fp = self._mdns_fingerprints.get(peer, "")
        relationship = self.social.get(peer)
        if not stored_fp and relationship:
            stored_fp = str((relationship.peer_profile or {}).get("mdns_fp", ""))
        if stored_fp and profile.get("public_key"):
            try:
                computed = fingerprint(
                    base64.b64decode(profile["public_key"]).hex(), 16
                )
            except Exception:  # noqa: BLE001
                computed = ""
            if computed != stored_fp:
                self.obs.incident(
                    "security",
                    "critical",
                    {
                        "stage": "mdns_fingerprint_mismatch",
                        "peer": peer,
                        "expected": stored_fp,
                    },
                )
                await self.transport.send(
                    peer,
                    MessageType.CONNECTION_REJECT,
                    {"reason": "la huella mDNS no coincide con la clave presentada"},
                    expect_ack=False,
                )
                return

        try:
            auto_accept, _rel = self.social.handle_connection_request(
                profile, presented_ik, invite_id
            )
        except (SecurityError, Conflict) as exc:
            self.obs.incident(
                "security", "warning", {"stage": "connection_request", "peer": peer, "error": str(exc)}
            )
            await self.transport.send(
                peer, MessageType.CONNECTION_REJECT, {"reason": str(exc)}, expect_ack=False
            )
            return
        if profile.get("endpoint"):
            self.social.set_peer_endpoint(peer, str(profile["endpoint"]))
        if auto_accept:
            profile_out = {
                **self.identity.public_profile(),
                "endpoint": self.config.ws_endpoint,
            }
            await self.transport.send(
                peer,
                MessageType.CONNECTION_ACCEPT,
                {
                    "profile": profile_out,
                    "invite_id": invite_id,
                },
            )
            self.social.accept_connection(peer)
        else:
            self.obs.event("connection.pending_user", peer=peer)

    async def _on_connection_accept(self, envelope: Any, conn: Any) -> None:
        peer = envelope.from_
        profile = envelope.payload.get("profile", {})
        if profile:
            try:
                self.social.discover(profile)
            except Conflict:
                pass
        self.social.accept_connection(peer)
        if profile.get("endpoint"):
            self.social.set_peer_endpoint(peer, str(profile["endpoint"]))
        self.obs.event("connection.connected", peer=peer)

    async def _on_connection_reject(self, envelope: Any, conn: Any) -> None:
        self.social.reject_connection(
            envelope.from_, envelope.payload.get("reason", "")
        )
        self.obs.event("connection.rejected_remote", peer=envelope.from_)

    async def _on_message(self, envelope: Any, conn: Any) -> None:
        # Los bloqueos prevalecen: se descarta tráfico de pares bloqueados.
        relationship = self.social.get(envelope.from_)
        if relationship and relationship.state == "BLOCKED":
            self.obs.incident(
                "security",
                "warning",
                {"stage": "message_from_blocked_peer", "peer": envelope.from_},
            )
            return
        # Solo pares con relación CONNECTED comparten mensajes.
        if relationship is None or relationship.state != "CONNECTED":
            self.obs.incident(
                "security",
                "warning",
                {
                    "stage": "message_from_unconnected_peer",
                    "peer": envelope.from_,
                    "state": relationship.state if relationship else "SIN_RELACION",
                },
            )
            return
        text = str(envelope.payload.get("text", ""))
        self.messages.save(envelope, envelope.from_, "in")
        # Recuerdo social episódico (privado por defecto).
        try:
            self.memory.add(
                "SOCIAL",
                kind="chat",
                title=f"Mensaje de {envelope.from_}",
                body={"peer": envelope.from_, "conv_id": envelope.conv_id},
                text_content=text[:500],
                source_mur_id=envelope.from_,
            )
        except Exception:  # noqa: BLE001
            log.exception("no se pudo archivar el mensaje en memoria")

    async def _on_profile_update(self, envelope: Any, conn: Any) -> None:
        profile = envelope.payload.get("profile", {})
        if not profile:
            return
        claimed_id = profile.get("mur_id", "")
        if claimed_id and claimed_id != envelope.from_:
            self.obs.incident(
                "security",
                "critical",
                {
                    "stage": "profile_update_mismatch",
                    "peer": envelope.from_,
                    "claimed_mur_id": claimed_id,
                },
            )
            return
        ik = b64e(conn.peer_ed25519_pub) if conn.peer_ed25519_pub else None
        try:
            self.social.update_peer_profile(envelope.from_, profile, ik)
            self.obs.event("profile.updated", peer=envelope.from_)
        except (Conflict, SecurityError) as exc:
            self.obs.incident(
                "security", "warning", {"stage": "profile_update", "peer": envelope.from_, "error": str(exc)}
            )

    async def _on_capability_announce(self, envelope: Any, conn: Any) -> None:
        peer = envelope.from_
        relationship = self.social.get(peer)
        if relationship is None:
            self.social.discover({"mur_id": peer, "public_key": "", "capabilities": []})
            relationship = self.social.get(peer)
        if relationship is None:
            return
        merged = dict(relationship.peer_profile or {})
        merged["capabilities"] = list(envelope.payload.get("capabilities", []))
        merged["interests"] = list(envelope.payload.get("interests", []))
        ik = b64e(conn.peer_ed25519_pub) if conn.peer_ed25519_pub else None
        try:
            self.social.update_peer_profile(peer, merged, ik)
            self.obs.event("capabilities.announced", peer=peer, capabilities=merged["capabilities"])
        except (Conflict, SecurityError):
            pass

    async def _on_presentation(self, envelope: Any, conn: Any) -> None:
        payload = envelope.payload
        presenter_profile = payload.get("presenter_profile", {})
        counterpart_profile = payload.get("counterpart_profile", {})
        try:
            self.social.receive_presentation(
                presenter_profile.get("mur_id", envelope.from_),
                counterpart_profile,
                payload.get("message", ""),
            )
        except (Conflict, SecurityError) as exc:
            self.obs.incident(
                "security", "warning", {"stage": "presentation", "error": str(exc)}
            )

    async def _on_presentation_response(self, envelope: Any, conn: Any) -> None:
        try:
            self.social.respond_presentation(
                envelope.payload.get("presentation_id", ""),
                bool(envelope.payload.get("accepted", False)),
            )
        except Conflict:
            pass

    def _is_connected(self, peer_mur_id: str) -> bool:
        relationship = self.social.get(peer_mur_id)
        return bool(relationship and relationship.state == "CONNECTED")

    async def _on_knowledge_share(self, envelope: Any, conn: Any) -> None:
        if not self._is_connected(envelope.from_):
            self.obs.incident(
                "security",
                "warning",
                {
                    "stage": "knowledge_from_unconnected_peer",
                    "peer": envelope.from_,
                },
            )
            return
        try:
            item = self.knowledge.receive(dict(envelope.payload))
            self.obs.event(
                "knowledge.shared_received",
                peer=envelope.from_,
                knowledge_id=item["id"],
            )
        except Conflict:
            pass  # ya recibido

    async def _on_knowledge_query(self, envelope: Any, conn: Any) -> None:
        # Solo se responde a pares conectados (consulta de conocimiento
        # autorizado); un desconocido no obtiene resultados.
        if not self._is_connected(envelope.from_):
            self.obs.incident(
                "security",
                "warning",
                {
                    "stage": "knowledge_query_unauthorized",
                    "peer": envelope.from_,
                },
            )
            return
        query = str(envelope.payload.get("query", ""))
        limit = int(envelope.payload.get("limit", 10))
        items = []
        for item in self.knowledge.search(query, limit=limit * 3):
            if "share" in (item.get("permissions") or []):
                items.append(self.knowledge.share_payload(item))
            if len(items) >= limit:
                break
        await self.transport.send(
            envelope.from_,
            MessageType.KNOWLEDGE_RESPONSE,
            {"items": items},
            expect_ack=True,
        )

    async def _on_knowledge_response(self, envelope: Any, conn: Any) -> None:
        if not self._is_connected(envelope.from_):
            self.obs.incident(
                "security",
                "warning",
                {
                    "stage": "knowledge_from_unconnected_peer",
                    "peer": envelope.from_,
                },
            )
            return
        for item in envelope.payload.get("items", []):
            item.setdefault("author_mur_id", envelope.from_)
            try:
                self.knowledge.receive(item)
            except Conflict:
                pass

    # --------------------------------------------- conversaciones
    async def _on_conversation_open_request(self, envelope: Any, conn: Any) -> None:
        """Un par solicita abrir una conversación sobre un canal existente."""
        peer = envelope.from_
        payload = envelope.payload
        conversation_id = payload.get("conversation_id", "")
        channel_id = payload.get("channel_id", "")
        purpose = payload.get("purpose", "")

        # Crear/registrar la solicitud de comunicación
        try:
            self.social.create_communication_request(
                peer, purpose=purpose, expires_in_hours=24
            )
        except Conflict:
            # Ya existe una solicitud activa; se responde con rechazo
            await self.transport.send(
                peer,
                MessageType.CONVERSATION_OPEN_REJECT,
                {"conversation_id": conversation_id, "reason": "solicitud_ya_activa"},
                expect_ack=False,
            )
            return

        # Emitir evento para que la UI decida (o auto-aceptar según política)
        self.obs.event(
            "conversation.open_request_received",
            peer=peer,
            conversation_id=conversation_id,
            channel_id=channel_id,
            purpose=purpose,
        )

        # Por defecto, dejar pendiente para decisión del usuario.
        # La UI llamará a _on_conversation_open_accept/reject cuando decida.
        await self.transport.send(
            peer,
            MessageType.CONVERSATION_OPEN_REJECT,
            {
                "conversation_id": conversation_id,
                "reason": "pendiente_de_decision_usuario",
            },
            expect_ack=False,
        )

    async def _on_conversation_open_accept(self, envelope: Any, conn: Any) -> None:
        """El destinatario confirma la apertura de una conversación."""
        peer = envelope.from_
        payload = envelope.payload
        conversation_id = payload.get("conversation_id", "")
        accepted = bool(payload.get("accepted", False))
        reason = payload.get("reason", "")

        if accepted:
            try:
                self.social.confirm_conversation_open(conversation_id, peer)
                self.social.mark_channel_used(
                    envelope.payload.get("channel_id", "")
                )
                self.obs.event(
                    "conversation.opened",
                    peer=peer,
                    conversation_id=conversation_id,
                )
            except Conflict as exc:
                self.obs.incident(
                    "security",
                    "warning",
                    {
                        "stage": "conversation_open_accept",
                        "peer": peer,
                        "error": str(exc),
                    },
                )
        else:
            self.obs.event(
                "conversation.open_rejected",
                peer=peer,
                conversation_id=conversation_id,
                reason=reason,
            )

    async def _on_conversation_open_reject(self, envelope: Any, conn: Any) -> None:
        """El destinatario rechaza la apertura de una conversación."""
        peer = envelope.from_
        payload = envelope.payload
        conversation_id = payload.get("conversation_id", "")
        reason = payload.get("reason", "")
        self.obs.event(
            "conversation.open_rejected",
            peer=peer,
            conversation_id=conversation_id,
            reason=reason,
        )

    async def _on_conversation_close_request(self, envelope: Any, conn: Any) -> None:
        """Un par solicita cerrar una conversación."""
        peer = envelope.from_
        payload = envelope.payload
        conversation_id = payload.get("conversation_id", "")
        reason = payload.get("reason", "")

        try:
            self.social.close_conversation(conversation_id, peer, reason)
            self.obs.event(
                "conversation.closed",
                peer=peer,
                conversation_id=conversation_id,
                reason=reason,
            )
        except Conflict as exc:
            self.obs.incident(
                "security",
                "warning",
                {
                    "stage": "conversation_close",
                    "peer": peer,
                    "error": str(exc),
                },
            )

    async def _on_conversation_close_accept(self, envelope: Any, conn: Any) -> None:
        """Confirmación de cierre de conversación."""
        peer = envelope.from_
        payload = envelope.payload
        conversation_id = payload.get("conversation_id", "")
        self.obs.event(
            "conversation.close_acknowledged",
            peer=peer,
            conversation_id=conversation_id,
        )

    # --------------------------------------------- solicitudes de comunicación
    async def _on_communication_request(self, envelope: Any, conn: Any) -> None:
        """Un par envía una solicitud de comunicación."""
        peer = envelope.from_
        payload = envelope.payload
        request_id = payload.get("request_id", "")
        purpose = payload.get("purpose", "")
        state = payload.get("state", "NEW")

        # Crear la solicitud en estado PENDING (el remitente ya envió NEW)
        try:
            existing = self.social.get_communication_request(request_id)
            if existing is None:
                self.social.create_communication_request(
                    peer, purpose=purpose, expires_in_hours=24
                )
        except Conflict:
            pass

        self.obs.event(
            "communication_request.received",
            peer=peer,
            request_id=request_id,
            purpose=purpose,
            state=state,
        )

    async def _on_communication_response(self, envelope: Any, conn: Any) -> None:
        """Respuesta a una solicitud de comunicación."""
        peer = envelope.from_
        payload = envelope.payload
        request_id = payload.get("request_id", "")
        decision = payload.get("decision", "")
        reason = payload.get("reason", "")

        try:
            self.social.respond_communication_request(request_id, decision, reason)
            self.obs.event(
                "communication_request.responded",
                peer=peer,
                request_id=request_id,
                decision=decision,
                reason=reason,
            )
        except Conflict as exc:
            self.obs.incident(
                "security",
                "warning",
                {
                    "stage": "communication_response",
                    "peer": peer,
                    "error": str(exc),
                },
            )