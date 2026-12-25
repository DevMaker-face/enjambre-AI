"""Servicio de conocimiento compartido.

Cada elemento lleva procedencia (origen y cadena), autoría y permisos
(``use``, ``revalidate``, ``share``). El conocimiento recibido se guarda
con atribución completa y privacidad SHARED en la memoria individual; el
aprendizaje del MVP es operativo: recuperar, reutilizar y evaluar
experiencias (no se modifican pesos de modelos).
"""

from __future__ import annotations

import logging
from typing import Any

from mur_kernel.clock import iso, utcnow

log = logging.getLogger(__name__)
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import Conflict, GovernanceDenied
from mur_kernel.ids import new_uuid
from mur_kernel.protocols import EventSink, LocalIdentity
from mur_governance.service import ACTION_PUBLISH_KNOWLEDGE
from mur_knowledge.models import (
    SOURCE_CREATED,
    SOURCE_RECEIVED,
    KnowledgeItem,
    BoardMatch,
)
from mur_memory.models import CATEGORY_KNOWLEDGE, PRIVACY_SHARED
from mur_notifications import NotificationService


class KnowledgeService:
    def __init__(
        self,
        uow: UnitOfWork,
        local: LocalIdentity,
        governance: Any,
        memory: Any,
        obs: EventSink | None = None,
        notification_service: Any = None,
    ) -> None:
        self._uow = uow
        self._local = local
        self._governance = governance
        self._memory = memory
        self._obs = obs
        self._notification_service = notification_service
        self._notification_service = notification_service

    def publish(
        self,
        title: str,
        body: str,
        tags: list[str] | None = None,
        permissions: list[str] | None = None,
    ) -> dict[str, Any]:
        """Publica conocimiento propio (verifica gobernanza y privacidad)."""
        title = (title or "").strip()
        body = (body or "").strip()
        if not title or not body:
            raise Conflict("el conocimiento requiere título y cuerpo")
        permissions = permissions or ["use"]
        decision = self._governance.check(
            ACTION_PUBLISH_KNOWLEDGE,
            {"privacy": PRIVACY_SHARED, "permissions": permissions},
        )
        if not decision.allowed:
            raise GovernanceDenied(decision.reason)
        item = KnowledgeItem(
            id=new_uuid(),
            title=title[:200],
            body=body,
            author_mur_id=self._local.mur_id,
            provenance={"origin_mur_id": self._local.mur_id, "chain": [self._local.mur_id]},
            permissions=permissions,
            tags=tags or [],
            source=SOURCE_CREATED,
            created_at=iso(utcnow()),
        )
        with self._uow.session() as session:
            session.add(item)
            session.flush()
            data = self._to_dict(item)
        if self._memory is not None:
            self._memory.add(
                CATEGORY_KNOWLEDGE,
                kind="knowledge",
                title=title[:200],
                body={"knowledge_id": item.id},
                text_content=f"{title} {body[:500]}",
                source_mur_id=self._local.mur_id,
                privacy=PRIVACY_SHARED,
            )
        if self._obs:
            self._obs.event("knowledge.published", knowledge_id=item.id, title=title[:80])
        return data

    def receive(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Almacena conocimiento recibido de otro MUR con procedencia y autoría."""
        knowledge_id = str(payload.get("knowledge_id", "")) or new_uuid()
        author = str(payload.get("author_mur_id", ""))
        provenance = dict(payload.get("provenance") or {})
        provenance.setdefault("origin_mur_id", author)
        chain = list(provenance.get("chain") or [])
        if author and author not in chain:
            chain.append(author)
        provenance["chain"] = chain
        provenance["received_by"] = self._local.mur_id
        provenance["received_at"] = iso(utcnow())
        item = KnowledgeItem(
            id=knowledge_id,
            title=str(payload.get("title", ""))[:200],
            body=str(payload.get("body", "")),
            author_mur_id=author,
            provenance=provenance,
            permissions=list(payload.get("permissions") or ["use"]),
            tags=list(payload.get("tags") or []),
            source=SOURCE_RECEIVED,
            created_at=iso(utcnow()),
        )
        with self._uow.session() as session:
            existing = session.get(KnowledgeItem, knowledge_id)
            if existing is not None:
                raise Conflict("este conocimiento ya fue recibido")
            session.add(item)
            session.flush()
            data = self._to_dict(item)
        if self._memory is not None:
            self._memory.add(
                CATEGORY_KNOWLEDGE,
                kind="knowledge_shared",
                title=item.title,
                body={"knowledge_id": item.id, "author_mur_id": author},
                text_content=f"{item.title} {item.body[:500]}",
                source_mur_id=author,
                privacy=PRIVACY_SHARED,
            )
        if self._obs:
            self._obs.event(
                "knowledge.received",
                knowledge_id=item.id,
                author=author,
                peer=author,
            )
        return data

    def share_payload(self, item: dict[str, Any]) -> dict[str, Any]:
        """Carga útil del mensaje KNOWLEDGE_SHARE para este elemento."""
        if "share" not in (item.get("permissions") or []):
            raise GovernanceDenied(
                "el conocimiento no declara permiso de compartirse"
            )
        return {
            "knowledge_id": item["id"],
            "title": item["title"],
            "body": item["body"],
            "permissions": item["permissions"],
            "provenance": item["provenance"],
            "tags": item["tags"],
            "author_mur_id": item["author_mur_id"],
        }

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        query = (query or "").strip().lower()
        items = self.list(limit=500)
        if not query:
            return items[:limit]
        results = []
        for item in items:
            haystack = f"{item['title']} {item['body']} {' '.join(item['tags'])}".lower()
            if any(token in haystack for token in query.split()):
                results.append(item)
                if len(results) >= limit:
                    break
        return results

    def list(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = (
                session.query(KnowledgeItem)
                .order_by(KnowledgeItem.created_at.desc())
                .limit(limit)
                .all()
            )
            return [self._to_dict(row) for row in rows]

    def get(self, knowledge_id: str) -> dict[str, Any]:
        with self._uow.session() as session:
            item = session.get(KnowledgeItem, knowledge_id)
            if item is None:
                from mur_kernel.errors import NotFound

                raise NotFound(f"conocimiento {knowledge_id} inexistente")
            session.expunge(item)
            return self._to_dict(item)

    @staticmethod
    def _to_dict(item: KnowledgeItem) -> dict[str, Any]:
        return {
            "id": item.id,
            "title": item.title,
            "body": item.body,
            "author_mur_id": item.author_mur_id,
            "provenance": item.provenance or {},
            "permissions": item.permissions or [],
            "tags": item.tags or [],
            "source": item.source,
            "created_at": item.created_at,
        }

    # --------------------------------------------- coincidencias de tablón
    def create_match(
        self,
        post_id: str,
        matcher_mur_id: str,
        matched_mur_id: str,
        score: int = 0,
        reason: str = "",
    ) -> dict[str, Any]:
        """Crea una coincidencia entre una publicación del tablón y un MUR interesado.

        Crea un BoardMatch y envía una notificación al autor de la publicación
        informándole que alguien está interesado en su publicación.
        """
        from mur_kernel.clock import iso, utcnow

        match_id = new_uuid()
        with self._uow.session() as session:
            match = BoardMatch(
                id=new_uuid(),
                post_id=post_id,
                matcher_mur_id=matcher_mur_id,
                matched_mur_id=matched_mur_id,
                score=score,
                reason=reason,
                notified=False,
                created_at=iso(utcnow()),
            )
            session.add(match)
            session.flush()
            session.expunge(match)
            result = {
                "id": match.id,
                "post_id": match.post_id,
                "matcher_mur_id": match.matcher_mur_id,
                "matched_mur_id": match.matched_mur_id,
                "score": match.score,
                "reason": match.reason,
                "notified": match.notified,
                "created_at": match.created_at,
            }

        # Notificar al autor de la publicación
        if self._notification_service is not None:
            try:
                self._notification_service.create_notification(
                    category="needs_match",
                    title="Coincidencia en el tablón",
                    body=f"{matcher_mur_id} está interesado en tu publicación",
                    source_mur_id=matcher_mur_id,
                    source_type="board_match",
                    source_id=post_id,
                    priority="normal",
                    audible=False,
                )
            except Exception:  # noqa: BLE001
                log.exception("no se pudo crear notificación de coincidencia en tablón")

        return result