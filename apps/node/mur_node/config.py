"""Configuración de la instancia del nodo (env + archivo local persistente)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from mur_kernel.config import load_json, save_json_atomic

CONFIG_FILE = "node_config.json"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_list(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class NodeConfig:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8101
    api_token: str = ""
    mdns_enabled: bool = True
    name: str = ""
    description: str = ""
    capabilities: list[str] = field(default_factory=list)
    interests: list[str] = field(default_factory=list)
    llm_planning: bool = False
    endpoint: str = ""  # endpoint ws público anunciado (opcional; si va vacío se deriva de host:port)
    cors_origins: str = "*"

    @classmethod
    def from_env(cls) -> "NodeConfig":
        data_dir = Path(os.environ.get("MUR_DATA_DIR", "./data-node1")).resolve()
        return cls(
            data_dir=data_dir,
            host=os.environ.get("MUR_HOST", "127.0.0.1"),
            port=int(os.environ.get("MUR_PORT", "8101")),
            api_token=os.environ.get("MUR_API_TOKEN", ""),
            mdns_enabled=_env_bool("MUR_MDNS_ENABLED", True),
            name=os.environ.get("MUR_NAME", ""),
            description=os.environ.get("MUR_DESCRIPTION", ""),
            capabilities=_env_list("MUR_CAPABILITIES"),
            interests=_env_list("MUR_INTERESTS"),
            llm_planning=_env_bool("MUR_LLM_PLANNING", False),
            endpoint=os.environ.get("MUR_ENDPOINT", ""),
            cors_origins=os.environ.get("MUR_CORS_ORIGINS", "*"),
        )

    def load_persistent(self) -> None:
        """Combina el archivo node_config.json del data_dir (sin pisar env)."""
        data = load_json(self.data_dir / CONFIG_FILE, default=None)
        if not isinstance(data, dict):
            return
        if not self.name and data.get("name"):
            self.name = str(data["name"])
        if not self.description and data.get("description"):
            self.description = str(data["description"])
        if not self.capabilities and data.get("capabilities"):
            self.capabilities = list(data["capabilities"])
        if not self.interests and data.get("interests"):
            self.interests = list(data["interests"])
        if data.get("llm_planning") and not self.llm_planning:
            self.llm_planning = True
        if not self.endpoint and data.get("endpoint"):
            self.endpoint = str(data["endpoint"])

    def save_persistent(self) -> None:
        save_json_atomic(
            self.data_dir / CONFIG_FILE,
            {
                "name": self.name,
                "description": self.description,
                "capabilities": self.capabilities,
                "interests": self.interests,
                "llm_planning": self.llm_planning,
                "endpoint": self.endpoint,
            },
        )

    @property
    def ws_endpoint(self) -> str:
        """Endpoint WebSocket de este nodo para anuncios e invitaciones."""
        if self.endpoint:
            return self.endpoint
        return f"ws://{self.host}:{self.port}/ws/node"

    def token_file(self) -> Path:
        return self.data_dir / "api_token"