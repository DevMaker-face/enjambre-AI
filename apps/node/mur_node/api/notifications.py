"""Rutas de notificaciones y preferencias de usuario."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from mur_node.container import NodeContainer
from mur_notifications.models import DEFAULT_PREFERENCES

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _c(request: Request) -> NodeContainer:
    return request.app.state.container


class NotificationCreate(BaseModel):
    category: str
    title: str
    body: str = ""
    source_mur_id: str = ""
    source_type: str = ""
    source_id: str = ""
    priority: str = "normal"
    audible: bool = False
    expires_in_hours: int | None = None


class PreferenceUpdate(BaseModel):
    key: str
    value: str


# ============================================================================
# Rutas estáticas (antes de las con parámetros)
# ============================================================================

@router.get("")
def list_notifications(
    request: Request,
    state: str | None = None,
    category: str | None = None,
    include_dismissed: bool = False,
    limit: int = 100,
) -> dict:
    container = _c(request)
    return {
        "notifications": container.notification_service.list_notifications(
            state=state,
            category=category,
            include_dismissed=include_dismissed,
            limit=limit,
        )
    }


@router.get("/unread/count")
def count_unread(request: Request) -> dict:
    container = _c(request)
    return {"count": container.notification_service.count_unread()}


@router.post("")
def create_notification(request: Request, payload: NotificationCreate) -> dict:
    container = _c(request)
    n = container.notification_service.create_notification(
        category=payload.category,
        title=payload.title,
        body=payload.body,
        source_mur_id=payload.source_mur_id,
        source_type=payload.source_type,
        source_id=payload.source_id,
        priority=payload.priority,
        audible=payload.audible,
        expires_in_hours=payload.expires_in_hours,
    )
    if n is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="notificación desactivada por preferencias")
    return n


@router.get("/preferences")
def list_preferences(request: Request) -> dict:
    container = _c(request)
    prefs = {}
    # Primero incluir todos los valores por defecto
    prefs.update(DEFAULT_PREFERENCES)
    # Luego sobrescribir con valores en caché (persistidos en DB)
    if container.notification_service._pref_cache:
        prefs.update(container.notification_service._pref_cache)
    return {"preferences": prefs}


@router.post("/preferences")
def set_preference(request: Request, payload: PreferenceUpdate) -> dict:
    container = _c(request)
    container.notification_service.set_preference(payload.key, payload.value)
    return {"key": payload.key, "value": payload.value}


@router.post("/dismiss/selective")
def dismiss_selective(request: Request, notification_ids: list[str]) -> dict:
    container = _c(request)
    return {
        "dismissed": container.notification_service.dismiss_selective(notification_ids)
    }


@router.post("/dismiss/all")
def dismiss_all(request: Request) -> dict:
    container = _c(request)
    return {"dismissed": container.notification_service.dismiss_all()}


@router.post("/expire")
def expire_notifications(request: Request) -> dict:
    container = _c(request)
    return {"expired": container.notification_service.expire_notifications()}


# ============================================================================
# Rutas con parámetro {notification_id} (después de estáticas)
# ============================================================================

@router.get("/{notification_id}")
def get_notification(request: Request, notification_id: str) -> dict:
    container = _c(request)
    n = container.notification_service.get_notification(notification_id)
    if n is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="notificación no encontrada")
    return n


@router.post("/{notification_id}/read")
def mark_read(request: Request, notification_id: str) -> dict:
    container = _c(request)
    return container.notification_service.mark_read(notification_id)


@router.post("/{notification_id}/dismiss")
def dismiss(request: Request, notification_id: str) -> dict:
    container = _c(request)
    return container.notification_service.dismiss(notification_id)


@router.post("/{notification_id}/silence")
def silence(request: Request, notification_id: str) -> dict:
    container = _c(request)
    return container.notification_service.silence(notification_id)


@router.post("/{notification_id}/archive")
def archive(request: Request, notification_id: str) -> dict:
    container = _c(request)
    return container.notification_service.archive(notification_id)