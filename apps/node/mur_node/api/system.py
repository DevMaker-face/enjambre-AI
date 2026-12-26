"""Rutas de sistema: salud (pública), métricas, actividad e incidentes."""

from __future__ import annotations

import base64
import io
import time

import qrcode
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

from mur_kernel.ids import fingerprint
from mur_node.container import NodeContainer, REPO_ROOT

router = APIRouter(prefix="/api/system", tags=["system"])


def _c(request: Request) -> NodeContainer:
    return request.app.state.container


@router.get("/health")
def health(request: Request) -> dict:
    """Salud del nodo (ruta pública, sin datos sensibles)."""
    container = _c(request)
    return {
        "status": "ok",
        "mur_id": container.mur_id,
        "name": container.identity.profile.name,
        "identity_fingerprint": fingerprint(
            container.identity.public_profile()["public_key"], 12
        ),
        "protocol_version": "1.0",
        "node_version": "0.1.0",
        "uptime_s": round(time.monotonic() - container.started_at, 1),
    }


@router.get("/metrics")
def metrics(request: Request) -> dict:
    container = _c(request)
    return {
        "counters": container.obs.metrics.snapshot(),
        "connections": container.transport.connections_status(),
        "budget": {
            "daily_spent_units": container.budget.daily_spent(),
            "daily_budget_units": container.gov.policy().get("daily_budget_units"),
            "task_budget_units": container.gov.policy().get("task_budget_units"),
        },
        "provider_circuits": container.router.circuit_status(),
    }


@router.get("/activity")
def activity(request: Request, limit: int = 50) -> dict:
    container = _c(request)
    return {"events": container.obs.recent_events(limit=min(limit, 200))}


@router.get("/incidents")
def incidents(request: Request, limit: int = 50) -> dict:
    container = _c(request)
    return {"incidents": container.obs.recent_incidents(limit=min(limit, 200))}


@router.get("/qr-config")
def qr_config(request: Request) -> JSONResponse:
    """Devuelve un código QR con la configuración del nodo para escanear desde la app móvil.

    El QR codifica una URL ``mur://config`` con:
      - url: base de la API REST del nodo (p. ej. http://192.168.1.40:8101)
      - token: token de acceso del nodo (0600, generado en el primer arranque)
      - name: nombre legible del nodo

    La app móvil escanea este QR y se configura automáticamente sin escribir
    el token a mano.
    """
    container = _c(request)
    # Obtener la IP real de la LAN (no 0.0.0.0) para que el móvil pueda conectarse.
    host = container.config.host
    if host in ("0.0.0.0", "::"):
        try:
            import socket as _socket
            _s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
            _s.connect(("8.8.8.8", 80))
            host = _s.getsockname()[0]
            _s.close()
        except Exception:  # noqa: BLE001
            host = "127.0.0.1"
    base_url = f"http://{host}:{container.config.port}"
    config_url = (
        f"mur://config?url={base_url}"
        f"&token={container.api_token}"
        f"&name={container.identity.profile.name}"
    )
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(config_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    qr_base64 = base64.b64encode(buffer.getvalue()).decode("ascii")
    return JSONResponse(
        {
            "mur_id": container.mur_id,
            "name": container.identity.profile.name,
            "url": container.config.ws_endpoint.rstrip("/ws/node"),
            "token": container.api_token,
            "config_url": config_url,
            "qr_base64": f"data:image/png;base64,{qr_base64}",
        }
    )


@router.get("/qr", response_class=FileResponse)
def qr_page() -> FileResponse:
    """Sirve una página HTML simple que muestra el QR grande del nodo.

    Se accede sin token para permitir el escaneo desde el móvil antes de
    configurar la app. El QR se genera en el navegador con una librería
    ligera (no depende de nada instalado en el servidor).
    """
    html_path = REPO_ROOT / "apps" / "node" / "mur_node" / "static" / "qr.html"
    return FileResponse(html_path, media_type="text/html")