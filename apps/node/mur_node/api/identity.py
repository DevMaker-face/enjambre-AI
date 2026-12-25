"""Rutas de identidad: perfil, exportación e importación cifrada."""

from __future__ import annotations

import base64

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel

from mur_kernel.ids import fingerprint
from mur_node.container import NodeContainer

router = APIRouter(prefix="/api/identity", tags=["identity"])


def _c(request) -> NodeContainer:
    return request.app.state.container


class IdentityUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    capabilities: list[str] | None = None
    interests: list[str] | None = None
    availability: str | None = None


class ExportRequest(BaseModel):
    passphrase: str


class ImportRequest(BaseModel):
    archive_b64: str
    passphrase: str


@router.get("")
def get_identity(request: Request) -> dict:
    container = _c(request)
    profile = container.identity.public_profile()
    return {
        "profile": profile,
        "mur_id": container.mur_id,
        "fingerprint": fingerprint(profile["public_key"], 12),
        "ws_endpoint": container.config.ws_endpoint,
    }


@router.patch("")
def update_identity(request: Request, update: IdentityUpdate) -> dict:
    container = _c(request)
    changes = update.model_dump(exclude_none=True)
    if not changes:
        return get_identity(request)
    container.identity_store.update_profile(container.identity, **changes)
    # persiste también en la configuración del nodo
    for field_name in ("name", "description", "capabilities", "interests"):
        if field_name in changes:
            setattr(container.config, field_name, changes[field_name])
    container.config.save_persistent()
    container.obs.event("identity.updated", fields=sorted(changes.keys()))
    return get_identity(request)


@router.post("/export")
def export_identity(request: Request, payload: ExportRequest) -> Response:
    container = _c(request)
    archive = container.identity_store.export_archive(
        container.identity, payload.passphrase
    )
    container.obs.event("identity.exported")
    return Response(
        content=archive,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="mur-identity.murkey"'
        },
    )


@router.post("/import")
def import_identity(request: Request, payload: ImportRequest) -> dict:
    container = _c(request)
    try:
        archive = base64.b64decode(payload.archive_b64)
    except Exception as exc:  # noqa: BLE001
        from mur_kernel.errors import ProtocolError

        raise ProtocolError("archive_b64 no es base64 válido") from exc
    identity = container.identity_store.import_archive(archive, payload.passphrase)
    container.obs.event("identity.imported", mur_id=identity.mur_id)
    return {
        "identity": identity.public_profile(),
        "note": "identidad importada; reinicie el nodo para que el transporte use las nuevas claves",
    }