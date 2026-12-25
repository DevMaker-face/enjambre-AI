"""Jerarquía de errores de MUR."""


class MurError(Exception):
    """Error base de todos los subsistemas MUR."""


class SecurityError(MurError):
    """Fallo de autenticación, integridad o política de seguridad."""


class ProtocolError(MurError):
    """Mensaje o frame de protocolo inválido."""


class GovernanceDenied(MurError):
    """Una acción fue denegada por las políticas de gobernanza."""


class BudgetExceeded(MurError):
    """Se superó un presupuesto operativo."""


class UnknownPeer(MurError):
    """El par solicitada no es conocida por este MUR."""


class PeerBlocked(MurError):
    """El par está bloqueado; prevalece sobre cualquier otra interacción."""


class Conflict(MurError):
    """Conflicto de estado (p. ej. relación en estado inesperado)."""


class NotFound(MurError):
    """Recurso inexistente."""


class TaskExpired(MurError):
    """Una tarea superó su fecha límite."""


class ProviderUnavailable(MurError):
    """Ningún proveedor/modelo disponible satisface la solicitud."""