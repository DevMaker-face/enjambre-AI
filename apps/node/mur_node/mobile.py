"""Arranque embebido del nodo MUR dentro del APK Android (Chaquopy).

La app móvil puede ser **nodo** además de cliente: el mismo paquete
``mur_node`` corre en CPython embebido (Chaquopy) y sirve la API REST y el
WebSocket ``/ws/node`` en la Wi-Fi local. La PWA de la app se conecta a
``http://127.0.0.1:<puerto>`` y otros nodos de la red a
``ws://<ip-lan>:<puerto>/ws/node``.

Este módulo no importa nada de Android: expone funciones ``*_json`` para la
capa Java/Kotlin (que parsea el JSON) y versiones Python para pruebas.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any

from mur_node.netinfo import lan_ip

_cerrojo = threading.Lock()
_estado: dict[str, Any] = {
    "activo": False,
    "estado": "detenido",
    "iniciando": False,
    "error": "",
}
_servidor: Any = None
_hilo: threading.Thread | None = None
_deteniendo = False


def estado() -> dict[str, Any]:
    """Estado actual del nodo embebido (dict seguro para serializar)."""
    with _cerrojo:
        datos = dict(_estado)
    datos.setdefault("activo", False)
    datos.setdefault("iniciando", datos.get("estado") == "iniciando")
    return datos


def _fallo(mensaje: str) -> None:
    with _cerrojo:
        _estado.update(
            {
                "activo": False,
                "estado": "error",
                "iniciando": False,
                "error": mensaje,
            }
        )


def iniciar(
    data_dir: str,
    host: str = "0.0.0.0",
    port: int = 8101,
    name: str = "",
    token: str = "",
    capabilities: str = "",
    description: str = "",
) -> dict[str, Any]:
    """Arranca el nodo (idempotente). Devuelve el estado actualizado.

    - ``data_dir``: directorio privado de la app donde viven identidad, BD y token.
    - ``host``/``port``: bind del servidor HTTP+WS (0.0.0.0 para la LAN).
    - ``name``/``capabilities``/``description``/``token``: opcionales; si van
      vacíos se reutilizan los persistidos en ``data_dir`` (o se generan).
    """
    global _servidor, _hilo, _deteniendo

    with _cerrojo:
        if _estado.get("estado") in ("activo", "iniciando"):
            return dict(_estado)
        _estado.clear()
        _estado.update({"activo": False, "estado": "iniciando", "iniciando": True, "error": ""})

    try:
        import uvicorn

        from mur_node.app import create_app
        from mur_node.config import NodeConfig
        from mur_node.container import NodeContainer

        config = NodeConfig.from_env()
        config.data_dir = Path(data_dir)
        config.host = host or "0.0.0.0"
        config.port = int(port)
        config.mdns_enabled = False  # mDNS no es fiable en Android sin MulticastLock
        config.cors_origins = "*"
        if name:
            config.name = name
        if description:
            config.description = description
        if capabilities:
            config.capabilities = [c.strip() for c in capabilities.split(",") if c.strip()]
        if token:
            config.api_token = token
        config.load_persistent()

        ip = lan_ip()
        config.endpoint = f"ws://{ip}:{config.port}/ws/node"
        contenedor = NodeContainer(config)
        if not config.name:
            config.name = contenedor.identity.profile.name
        config.save_persistent()
        app = create_app(contenedor)
        uvicorn_config = uvicorn.Config(
            app,
            host=config.host,
            port=config.port,
            log_config=None,
            access_log=False,
            lifespan="on",
            loop="asyncio",
            http="h11",
            ws="auto",
        )
        servidor = uvicorn.Server(uvicorn_config)
        _deteniendo = False

        def _servir() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(servidor.serve())
            except BaseException as exc:  # noqa: BLE001 - se reporta al estado
                if not _deteniendo:
                    _fallo(f"el servidor del nodo se detuvo: {exc}")
            finally:
                try:
                    loop.close()
                except Exception:  # noqa: BLE001
                    pass

        hilo = threading.Thread(target=_servir, name="mur-node-server", daemon=True)
        hilo.start()

        limite = time.monotonic() + 30.0
        while time.monotonic() < limite:
            if getattr(servidor, "started", False):
                break
            if not hilo.is_alive():
                break
            time.sleep(0.05)

        if not getattr(servidor, "started", False):
            servidor.should_exit = True
            with _cerrojo:
                error = _estado.get("error") or "el nodo no llegó a iniciar"
            _fallo(error)
            return estado()

        _servidor = servidor
        _hilo = hilo
        with _cerrojo:
            _estado.update(
                {
                    "activo": True,
                    "estado": "activo",
                    "iniciando": False,
                    "error": "",
                    "host": config.host,
                    "puerto": config.port,
                    "ip": ip,
                    "url": f"http://127.0.0.1:{config.port}",
                    "lan_url": f"http://{ip}:{config.port}",
                    "ws_endpoint": config.endpoint,
                    "token": contenedor.api_token,
                    "mur_id": contenedor.mur_id,
                    "nombre": contenedor.identity.profile.name,
                    "data_dir": str(config.data_dir),
                }
            )
        return estado()
    except BaseException as exc:  # noqa: BLE001 - incluye SystemExit de uvicorn
        _fallo(f"{type(exc).__name__}: {exc}")
        return estado()


def detener() -> dict[str, Any]:
    """Detiene el servidor del nodo embebido (si está activo)."""
    global _servidor, _hilo, _deteniendo

    with _cerrojo:
        servidor, hilo = _servidor, _hilo
        _servidor = None
        _hilo = None
        _deteniendo = True
        habia = _estado.get("estado") != "detenido"

    if servidor is not None:
        servidor.should_exit = True
        if hilo is not None and hilo.is_alive():
            hilo.join(timeout=10.0)

    if habia or servidor is not None:
        with _cerrojo:
            _estado.clear()
            _estado.update({"activo": False, "estado": "detenido", "iniciando": False, "error": ""})
    return estado()


# ------------------------------------------------------------------ puentes JSON
def estado_json() -> str:
    return json.dumps(estado(), ensure_ascii=False)


def iniciar_json(
    data_dir: str,
    host: str = "0.0.0.0",
    port: int = 8101,
    name: str = "",
    token: str = "",
    capabilities: str = "",
    description: str = "",
) -> str:
    return json.dumps(
        iniciar(data_dir, host, port, name, token, capabilities, description),
        ensure_ascii=False,
    )


def detener_json() -> str:
    return json.dumps(detener(), ensure_ascii=False)
