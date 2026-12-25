"""Rutas de memoria individual y conocimiento compartido."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_kernel.errors import NotFound
from mur_node.container import NodeContainer
from mur_transport import MessageType

router = APIRouter(prefix="/api", tags=["memory-knowledge"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class MemoryCreate(BaseModel):
    category: str
    title: str = ""
    text: str = ""
    body: dict[str, Any] | None = None
    privacy: str = "PRIVATE"
    retention: str = "FOREVER"
    expires_at: str | None = None
    kind: str = ""


class KnowledgeCreate(BaseModel):
    title: str
    body: str
    tags: list[str] = []
    permissions: list[str] = ["use"]


class KnowledgeShare(BaseModel):
    peer_mur_id: str


@router.get("/memory")
def list_memory(
    request, category: str | None = None, privacy: str | None = None, limit: int = 100
) -> dict:
    container = _c(request)
    return {"memories": container.memory.list(category=category, privacy=privacy, limit=limit)}


@router.post("/memory")
def create_memory(request: Request, payload: MemoryCreate) -> dict:
    container = _c(request)
    record = container.memory.add(
        category=payload.category,
        kind=payload.kind or "manual",
        title=payload.title,
        body=payload.body or {},
        text_content=payload.text,
        source_mur_id=container.mur_id,
        privacy=payload.privacy,
        retention=payload.retention,
        expires_at=payload.expires_at,
    )
    return container.memory.to_dict(record)


@router.delete("/memory/{memory_id}")
def delete_memory(request: Request, memory_id: str) -> dict:
    container = _c(request)
    container.memory.delete(memory_id)
    return {"deleted": memory_id}


@router.get("/memory/search")
def search_memory(request: Request, q: str, limit: int = 20) -> dict:
    container = _c(request)
    return {"results": container.memory.search(q, limit=limit)}


# ------------------------------------------------------------- conocimiento
@router.get("/knowledge")
def list_knowledge(request: Request, limit: int = 100) -> dict:
    container = _c(request)
    return {"knowledge": container.knowledge.list(limit=limit)}


@router.post("/knowledge")
def create_knowledge(request: Request, payload: KnowledgeCreate) -> dict:
    container = _c(request)
    item = container.knowledge.publish(
        payload.title, payload.body, tags=payload.tags, permissions=payload.permissions
    )
    return item


@router.get("/knowledge/search")
def search_knowledge(request: Request, q: str, limit: int = 20) -> dict:
    container = _c(request)
    return {"results": container.knowledge.search(q, limit=limit)}


@router.get("/knowledge/{knowledge_id}")
def get_knowledge(request: Request, knowledge_id: str) -> dict:
    container = _c(request)
    return container.knowledge.get(knowledge_id)


@router.post("/knowledge/{knowledge_id}/share")
async def share_knowledge(request: Request, knowledge_id: str, payload: KnowledgeShare) -> dict:
    container = _c(request)
    item = container.knowledge.get(knowledge_id)
    payload_dict = container.knowledge.share_payload(item)
    container.social.assert_not_blocked(payload.peer_mur_id)
    decision = container.gov.check("share_data", {"privacy": "SHARED"})
    if not decision.allowed:
        from mur_kernel.errors import GovernanceDenied

        raise GovernanceDenied(decision.reason)
    await container.transport.send(
        payload.peer_mur_id,
        MessageType.KNOWLEDGE_SHARE,
        payload_dict,
        expect_ack=True,
        ttl_seconds=300,
    )
    container.obs.event(
        "knowledge.shared", peer=payload.peer_mur_id, knowledge_id=knowledge_id
    )
    return {"shared": knowledge_id, "to": payload.peer_mur_id}