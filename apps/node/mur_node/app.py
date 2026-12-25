"""Aplicación FastAPI de un nodo MUR.

Expone:
- API REST local (protegida con token de instancia) para la PWA móvil.
- WebSocket ``/ws/node`` para comunicación entre nodos (handshake
  criptográfico de autenticación mutua; no usa el token REST).
- Archivos estáticos de la PWA si están compilados (demo de un solo
  contenedor).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from mur_kernel.errors import (
    BudgetExceeded,
    Conflict,
    GovernanceDenied,
    MurError,
    NotFound,
    PeerBlocked,
    ProtocolError,
    ProviderUnavailable,
    SecurityError,
)
from mur_node.auth import require_token
from mur_node.config import NodeConfig
from mur_node.container import REPO_ROOT, NodeContainer
from mur_transport.transport import DeliveryFailed

log = logging.getLogger("mur.node.app")

_STATUS_FOR = {
    NotFound: 404,
    Conflict: 409,
    GovernanceDenied: 403,
    PeerBlocked: 403,
    SecurityError: 400,
    ProtocolError: 400,
    BudgetExceeded: 402,
    ProviderUnavailable: 503,
}


class FastAPIWSAdapter:
    """Adaptador WebSocket de FastAPI a la interfaz WebSocketLike del transporte."""

    def __init__(self, websocket: WebSocket) -> None:
        self._ws = websocket

    async def send_text(self, data: str) -> None:
        await self._ws.send_text(data)

    async def receive_text(self) -> str:
        try:
            return await self._ws.receive_text()
        except WebSocketDisconnect as exc:
            raise ConnectionError("websocket cerrada por el par") from exc

    async def close(self, code: int = 1000) -> None:
        try:
            await self._ws.close(code)
        except Exception:  # noqa: BLE001
            pass


def create_app(container: NodeContainer | None = None) -> FastAPI:
    if container is None:
        container = NodeContainer(NodeConfig.from_env())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await container.start()
        try:
            yield
        finally:
            await container.stop()

    app = FastAPI(
        title="MUR Node",
        description="Nodo de la red MUR (Módulos Ubicuos de Red)",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in container.config.cors_origins.split(",")],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(MurError)
    async def mur_error_handler(_, exc: MurError):
        status = 400
        for exc_type, code in _STATUS_FOR.items():
            if isinstance(exc, exc_type):
                status = code
                break
        return JSONResponse(
            status_code=status,
            content={"error": type(exc).__name__, "detail": str(exc)},
        )

    # --- routers con token (algunas rutas son públicas por path) -----------
    from mur_node.api import build_routers

    for router in build_routers():
        app.include_router(router, dependencies=[Depends(require_token)])

    # --- WebSocket entre nodos (autenticación por handshake) ----------------
    @app.websocket("/ws/node")
    async def ws_node(websocket: WebSocket) -> None:
        await websocket.accept()
        adapter = FastAPIWSAdapter(websocket)
        try:
            await container.transport.handle_incoming_ws(adapter)
        except Exception:  # noqa: BLE001
            log.exception("error en el WebSocket de nodo")

    # --- PWA compilada (opcional, demo de un solo contenedor) ---------------
    web_dist = Path(
        container.config.__dict__.get("web_dist")
        or __import__("os").environ.get("MUR_WEB_DIST", "")
        or (REPO_ROOT / "apps" / "web" / "dist")
    )
    if web_dist.exists():
        app.mount("/", StaticFiles(directory=str(web_dist), html=True), name="web")

    return app