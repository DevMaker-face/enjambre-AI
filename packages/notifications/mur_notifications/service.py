"""Servicio de notificaciones inteligentes y preferencias de usuario.

Gestiona la creación, listado, descarte y preferencias de notificaciones
dirigidas al usuario. Las conversaciones internas del enjambre permanecen
silenciosas; solo las notificaciones seleccionadas llegan al usuario.
"""

from __future__ import annotations

import logging
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.ids import new_uuid
from mur_kernel.events import EventBus
from mur_kernel.protocols import EventSink
from mur_notifications.models import (
    NOTIF_CATEGORIES,
    NOTIF_STATE_ARCHIVED,
    NOTIF_STATE_DISMISSED,
    NOTIF_STATE_NEW,
    NOTIF_STATE_READ,
    NOTIF_STATE_SILENCED,
    NOTIF_EMERGENCY,
    NOTIF_DECISION_REQUIRED,
    NOTIF_HELP_REQUEST,
    NOTIF_NEEDS_MATCH,
    NOTIF_STATES,
    DEFAULT_PREFERENCES,
    Notification,
    UserPreference,
)

log = logging.getLogger("mur.notifications")


class NotificationService:
    def __init__(
        self,
        uow: UnitOfWork,
        mur_id: str,
        bus: EventBus | None = None,
        obs: EventSink | None = None,
    ) -> None:
        self._uow = uow
        self._mur_id = mur_id
        self._bus = bus
        self._obs = obs
        self._pref_cache: dict[str, str] | None = None
        # Suscribirse a eventos del bus para crear notificaciones automáticamente
        if bus is not None:
            bus.subscribe("collab.accepted", self._on_collab_accepted)
            bus.subscribe("collab.delivery_verified", self._on_delivery_verified)
            bus.subscribe("task.completed", self._on_task_completed)
            bus.subscribe("task.failed", self._on_task_failed)

    def _emit(self, kind: str, **detail: Any) -> None:
        if self._obs:
            self._obs.event(kind, **detail)

    # ------------------------------------------------------------- preferencias
    def get_preference(self, key: str, default: str | None = None) -> str:
        """Obtiene una preferencia de usuario."""
        if self._pref_cache is None:
            self._load_preferences()
        return self._pref_cache.get(key, default or DEFAULT_PREFERENCES.get(key, ""))

    def set_preference(self, key: str, value: str) -> None:
        """Establece una preferencia de usuario."""
        with self._uow.session() as session:
            pref = (
                session.query(UserPreference)
                .filter(UserPreference.key == key)
                .one_or_none()
            )
            if pref is None:
                pref = UserPreference(key=key, value=value, updated_at=iso(utcnow()))
                session.add(pref)
            else:
                pref.value = value
                pref.updated_at = iso(utcnow())
            session.flush()

        if self._pref_cache is None:
            self._pref_cache = {}
        self._pref_cache[key] = value

        if self._obs:
            self._obs.event(
                "preference.changed", key=key, value=value
            )

    def _load_preferences(self) -> None:
        """Carga todas las preferencias en caché."""
        self._pref_cache = {}
        with self._uow.session() as session:
            rows = session.query(UserPreference).all()
            for row in rows:
                self._pref_cache[row.key] = row.value

    # ------------------------------------------------------------- notificaciones
    def create_notification(
        self,
        category: str,
        title: str,
        body: str = "",
        source_mur_id: str = "",
        source_type: str = "",
        source_id: str = "",
        priority: str = "normal",
        audible: bool = False,
        data: dict[str, Any] | None = None,
        expires_in_hours: int | None = None,
    ) -> dict[str, Any]:
        """Crea una nueva notificación.

        Verifica que la categoría sea válida y que el usuario no la haya
        desactivado en sus preferencias.
        """
        if category not in NOTIF_CATEGORIES:
            raise ValueError(f"categoría de notificación desconocida: {category}")

        # Verificar preferencia del usuario
        pref_key = f"notify_{category}"
        if self.get_preference(pref_key, "true") == "false":
            # El usuario ha desactivado notificaciones de esta categoría
            return None

        # Verificar modo silencioso global
        if self.get_preference("silent_mode", "false") == "true":
            # En modo silencioso solo emergencias y decisiones críticas
            if category not in (NOTIF_EMERGENCY, NOTIF_DECISION_REQUIRED):
                return None

        notification_id = new_uuid()
        expires_at = None
        if expires_in_hours is not None:
            from datetime import timedelta

            expires_at = iso(utcnow() + timedelta(hours=expires_in_hours))

        # Determinar si es audible según preferencias
        is_audible = audible
        if audible and self.get_preference("voice_enabled", "true") == "false":
            is_audible = False
        if category == NOTIF_EMERGENCY and self.get_preference("audible_emergency", "true") == "true":
            is_audible = True
        if category == NOTIF_HELP_REQUEST and self.get_preference("audible_help", "false") == "true":
            is_audible = True

        with self._uow.session() as session:
            notification = Notification(
                id=new_uuid(),
                notification_id=notification_id,
                category=category,
                title=title[:200],
                body=body,
                source_mur_id=source_mur_id,
                source_type=source_type,
                source_id=source_id,
                state=NOTIF_STATE_NEW,
                priority=priority,
                audible=is_audible,
                data=data or {},
                created_at=iso(utcnow()),
                expires_at=expires_at,
            )
            session.add(notification)
            session.flush()
            session.expunge(notification)
            result = self._notification_to_dict(notification)

        self._emit(
            "notification.created",
            notification_id=notification_id,
            category=category,
            priority=priority,
            audible=is_audible,
        )
        return result

    def list_notifications(
        self,
        state: str | None = None,
        category: str | None = None,
        include_dismissed: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Lista notificaciones, opcionalmente filtradas por estado y categoría."""
        with self._uow.session() as session:
            query = session.query(Notification)
            if state:
                if state not in NOTIF_STATES:
                    raise ValueError(f"estado de notificación desconocido: {state}")
                query = query.filter(Notification.state == state)
            if category:
                if category not in NOTIF_CATEGORIES:
                    raise ValueError(f"categoría de notificación desconocida: {category}")
                query = query.filter(Notification.category == category)
            if not include_dismissed:
                query = query.filter(
                    Notification.state.in_(
                        (NOTIF_STATE_NEW, NOTIF_STATE_READ, NOTIF_STATE_SILENCED)
                    )
                )
            rows = query.order_by(Notification.created_at.desc()).limit(limit).all()
            return [self._notification_to_dict(r) for r in rows]

    def get_notification(self, notification_id: str) -> dict[str, Any] | None:
        """Obtiene una notificación por su notification_id público."""
        with self._uow.session() as session:
            notif = (
                session.query(Notification)
                .filter(Notification.notification_id == notification_id)
                .one_or_none()
            )
            if notif:
                session.expunge(notif)
                return self._notification_to_dict(notif)
            return None

    def mark_read(self, notification_id: str) -> dict[str, Any]:
        """Marca una notificación como leída."""
        return self._transition_state(notification_id, NOTIF_STATE_READ, "read_at")

    def dismiss(self, notification_id: str) -> dict[str, Any]:
        """Descarta una notificación (marca como DISMISSED)."""
        return self._transition_state(notification_id, NOTIF_STATE_DISMISSED, "dismissed_at")

    def silence(self, notification_id: str) -> dict[str, Any]:
        """Silencia una notificación (marca como SILENCED)."""
        return self._transition_state(notification_id, NOTIF_STATE_SILENCED, None)

    def archive(self, notification_id: str) -> dict[str, Any]:
        """Archiva una notificación."""
        return self._transition_state(notification_id, NOTIF_STATE_ARCHIVED, None)

    def _transition_state(
        self, notification_id: str, new_state: str, timestamp_field: str | None
    ) -> dict[str, Any]:
        """Transiciona una notificación a un nuevo estado."""
        with self._uow.session() as session:
            notif = (
                session.query(Notification)
                .filter(Notification.notification_id == notification_id)
                .one_or_none()
            )
            if notif is None:
                raise ValueError(f"notificación {notification_id} inexistente")
            notif.state = new_state
            if timestamp_field:
                setattr(notif, timestamp_field, iso(utcnow()))
            session.flush()
            session.expunge(notif)
            result = self._notification_to_dict(notif)

        self._emit(
            "notification.state_changed",
            notification_id=notification_id,
            state=new_state,
        )
        return result

    def dismiss_selective(
        self, notification_ids: list[str]
    ) -> list[dict[str, Any]]:
        """Descarta múltiples notificaciones a la vez (descarte selectivo).

        Si algún ID no existe, se ignora silenciosamente.
        """
        results = []
        for nid in notification_ids:
            try:
                results.append(self.dismiss(nid))
            except ValueError:
                pass  # Ignorar notificaciones inexistentes
        return results

    def dismiss_all(self) -> list[dict[str, Any]]:
        """Descarta todas las notificaciones pendientes."""
        with self._uow.session() as session:
            rows = (
                session.query(Notification)
                .filter(Notification.state == NOTIF_STATE_NEW)
                .all()
            )
            results = []
            for row in rows:
                row.state = NOTIF_STATE_DISMISSED
                row.dismissed_at = iso(utcnow())
                results.append(self._notification_to_dict(row))
            session.flush()
        return results

    def count_unread(self) -> int:
        """Devuelve el número de notificaciones no leídas."""
        with self._uow.session() as session:
            return (
                session.query(Notification)
                .filter(Notification.state == NOTIF_STATE_NEW)
                .count()
            )

    def expire_notifications(self) -> int:
        """Marca como EXPIRED (archivadas) las notificaciones vencidas."""
        now = utcnow()
        expired = 0
        with self._uow.session() as session:
            rows = (
                session.query(Notification)
                .filter(
                    Notification.state.in_(
                        (NOTIF_STATE_NEW, NOTIF_STATE_READ, NOTIF_STATE_SILENCED)
                    ),
                    Notification.expires_at.isnot(None),
                )
                .all()
            )
            for row in rows:
                try:
                    from mur_kernel.clock import parse_iso

                    if parse_iso(row.expires_at or "") < now:
                        row.state = NOTIF_STATE_ARCHIVED
                        expired += 1
                except ValueError:
                    pass
            session.flush()
        return expired

    # --------------------------------------------- serializadores
    @staticmethod
    def _notification_to_dict(n: Notification) -> dict[str, Any]:
        return {
            "id": n.id,
            "notification_id": n.notification_id,
            "category": n.category,
            "title": n.title,
            "body": n.body,
            "source_mur_id": n.source_mur_id,
            "source_type": n.source_type,
            "source_id": n.source_id,
            "state": n.state,
            "priority": n.priority,
            "audible": n.audible,
            "data": n.data or {},
            "created_at": n.created_at,
            "read_at": n.read_at,
            "dismissed_at": n.dismissed_at,
            "expires_at": n.expires_at,
        }

    # --------------------------------------------- handlers de eventos del bus
    def _on_collab_accepted(self, payload: dict[str, Any]) -> None:
        """Crea notificación cuando una colaboración es aceptada."""
        peer = payload.get("peer", "")
        task_id = payload.get("task_id", "")
        try:
            self.create_notification(
                category="collab_accepted",
                title="Colaboración aceptada",
                body=f"{peer} aceptó colaborar en la tarea",
                source_mur_id=peer,
                source_type="collaboration",
                source_id=task_id,
                priority="normal",
                audible=False,
            )
        except Exception:  # noqa: BLE001 - no bloquear por notificación
            log.exception("no se pudo crear notificación de collab.accepted")

    def _on_delivery_verified(self, payload: dict[str, Any]) -> None:
        """Crea notificación cuando una entrega delegada se verifica."""
        peer = payload.get("peer", "")
        task_id = payload.get("task_id", "")
        try:
            self.create_notification(
                category="collab_completed",
                title="Tarea delegada completada",
                body=f"{peer} completó y verificó la tarea",
                source_mur_id=peer,
                source_type="collaboration",
                source_id=task_id,
                priority="normal",
                audible=False,
            )
        except Exception:  # noqa: BLE001
            log.exception("no se pudo crear notificación de delivery_verified")

    def _on_task_completed(self, payload: dict[str, Any]) -> None:
        """Crea notificación cuando una tarea se completa."""
        task_id = payload.get("task_id", "")
        try:
            self.create_notification(
                category="task_completed",
                title="Tarea completada",
                body=f"Tarea {task_id} completada",
                source_type="task",
                source_id=task_id,
                priority="normal",
                audible=False,
            )
        except Exception:  # noqa: BLE001
            log.exception("no se pudo crear notificación de task.completed")

    def _on_task_failed(self, payload: dict[str, Any]) -> None:
        """Crea notificación cuando una tarea falla."""
        task_id = payload.get("task_id", "")
        reason = payload.get("reason", "")[:200]
        try:
            self.create_notification(
                category="task_failed",
                title="Tarea falló",
                body=f"Tarea {task_id} falló: {reason}",
                source_type="task",
                source_id=task_id,
                priority="high",
                audible=True,
            )
        except Exception:  # noqa: BLE001
            log.exception("no se pudo crear notificación de task.failed")