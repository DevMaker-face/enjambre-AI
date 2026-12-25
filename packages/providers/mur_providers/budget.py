"""Contabilidad de presupuestos operativos.

Unidades de costo por tarea y tope diario por MUR. El consumo se registra
en ``provider_usage`` y se consulta antes de cada ejecución (gasto
preventivo) para no exceder nunca los límites.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.ids import new_uuid
from mur_providers.models import UsageRecord


class BudgetService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    def record(
        self,
        provider_name: str,
        model: str,
        task_id: str,
        units: int,
        ok: bool,
        latency_ms: int = 0,
        error: str = "",
    ) -> None:
        record = UsageRecord(
            id=new_uuid(),
            ts=iso(utcnow()),
            provider_name=provider_name,
            model=model,
            task_id=task_id,
            units=int(units),
            ok=ok,
            latency_ms=int(latency_ms),
            error=error[:500],
        )
        with self._uow.session() as session:
            session.add(record)

    def daily_spent(self) -> int:
        """Unidades consumidas desde el inicio del día UTC actual."""
        cutoff = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        with self._uow.session() as session:
            rows = session.query(UsageRecord).all()
            return sum(
                row.units
                for row in rows
                if row.ok and row.ts >= iso(cutoff)
            )

    def task_spent(self, task_id: str) -> int:
        with self._uow.session() as session:
            rows = (
                session.query(UsageRecord)
                .filter(UsageRecord.task_id == task_id)
                .all()
            )
            return sum(row.units for row in rows if row.ok)

    def remaining_daily(self, daily_budget: int) -> int:
        return max(0, daily_budget - self.daily_spent())

    def recent_usage(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = (
                session.query(UsageRecord)
                .order_by(UsageRecord.ts.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "ts": row.ts,
                    "provider": row.provider_name,
                    "model": row.model,
                    "task_id": row.task_id,
                    "units": row.units,
                    "ok": row.ok,
                    "latency_ms": row.latency_ms,
                    "error": row.error,
                }
                for row in rows
            ]