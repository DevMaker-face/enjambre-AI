"""Servicio de señalización OPCIONAL de MUR (experimental, fuera del alcance del MVP).

Reenvía frames entre nodos identificados por ``mur_id`` a través de
conexiones WebSocket persistentes. Garantías y límites:

- NO administra identidades privadas, NO almacena memorias, NO decide
  relaciones sociales y NO controla tareas cognitivas.
- NO tiene acceso al contenido descifrado: el tráfico entre nodos está
  cifrado extremo a extremo (AEAD); por esta señalización solo pasan
  frames cifrados y los frames públicos de handshake (claves públicas y
  firmas, que no son contenido sensible).
- NO registra direcciones IP como prueba de identidad: los endpoints
  publicados son declarativos y se verifican criptográficamente en el
  handshake MUR-HS-V2.
- El MVP funciona en red local SIN este servicio. La conectividad remota
  más allá de la LAN requiere NAT traversal (STUN), relay (TURN) y TLS
  adicionales (ver docs/SECURITY.md). Un WebSocket no es una solución
  automática de conectividad P2P universal.

Uso (desarrollo):
    uvicorn server:app --port 8200

Variables de entorno:
    MUR_SIGNALING_HOST  host de escucha (default 0.0.0.0)
    MUR_SIGNALING_PORT  puerto de escucha (default 8200)
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

log = logging.getLogger("mur.signaling")

app = FastAPI(title="MUR signaling (opcional)", version="0.2.0")

HOST = os.environ.get("MUR_SIGNALING_HOST", "0.0.0.0")
PORT = int(os.environ.get("MUR_SIGNALING_PORT", "8200"))

# mur_id -> lista de sockets conectados de ese nodo
_clients: dict[str, list[WebSocket]] = {}
# mur_id -> endpoint WS declarado por el nodo (declarativo, no verificado)
_endpoints: dict[str, str] = {}


@app.get("/health")
async def health() -> dict[str, Any]:
    """Estado del servicio de señalización."""
    return {
        "status": "ok",
        "connected_nodes": sorted(_clients.keys()),
        "node_count": len(_clients),
        "version": "0.2.0",
    }


@app.get("/nodes")
async def list_nodes() -> dict[str, Any]:
    """Lista los nodos conectados y sus endpoints declarados.

    Los endpoints son autodeclarados y NO se usan como prueba de identidad.
    La verificación criptográfica ocurre en el handshake MUR-HS-V2.
    """
    return {
        "nodes": [
            {
                "mur_id": mid,
                "endpoint": _endpoints.get(mid, ""),
                "connections": len(_clients.get(mid, [])),
            }
            for mid in sorted(_clients.keys())
        ]
    }


@app.websocket("/signal/{mur_id}")
async def signal(websocket: WebSocket, mur_id: str) -> None:
    """Registra el nodo ``mur_id`` y reenvía frames hacia otros nodos.

    Formato de reenvío (frame JSON ya cifrado o de handshake):
        {"to": "<mur_id_destino>", "frame": {...}}
    El servidor no interpreta ``frame``: lo reenvía tal cual.

    El nodo puede declarar su endpoint WS enviando:
        {"to": "__register_endpoint__", "frame": {"endpoint": "ws://host:puerto/ws/node"}}
    """
    await websocket.accept()
    _clients.setdefault(mur_id, []).append(websocket)
    log.info("nodo conectado: %s", mur_id)
    try:
        while True:
            try:
                raw = await asyncio_wait_for(websocket.receive_text(), 30.0)
            except (ConnectionError, OSError):
                break
            except asyncio.TimeoutError:
                # heartbeat: mantener conexión viva
                try:
                    await websocket.send_text(json.dumps({"t": "ping"}))
                except Exception:
                    break
                continue
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            target = message.get("to", "")
            frame = message.get("frame")
            # Registro de endpoint declarativo
            if target == "__register_endpoint__" and isinstance(frame, dict):
                ep = frame.get("endpoint", "")
                if ep:
                    _endpoints[mur_id] = ep
                    log.info("endpoint registrado para %s: %s", mur_id, ep)
                continue
            if not target or frame is None:
                continue
            for socket in list(_clients.get(target, [])):
                if socket is websocket:
                    continue
                try:
                    await socket.send_text(
                        json.dumps({"from": mur_id, "frame": frame})
                    )
                except Exception:  # noqa: BLE001 - socket caído
                    pass
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        log.exception("error en la señalización de %s", mur_id)
    finally:
        sockets = _clients.get(mur_id, [])
        if websocket in sockets:
            sockets.remove(websocket)
        if not sockets:
            _clients.pop(mur_id, None)
            _endpoints.pop(mur_id, None)
        log.info("nodo desconectado: %s", mur_id)


# import local para evitar dependencia en nivel de módulo si fastapi falta
import asyncio  # noqa: E402


def asyncio_wait_for(coro, timeout):
    return asyncio.wait_for(coro, timeout)
