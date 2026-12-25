"""Servicio de señalización OPCIONAL de MUR (experimental, fuera del alcance del MVP).

Reenvía frames entre nodos identificados por ``mur_id`` a través de
conexiones WebSocket persistentes. Garantías y límites:

- NO administra identidades privadas, NO almacena memorias, NO decide
  relaciones sociales y NO controla tareas cognitivas.
- NO tiene acceso al contenido descifrado: el tráfico entre nodos está
  cifrado extremo a extremo (AEAD); por esta señalización solo pasan
  frames cifrados y los frames públicos de handshake (claves públicas y
  firmas, que no son contenido sensible).
- El MVP funciona en red local SIN este servicio. La conectividad remota
  más allá de la LAN requiere NAT traversal, TLS y disponibilidad
  adicionales (ver docs/SECURITY.md). Un WebSocket no es una solución
  automática de conectividad P2P universal.

Uso (desarrollo):
    uvicorn server:app --port 8200
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

log = logging.getLogger("mur.signaling")

app = FastAPI(title="MUR signaling (opcional)", version="0.1.0")

# mur_id -> conjunto de sockets conectados de ese nodo
_clients: dict[str, list[WebSocket]] = {}


@app.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "connected_nodes": sorted(_clients.keys())}


@app.websocket("/signal/{mur_id}")
async def signal(websocket: WebSocket, mur_id: str) -> None:
    """Registra el nodo ``mur_id`` y reenvía frames hacia otros nodos.

    Formato de reenvío (frame JSON ya cifrado o de handshake):
        {"to": "<mur_id_destino>", "frame": {...}}
    El servidor no interpreta ``frame``: lo reenvía tal cual.
    """
    await websocket.accept()
    _clients.setdefault(mur_id, []).append(websocket)
    log.info("nodo conectado: %s", mur_id)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue
            target = message.get("to", "")
            frame = message.get("frame")
            if not target or frame is None:
                continue
            for socket in list(_clients.get(target, [])):
                if socket is websocket:
                    continue
                try:
                    await socket.send_text(json.dumps({"from": mur_id, "frame": frame}))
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
        log.info("nodo desconectado: %s", mur_id)