"""Rutas de sistema: salud (pública), métricas, actividad e incidentes."""

from __future__ import annotations

import base64
import io
import time
from html import escape
from pathlib import Path

import qrcode
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from mur_kernel.ids import fingerprint
from mur_node.container import NodeContainer
from mur_node.netinfo import lan_ip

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


def _qr_info(request: Request) -> dict:
    """Datos del QR de configuración del nodo para la app móvil.

    El QR codifica una URL ``mur://config`` con:
      - url: base de la API REST del nodo (p. ej. http://192.168.1.40:8101)
      - token: token de acceso del nodo (0600, generado en el primer arranque)
      - name: nombre legible del nodo

    La app móvil escanea este QR y se configura automáticamente sin escribir
    el token a mano.
    """
    container = _c(request)
    # IP real de la LAN (no 0.0.0.0, no VPN, no loopback) para que el móvil
    # u otro nodo pueda conectarse.
    host = container.config.host
    if host in ("0.0.0.0", "::", ""):
        host = lan_ip()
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
    return {
        "mur_id": container.mur_id,
        "name": container.identity.profile.name,
        "url": container.config.ws_endpoint.rstrip("/ws/node"),
        "token": container.api_token,
        "config_url": config_url,
        "qr_base64": f"data:image/png;base64,{qr_base64}",
    }


@router.get("/qr-config")
def qr_config(request: Request) -> JSONResponse:
    """QR de configuración del nodo en JSON (imagen PNG en base64 + datos)."""
    return JSONResponse(_qr_info(request))


@router.get("/qr")
def qr_page(request: Request) -> Response:
    """Sirve una página HTML simple que muestra el QR grande del nodo.

    Se accede sin token para permitir el escaneo desde otro móvil antes de
    configurar la app. Si ``static/qr.html`` no está empaquetado (APK con
    Chaquopy) se genera una página mínima con el QR ya calculado en servidor.
    """
    html_path = Path(__file__).resolve().parents[1] / "static" / "qr.html"
    if html_path.is_file():
        return FileResponse(html_path, media_type="text/html")
    datos = _qr_info(request)
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>MUR · Código QR del nodo</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
         background: #0b1020; color: #e2e8f0;
         font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  .card {{ background: #111827; border: 1px solid #374151; border-radius: 16px;
          padding: 24px; max-width: 420px; width: calc(100% - 32px); text-align: center; }}
  h1 {{ font-size: 1.4rem; margin: 0 0 6px; color: #fbbf24; }}
  p {{ margin: 6px 0; font-size: 0.85rem; color: #9ca3af; }}
  img {{ width: 100%; max-width: 320px; border-radius: 12px; background: #fff; padding: 8px; margin: 12px 0; }}
  code {{ color: #22d3ee; font-size: 0.75rem; word-break: break-all; }}
</style>
</head>
<body>
  <div class="card">
    <h1>{escape(datos["name"])}</h1>
    <p>Escanea este código con la app MUR para conectarte a este nodo</p>
    <img src="{datos["qr_base64"]}" alt="Código QR de configuración del nodo MUR">
    <p><code>{escape(datos["config_url"].split("token=")[0])}token=…</code></p>
    <p>{escape(datos["mur_id"])}</p>
  </div>
</body>
</html>"""
    return HTMLResponse(html)