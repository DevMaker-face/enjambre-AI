"""Repositorio del historial de mensajes."""

from __future__ import annotations

from typing import Any

from mur_kernel.db import UnitOfWork
from mur_transport.messages import Envelope, MessageType
from mur_transport.models import DIRECTION_IN, DIRECTION_OUT, MessageRecord


class MessageStore:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    def save(self, envelope: Envelope, peer_mur_id: str, direction: str, delivered: bool = True) -> None:
        record = MessageRecord(
            id=envelope.id,
            conv_id=envelope.conv_id or "",
            peer_mur_id=peer_mur_id,
            direction=direction,
            msg_type=str(envelope.type),
            text=str(envelope.payload.get("text", ""))[:4000]
            if envelope.type == MessageType.MESSAGE
            else "",
            payload=envelope.payload if envelope.type != MessageType.MESSAGE else {},
            ts=envelope.ts,
            delivered=delivered,
        )
        with self._uow.session() as session:
            if session.get(MessageRecord, envelope.id) is None:
                session.add(record)

    def list(
        self, peer_mur_id: str | None = None, conv_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            query = session.query(MessageRecord)
            if peer_mur_id:
                query = query.filter(MessageRecord.peer_mur_id == peer_mur_id)
            if conv_id:
                query = query.filter(MessageRecord.conv_id == conv_id)
            rows = query.order_by(MessageRecord.ts.asc()).limit(limit).all()
            return [
                {
                    "id": row.id,
                    "conv_id": row.conv_id,
                    "peer_mur_id": row.peer_mur_id,
                    "direction": row.direction,
                    "type": row.msg_type,
                    "text": row.text,
                    "ts": row.ts,
                    "delivered": row.delivered,
                }
                for row in rows
            ]

    def prune(self, keep: int = 5000, max_age_days: float = 30.0) -> int:
        """Poda el historial: conserva las ``keep`` mensajes más recientes
        y elimina los más antiguos que ``max_age_days``."""
        from datetime import timedelta

        from mur_kernel.clock import parse_iso, utcnow

        cutoff = utcnow() - timedelta(days=max_age_days)
        removed = 0
        with self._uow.session() as session:
            rows = session.query(MessageRecord).order_by(MessageRecord.ts.desc()).all()
            for index, row in enumerate(rows):
                if index < keep:
                    continue
                try:
                    ts = parse_iso(row.ts)
                except ValueError:
                    ts = cutoff
                if ts < cutoff:
                    session.delete(row)
                    removed += 1
        return removed

    def conversations(self) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = session.query(MessageRecord).all()
            by_conv: dict[str, dict[str, Any]] = {}
            for row in rows:
                key = row.conv_id or row.peer_mur_id
                entry = by_conv.setdefault(
                    key,
                    {"conv_id": row.conv_id, "peer_mur_id": row.peer_mur_id, "count": 0, "last_ts": ""},
                )
                entry["count"] += 1
                entry["last_ts"] = max(entry["last_ts"], row.ts)
            return sorted(by_conv.values(), key=lambda item: item["last_ts"], reverse=True)