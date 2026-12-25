"""Repositorio de memoria: persistencia, búsqueda y filtrado por privacidad.

Búsqueda: FTS5 cuando está disponible (mecanismo estándar de SQLite); si
no, degradación a LIKE. La memoria privada NUNCA se expone en contextos
compartidos: los métodos que producen contenido compartible filtran
``privacy != PRIVATE`` de forma innegociable.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from mur_kernel.clock import iso, parse_iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import NotFound
from mur_kernel.ids import new_uuid
from mur_memory.models import (
    CATEGORIES,
    PRIVACY_LEVELS,
    PRIVACY_PRIVATE,
    MemoryRecord,
)


def _sanitize_fts_query(query: str) -> str:
    """Convierte texto libre en una expresión FTS5 segura (OR de tokens)."""
    tokens = re.findall(r"[\w]+", query, flags=re.UNICODE)
    tokens = [t for t in tokens if len(t) >= 2]
    if not tokens:
        return ""
    return " OR ".join(f'"{t}"' for t in tokens[:12])


class MemoryRepository:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._fts_ready = False

    # -- infraestructura de búsqueda ------------------------------------
    def _ensure_fts(self, session: Session) -> bool:
        """Crea la tabla FTS5 si el SQLite lo permite; devuelve si está activa."""
        if self._fts_ready:
            return True
        try:
            session.execute(
                text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts "
                    "USING fts5(search_text, memory_id UNINDEXED)"
                )
            )
            self._fts_ready = True
        except Exception:  # noqa: BLE001 - SQLite sin FTS5: degradar a LIKE
            self._fts_ready = False
        return self._fts_ready

    def _fts_index(self, session: Session, record: MemoryRecord) -> None:
        if not self._fts_ready:
            return
        session.execute(
            text("INSERT INTO memories_fts(search_text, memory_id) VALUES (:t, :id)"),
            {"t": f"{record.title} {record.text}", "id": record.id},
        )

    def _fts_remove(self, session: Session, memory_id: str) -> None:
        if not self._fts_ready:
            return
        session.execute(
            text("DELETE FROM memories_fts WHERE memory_id = :id"), {"id": memory_id}
        )

    # -- escritura --------------------------------------------------------
    def add(
        self,
        category: str,
        kind: str = "",
        title: str = "",
        body: dict | None = None,
        text_content: str = "",
        source_mur_id: str = "",
        privacy: str = PRIVACY_PRIVATE,
        retention: str = "FOREVER",
        expires_at: str | None = None,
        pinned: bool = False,
    ) -> MemoryRecord:
        if category not in CATEGORIES:
            raise ValueError(f"categoría desconocida: {category}")
        if privacy not in PRIVACY_LEVELS:
            raise ValueError(f"nivel de privacidad desconocido: {privacy}")
        record = MemoryRecord(
            id=new_uuid(),
            category=category,
            kind=kind,
            title=title[:200],
            body=body or {},
            text=text_content,
            source_mur_id=source_mur_id,
            privacy=privacy,
            retention=retention,
            created_at=iso(utcnow()),
            expires_at=expires_at,
            pinned=pinned,
        )
        with self._uow.session() as session:
            self._ensure_fts(session)
            session.add(record)
            self._fts_index(session, record)
        return record

    def delete(self, memory_id: str) -> None:
        with self._uow.session() as session:
            record = session.get(MemoryRecord, memory_id)
            if record is None:
                raise NotFound(f"memoria {memory_id} inexistente")
            self._fts_remove(session, memory_id)
            session.delete(record)

    def purge_expired(self) -> int:
        """Elimina recuerdos caducados (retención). Devuelve cuántos."""
        now = utcnow()
        removed = 0
        with self._uow.session() as session:
            records = session.query(MemoryRecord).all()
            for record in records:
                if record.expires_at and parse_iso(record.expires_at) < now:
                    self._fts_remove(session, record.id)
                    session.delete(record)
                    removed += 1
        return removed

    # -- lectura ----------------------------------------------------------
    def get(self, memory_id: str) -> MemoryRecord:
        with self._uow.session() as session:
            record = session.get(MemoryRecord, memory_id)
            if record is None:
                raise NotFound(f"memoria {memory_id} inexistente")
            session.expunge(record)
            return record

    def list(
        self,
        category: str | None = None,
        privacy: str | None = None,
        include_expired: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            query = session.query(MemoryRecord)
            if category:
                query = query.filter(MemoryRecord.category == category)
            if privacy:
                query = query.filter(MemoryRecord.privacy == privacy)
            rows = query.order_by(MemoryRecord.created_at.desc()).all()
            now = utcnow()
            result = []
            for record in rows:
                if not include_expired and record.expires_at and parse_iso(record.expires_at) < now:
                    continue
                result.append(self._to_dict(record))
            return result[offset : offset + limit]

    def search(
        self,
        query: str,
        categories: list[str] | None = None,
        limit: int = 20,
        min_privacy_exclusions: bool = True,
    ) -> list[dict[str, Any]]:
        """Búsqueda de relevancia (FTS5 bm25 o LIKE). Memoria local: incluye PRIVATE."""
        sanitized = _sanitize_fts_query(query)
        results: list[tuple[float, MemoryRecord]] = []
        with self._uow.session() as session:
            self._ensure_fts(session)
            if sanitized:
                try:
                    rows = session.execute(
                        text(
                            "SELECT memory_id, bm25(memories_fts) AS score "
                            "FROM memories_fts WHERE memories_fts MATCH :q "
                            "ORDER BY score LIMIT :limit"
                        ),
                        {"q": sanitized, "limit": limit * 4},
                    ).all()
                    id_score = {row.memory_id: row.score for row in rows}
                    records = session.query(MemoryRecord).all()
                    for record in records:
                        if record.id in id_score:
                            results.append((id_score[record.id], record))
                except Exception:  # noqa: BLE001 - FTS no disponible: LIKE
                    results = []
            if not results:
                pattern = f"%{query.strip()}%"
                records = (
                    session.query(MemoryRecord)
                    .filter(
                        MemoryRecord.title.like(pattern)
                        | MemoryRecord.text.like(pattern)
                    )
                    .limit(limit * 4)
                    .all()
                )
                results = [(0.0, record) for record in records]
        results.sort(key=lambda pair: pair[0])
        now = utcnow()
        output = []
        for _score, record in results:
            if record.expires_at and parse_iso(record.expires_at) < now:
                continue
            if categories and record.category not in categories:
                continue
            output.append(self._to_dict(record))
            if len(output) >= limit:
                break
        return output

    def shareable(self, record: MemoryRecord | dict) -> bool:
        """Un recuerdo es compartible solo si su privacidad no es PRIVATE."""
        privacy = record.privacy if isinstance(record, MemoryRecord) else record.get("privacy")
        return privacy != PRIVACY_PRIVATE

    def to_dict(self, record: MemoryRecord) -> dict[str, Any]:
        """Representación en diccionario de un recuerdo (uso de la API)."""
        return self._to_dict(record)

    @staticmethod
    def _to_dict(record: MemoryRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "category": record.category,
            "kind": record.kind,
            "title": record.title,
            "body": record.body or {},
            "text": record.text,
            "source_mur_id": record.source_mur_id,
            "privacy": record.privacy,
            "retention": record.retention,
            "created_at": record.created_at,
            "expires_at": record.expires_at,
            "pinned": record.pinned,
        }