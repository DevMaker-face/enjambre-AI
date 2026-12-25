"""Protocolos (interfaces) que los servicios usan sin depender de implements concretos.

Permite la inversión de dependencias: los paquetes de dominio reciben
abstracciones y mur_node inyecta las implementaciones reales.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class LocalIdentity(Protocol):
    """Identidad local mínima que necesitan los servicios (firma y anuncios)."""

    @property
    def mur_id(self) -> str: ...

    @property
    def ed25519_public_b64(self) -> str: ...

    @property
    def x25519_public_b64(self) -> str: ...

    def sign(self, data: bytes) -> bytes: ...


@runtime_checkable
class EventSink(Protocol):
    """Destino de eventos de actividad/incidentes (lo implementa observability)."""

    def event(self, kind: str, actor: str = "", peer: str = "", **detail) -> None: ...

    def incident(
        self, category: str, severity: str, detail: dict, actor: str = ""
    ) -> None: ...