"""Reloj y formateo de fechas UTC."""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Fecha/hora actual en UTC (aware)."""
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    """Serializa a ISO-8601 con sufijo Z."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    """Analiza ISO-8601 (acepta 'Z' y offsets); devuelve UTC aware."""
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)