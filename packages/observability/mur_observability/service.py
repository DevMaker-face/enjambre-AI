"""Servicio de observabilidad: eventos de actividad, incidentes y métricas."""

import threading
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.ids import new_uuid
from mur_kernel.db import UnitOfWork
from mur_kernel.events import EventBus
from mur_observability.models import ActivityEvent, Incident

TOPIC_ACTIVITY = "activity"
TOPIC_INCIDENT = "incident"


class MetricsRegistry:
    """Contadores en memoria (instantáneos para /api/metrics)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}

    def increment(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + value

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counters)


class ObservabilityService:
    """Registra actividad, incidentes y métricas de la instancia."""

    def __init__(self, uow: UnitOfWork, bus: EventBus, mur_id: str = "") -> None:
        self._uow = uow
        self._bus = bus
        self._mur_id = mur_id
        self.metrics = MetricsRegistry()

    # -- actividad ------------------------------------------------------
    def event(self, kind: str, actor: str = "", peer: str = "", **detail: Any) -> None:
        record = ActivityEvent(
            id=new_uuid(),
            ts=iso(utcnow()),
            kind=kind,
            actor=actor or self._mur_id,
            peer=peer,
            detail=detail,
        )
        with self._uow.session() as session:
            session.add(record)
        self._bus.publish(TOPIC_ACTIVITY, {"kind": kind, "peer": peer, **detail})
        self.metrics.increment(f"activity.{kind}")

    def recent_events(self, limit: int = 50, kind: str | None = None) -> list[dict]:
        with self._uow.session() as session:
            query = session.query(ActivityEvent)
            if kind:
                query = query.filter(ActivityEvent.kind == kind)
            rows = (
                query.order_by(ActivityEvent.ts.desc()).limit(limit).all()
            )
            return [self._event_to_dict(row) for row in rows]

    @staticmethod
    def _event_to_dict(row: ActivityEvent) -> dict:
        return {
            "id": row.id,
            "ts": row.ts,
            "kind": row.kind,
            "actor": row.actor,
            "peer": row.peer,
            "detail": row.detail or {},
        }

    # -- incidentes -----------------------------------------------------
    def incident(
        self,
        category: str,
        severity: str,
        detail: dict,
        actor: str = "",
    ) -> None:
        record = Incident(
            id=new_uuid(),
            ts=iso(utcnow()),
            category=category,
            severity=severity,
            actor=actor or self._mur_id,
            detail=detail,
        )
        with self._uow.session() as session:
            session.add(record)
        self._bus.publish(TOPIC_INCIDENT, {"category": category, "severity": severity})
        self.metrics.increment(f"incident.{category}.{severity}")

    def recent_incidents(self, limit: int = 50) -> list[dict]:
        with self._uow.session() as session:
            rows = session.query(Incident).order_by(Incident.ts.desc()).limit(limit).all()
            return [
                {
                    "id": row.id,
                    "ts": row.ts,
                    "category": row.category,
                    "severity": row.severity,
                    "actor": row.actor,
                    "detail": row.detail or {},
                }
                for row in rows
            ]