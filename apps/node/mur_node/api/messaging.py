"""Rutas de mensajería: mensajes directos, conversaciones y sesiones."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_node.container import NodeContainer
from mur_transport import DeliveryFailed, MessageType

router = APIRouter(prefix="/api", tags=["messaging"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class SendMessageRequest(BaseModel):
    to: str
    text: str
    conv_id: str | None = None


class CloseSessionRequest(BaseModel):
    reason: str = "cerrada por el usuario"


@router.get("/messages")
def list_messages(request: Request, peer: str | None = None, conv_id: str | None = None, limit: int = 100) -> dict:
    container = _c(request)
    return {"messages": container.messages.list(peer_mur_id=peer, conv_id=conv_id, limit=limit)}


@router.post("/messages")
async def send_message(request: Request, payload: SendMessageRequest) -> dict:
    container = _c(request)
    container.social.assert_not_blocked(payload.to)
    try:
        envelope = await container.transport.send(
            payload.to,
            MessageType.MESSAGE,
            {"text": payload.text},
            conv_id=payload.conv_id,
            expect_ack=True,
            ttl_seconds=300,
        )
    except DeliveryFailed as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=502, detail=str(exc)) from exc
    container.messages.save(envelope, payload.to, "out", delivered=True)
    return {"message_id": envelope.id, "to": payload.to, "status": "delivered"}


@router.get("/messages/conversations")
def conversations(request: Request) -> dict:
    container = _c(request)
    return {"conversations": container.messages.conversations()}


@router.get("/sessions")
def sessions(request: Request) -> dict:
    container = _c(request)
    return {"sessions": container.transport.connections_status()}


@router.post("/sessions/{peer}/close")
async def close_session(request: Request, peer: str, payload: CloseSessionRequest | None = None) -> dict:
    container = _c(request)
    reason = payload.reason if payload else "cerrada por el usuario"
    await container.transport.close_peer(peer, reason)
    return {"closed": peer}