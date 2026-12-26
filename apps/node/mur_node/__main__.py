"""CLI del nodo MUR: ``python -m mur_node``.

Ejemplo (tres instancias independientes):

    python -m mur_node --data-dir .\\data-node1 --port 8101 --name MUR-01 --capabilities translation,summarization
    python -m mur_node --data-dir .\\data-node2 --port 8102 --name MUR-02 --capabilities summarization,review
    python -m mur_node --data-dir .\\data-node3 --port 8103 --name MUR-03 --capabilities translation,review
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mur-node", description="Nodo MUR")
    parser.add_argument("--data-dir", default=None, help="directorio de datos de la instancia")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--name", default=None, help="nombre del MUR (si se omite, se genera)")
    parser.add_argument("--description", default=None)
    parser.add_argument("--capabilities", default=None, help="lista separada por comas")
    parser.add_argument("--interests", default=None, help="lista separada por comas")
    parser.add_argument("--token", default=None, help="token de la API REST")
    parser.add_argument("--no-mdns", action="store_true", help="desactiva el descubrimiento mDNS")
    parser.add_argument("--llm-planning", action="store_true", help="usa LLM para descomponer objetivos")
    args = parser.parse_args(argv)

    from mur_node.config import NodeConfig

    config = NodeConfig.from_env()
    if args.data_dir:
        config.data_dir = Path(args.data_dir).resolve()
    if args.host:
        config.host = args.host
    if args.port:
        config.port = args.port
    if args.name:
        config.name = args.name
    if args.description:
        config.description = args.description
    if args.capabilities:
        config.capabilities = [c.strip() for c in args.capabilities.split(",") if c.strip()]
    if args.interests:
        config.interests = [i.strip() for i in args.interests.split(",") if i.strip()]
    if args.token:
        config.api_token = args.token
    if args.no_mdns:
        config.mdns_enabled = False
    if args.llm_planning:
        config.llm_planning = True
    config.load_persistent()

    import uvicorn

    from mur_node.app import create_app
    from mur_node.container import NodeContainer

    container = NodeContainer(config)
    app = create_app(container)

    print("=" * 62)
    print(f"  MUR — {container.identity.profile.name} ({container.mur_id})")
    print(f"  API REST local : http://{config.host}:{config.port}/api")
    print(f"  WebSocket nodo : ws://{config.host}:{config.port}/ws/node")
    print(f"  Token API      : {container.api_token}")
    print(f"  (también en {config.token_file()})")
    print(f"  Data dir       : {config.data_dir}")
    print("=" * 62)

    try:
        uvicorn.run(app, host=config.host, port=config.port, log_level="warning")
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())