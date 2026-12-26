"""Autenticación de la API REST local (Bearer token por instancia)."""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request

# Rutas públicas (salud, QR de configuración y WebSocket con handshake)
PUBLIC_PATHS = frozenset({"/api/system/health", "/api/system/qr-config", "/api/system/qr"})


async def require_token(request: Request) -> None:
    """Dependency de FastAPI: exige el token de la instancia."""
    if request.url.path in PUBLIC_PATHS:
        return
    container = request.app.state.container
    auth_header = request.headers.get("authorization", "")
    token = ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    expected = container.api_token
    if not expected or not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="token de API inválido o ausente")