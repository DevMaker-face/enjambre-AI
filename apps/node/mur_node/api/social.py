"""Rutas de red social: relaciones, invitaciones, conexiones y presentaciones."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_kernel.errors import Conflict, NotFound
from mur_node.container import NodeContainer
from mur_transport import MessageType

router = APIRouter(prefix="/api/social", tags=["social"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class DiscoverRequest(BaseModel):
    mur_id: str = ""
    endpoint: str = ""
    profile: dict[str, Any] | None = None


class InvitationRequest(BaseModel):
    endpoint: str = ""
    expires_in_hours: int = 24
    max_uses: int = 1
    target_mur_id: str = ""


class JoinRequest(BaseModel):
    code: str


class ConnectionDecision(BaseModel):
    reason: str = ""


class PresentationRequest(BaseModel):
    subject_a: Any  # mur_id (str) o perfil completo (dict)
    subject_b: Any
    message: str = ""


class PresentationResponse(BaseModel):
    accept: bool


@router.get("/relationships")
def list_relationships(request: Request, state: str | None = None) -> dict:
    container = _c(request)
    return {"relationships": container.social.list(state=state)}


@router.get("/contacts")
def list_contacts(request: Request) -> dict:
    container = _c(request)
    return {"contacts": container.social.list(state="CONNECTED")}


@router.post("/discover")
def discover(request: Request, payload: DiscoverRequest) -> dict:
    container = _c(request)
    if payload.profile:
        relationship = container.social.discover(payload.profile)
    elif payload.mur_id:
        relationship = container.social.discover(
            {
                "mur_id": payload.mur_id,
                "name": "",
                "public_key": "",
                "capabilities": [],
                "endpoint": payload.endpoint,
            }
        )
        if payload.endpoint:
            container.social.set_peer_endpoint(payload.mur_id, payload.endpoint)
    else:
        raise Conflict("se requiere mur_id o profile")
    return {"relationship": container.social._rel_to_dict(relationship)}


@router.get("/invitations")
def list_invitations(request: Request, include_expired: bool = False) -> dict:
    container = _c(request)
    return {"invitations": container.social.list_invitations(include_expired=include_expired)}


@router.post("/invitations")
def create_invitation(request: Request, payload: InvitationRequest) -> dict:
    container = _c(request)
    endpoint = payload.endpoint or container.config.ws_endpoint
    invitation, code = container.social.create_invitation(
        endpoint=endpoint,
        expires_in_hours=payload.expires_in_hours,
        max_uses=payload.max_uses,
        target_mur_id=payload.target_mur_id,
    )
    return {"invitation": invitation, "code": code}


@router.post("/invitations/{invite_id}/revoke")
def revoke_invitation(request: Request, invite_id: str) -> dict:
    container = _c(request)
    container.social.revoke_invitation(invite_id)
    return {"revoked": invite_id}


@router.post("/connections/join")
async def join_via_invitation(request: Request, payload: JoinRequest) -> dict:
    """Usa un código de invitación: verifica la firma y solicita conexión al emisor."""
    container = _c(request)
    inviter = container.social.parse_invitation(payload.code)
    inviter_id = inviter["mur_id"]
    endpoint = inviter.get("endpoint", "")
    container.social.discover(
        {
            "mur_id": inviter_id,
            "name": inviter.get("name", ""),
            "public_key": inviter.get("public_key", ""),
            "public_key_x25519": inviter.get("public_key_x25519", ""),
            "endpoint": endpoint,
            "capabilities": [],
        }
    )
    if endpoint:
        container.social.set_peer_endpoint(inviter_id, endpoint)
    container.social.mark_connection_pending(inviter_id)
    profile = {
        **container.identity.public_profile(),
        "endpoint": container.config.ws_endpoint,
    }
    await container.transport.send(
        inviter_id,
        MessageType.CONNECTION_REQUEST,
        {
            "profile": profile,
            "invite_id": inviter.get("invite_id"),
        },
        expect_ack=True,
        ttl_seconds=120,
    )
    container.obs.event("connection.request_sent", peer=inviter_id)
    return {"status": "request_sent", "peer": inviter_id}


@router.post("/connections/{peer}/accept")
async def accept_connection(request: Request, peer: str) -> dict:
    container = _c(request)
    profile = {
        **container.identity.public_profile(),
        "endpoint": container.config.ws_endpoint,
    }
    await container.transport.send(
        peer,
        MessageType.CONNECTION_ACCEPT,
        {"profile": profile},
        expect_ack=True,
        ttl_seconds=120,
    )
    container.social.accept_connection(peer)
    container.obs.event("connection.accepted", peer=peer)
    return {"status": "connected", "peer": peer}


@router.post("/connections/{peer}/reject")
async def reject_connection(request: Request, peer: str, payload: ConnectionDecision | None = None) -> dict:
    container = _c(request)
    reason = payload.reason if payload else ""
    await container.transport.send(
        peer,
        MessageType.CONNECTION_REJECT,
        {"reason": reason},
        expect_ack=False,
    )
    container.social.reject_connection(peer, reason)
    return {"status": "rejected", "peer": peer}


@router.post("/connections/{peer}/block")
async def block_connection(request: Request, peer: str) -> dict:
    container = _c(request)
    container.social.block(peer)
    # el bloqueo corta sesiones activas de inmediato
    await container.transport.close_peer(peer, "contacto bloqueado")
    container.obs.event("contact.blocked", peer=peer)
    return {"status": "blocked", "peer": peer}


@router.post("/connections/{peer}/unblock")
def unblock_connection(request: Request, peer: str) -> dict:
    container = _c(request)
    container.social.unblock(peer)
    return {"status": "unblocked", "peer": peer}


@router.delete("/connections/{peer}")
def remove_connection(request: Request, peer: str) -> dict:
    container = _c(request)
    container.social.remove(peer)
    return {"removed": peer}


@router.get("/capabilities/{peer}")
def peer_capabilities(request: Request, peer: str) -> dict:
    container = _c(request)
    relationship = container.social.get(peer)
    if relationship is None:
        raise NotFound(f"par {peer} desconocido")
    return {
        "peer": peer,
        "state": relationship.state,
        "capabilities": container.social.capabilities(peer),
    }


def _resolve_profile(container: NodeContainer, reference: Any) -> dict:
    if isinstance(reference, dict) and reference.get("mur_id"):
        return reference
    mur_id = str(reference)
    relationship = container.social.get(mur_id)
    if relationship is None:
        raise NotFound(f"par {mur_id} desconocido para la presentación")
    profile = dict(relationship.peer_profile or {})
    profile.setdefault("mur_id", mur_id)
    if relationship.peer_ed25519_pub:
        profile.setdefault("public_key", relationship.peer_ed25519_pub)
    if relationship.peer_x25519_pub:
        profile.setdefault("public_key_x25519", relationship.peer_x25519_pub)
    return profile


@router.post("/presentations")
async def create_presentation(request: Request, payload: PresentationRequest) -> dict:
    container = _c(request)
    profile_a = _resolve_profile(container, payload.subject_a)
    profile_b = _resolve_profile(container, payload.subject_b)
    presentation = container.social.create_presentation(
        [profile_a, profile_b], payload.message
    )
    for subject, other in ((profile_a, profile_b), (profile_b, profile_a)):
        await container.transport.send(
            subject["mur_id"],
            MessageType.PRESENTATION,
            {
                "presentation_id": presentation.id,
                "presenter_profile": container.identity.public_profile(),
                "counterpart_profile": other,
                "message": payload.message,
            },
            expect_ack=False,
        )
    return {
        "presentation": {
            "id": presentation.id,
            "state": presentation.state,
            "message": presentation.message,
            "created_at": presentation.created_at,
        },
        "sent_to": [profile_a["mur_id"], profile_b["mur_id"]],
    }


@router.get("/presentations")
def list_presentations(request: Request) -> dict:
    container = _c(request)
    return {"presentations": container.social.list_presentations()}


@router.post("/presentations/{presentation_id}/respond")
def respond_presentation(request: Request, presentation_id: str, payload: PresentationResponse) -> dict:
    container = _c(request)
    presentation = container.social.respond_presentation(
        presentation_id, payload.accept
    )
    return {"presentation_id": presentation_id, "state": presentation.state}