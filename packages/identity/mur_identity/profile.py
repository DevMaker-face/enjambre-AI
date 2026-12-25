"""Perfil público del MUR (forma de anuncio e intercambio)."""

from dataclasses import dataclass, field
from typing import Any

from mur_kernel.clock import iso, utcnow

PROTOCOL_VERSION = "1.0"
AVAILABILITY_ONLINE = "ONLINE"
AVAILABILITY_OFFLINE = "OFFLINE"

DEFAULT_DESCRIPTION = "Entidad inteligente autónoma"


@dataclass
class MurProfile:
    """Perfil del MUR; los campos privados del usuario nunca se incluyen."""

    mur_id: str
    name: str
    description: str
    public_key_ed25519: str  # base64 de la clave de firma (32 bytes raw)
    public_key_x25519: str  # base64 de la clave de acuerdo (32 bytes raw)
    capabilities: list[str] = field(default_factory=list)
    interests: list[str] = field(default_factory=list)
    availability: str = AVAILABILITY_ONLINE
    protocol_version: str = PROTOCOL_VERSION
    created_at: str = field(default_factory=lambda: iso(utcnow()))
    updated_at: str = field(default_factory=lambda: iso(utcnow()))

    def to_dict(self) -> dict[str, Any]:
        """Formato de anuncio (contrato del protocolo, versión 1.0)."""
        return {
            "mur_id": self.mur_id,
            "name": self.name,
            "description": self.description,
            "public_key": self.public_key_ed25519,
            "public_key_x25519": self.public_key_x25519,
            "capabilities": list(self.capabilities),
            "interests": list(self.interests),
            "availability": self.availability,
            "protocol_version": self.protocol_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MurProfile":
        return cls(
            mur_id=data["mur_id"],
            name=data.get("name", ""),
            description=data.get("description", DEFAULT_DESCRIPTION),
            public_key_ed25519=data["public_key"],
            public_key_x25519=data.get(
                "public_key_x25519", data["public_key"]  # nodos antiguos: misma clave
            ),
            capabilities=list(data.get("capabilities", [])),
            interests=list(data.get("interests", [])),
            availability=data.get("availability", AVAILABILITY_ONLINE),
            protocol_version=data.get("protocol_version", PROTOCOL_VERSION),
            created_at=data.get("created_at", iso(utcnow())),
            updated_at=data.get("updated_at", iso(utcnow())),
        )