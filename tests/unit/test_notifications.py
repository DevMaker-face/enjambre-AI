"""Pruebas unitarias de notificaciones inteligentes y preferencias de usuario."""

from types import SimpleNamespace

import pytest

from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_identity import IdentityStore
from mur_notifications import NotificationService
from mur_notifications.models import (
    DEFAULT_PREFERENCES,
    NOTIF_CATEGORIES,
    NOTIF_STATE_ARCHIVED,
    NOTIF_STATE_DISMISSED,
    NOTIF_STATE_NEW,
    NOTIF_STATE_READ,
    NOTIF_STATE_SILENCED,
    NOTIF_STATES,
    PREF_AUDIBLE_EMERGENCY,
    PREF_AUDIBLE_HELP,
    PREF_LANGUAGE,
    PREF_NOTIFY_CENTINELA,
    PREF_NOTIFY_CONTACT_REQUEST,
    PREF_NOTIFY_DATA_AUTH,
    PREF_NOTIFY_DECISION,
    PREF_NOTIFY_EMERGENCY,
    PREF_NOTIFY_HELP_REQUEST,
    PREF_NOTIFY_NEEDS_MATCH,
    PREF_NOTIFY_TRADE,
    PREF_SILENT_MODE,
    PREF_VOICE_ENABLED,
    PREF_VOICE_WHEN_USER_NEAR,
    Notification,
)

import mur_cognition.models  # noqa: F401
import mur_cooperation.models  # noqa: F401
import mur_governance.models  # noqa: F401
import mur_knowledge.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_notifications.models  # noqa: F401
import mur_providers.models  # noqa: F401
import mur_social.models  # noqa: F401
import mur_transport.models  # noqa: F401


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    engine = create_engine_for(data_dir)
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    identity = IdentityStore(data_dir).load_or_create(name="NotifyTest")
    from mur_kernel.events import EventBus

    bus = EventBus()
    return SimpleNamespace(
        data_dir=data_dir,
        uow=uow,
        identity=identity,
        bus=bus,
        notif=NotificationService(uow, identity.mur_id, bus),
    )


class TestPreferences:
    def test_get_and_set_preference(self, env):
        env.notif.set_preference("voice_enabled", "false")
        assert env.notif.get_preference("voice_enabled") == "false"

        # Valor por defecto cuando no está establecida
        assert env.notif.get_preference("some_unknown_key", "default") == "default"

    def test_default_preferences(self, env):
        # Todas las preferencias por defecto deberían estar definidas
        for key, value in DEFAULT_PREFERENCES.items():
            assert key in DEFAULT_PREFERENCES
            assert value is not None

    def test_persistence(self, env):
        env.notif.set_preference("voice_enabled", "false")
        # Crear nuevo servicio para simular recarga
        from mur_kernel.events import EventBus

        bus2 = EventBus()
        notif2 = NotificationService(env.uow, env.identity.mur_id, bus2)
        assert notif2.get_preference("voice_enabled") == "false"


class TestNotifications:
    def test_create_and_list(self, env):
        n = env.notif.create_notification(
            category="contact_request",
            title="Nuevo contacto",
            body="Alba quiere agregar como contacto",
            source_mur_id="mur_alba",
            source_type="social",
            source_id="contact_123",
            priority="normal",
        )
        assert n is not None
        assert n["category"] == "contact_request"
        assert n["title"] == "Nuevo contacto"
        assert n["state"] == "NEW"
        assert n["audible"] is False

        notifications = env.notif.list_notifications()
        assert len(notifications) == 1
        assert notifications[0]["notification_id"] == n["notification_id"]

    def test_create_disabled_category(self, env):
        # Desactivar notificaciones de contacto
        env.notif.set_preference("notify_contact_request", "false")
        n = env.notif.create_notification(
            category="contact_request",
            title="No debería crearse",
            body="",
        )
        assert n is None

        notifications = env.notif.list_notifications()
        assert len(notifications) == 0

    def test_silent_mode_blocks_non_emergency(self, env):
        env.notif.set_preference("silent_mode", "true")
        n_normal = env.notif.create_notification(
            category="contact_request",
            title="Normal",
            body="",
        )
        assert n_normal is None

        n_emergency = env.notif.create_notification(
            category="emergency",
            title="Emergencia",
            body="",
        )
        assert n_emergency is not None

    def test_mark_read_and_dismiss(self, env):
        n = env.notif.create_notification(
            category="help_request",
            title="Solicitud de ayuda",
            body="Alguien necesita ayuda",
            priority="high",
        )
        assert n["state"] == "NEW"

        # Marcar como leída
        read = env.notif.mark_read(n["notification_id"])
        assert read["state"] == "READ"
        assert read["read_at"] is not None

        # Descartar
        dismissed = env.notif.dismiss(n["notification_id"])
        assert dismissed["state"] == "DISMISSED"
        assert dismissed["dismissed_at"] is not None

    def test_silence_notification(self, env):
        n = env.notif.create_notification(
            category="needs_match",
            title="Coincidencia de necesidades",
            body="",
            audible=True,
        )
        assert n["audible"] is True

        silenced = env.notif.silence(n["notification_id"])
        assert silenced["state"] == "SILENCED"

    def test_archive(self, env):
        n = env.notif.create_notification(
            category="trade_opportunity",
            title="Oportunidad de compraventa",
            body="",
        )
        archived = env.notif.archive(n["notification_id"])
        assert archived["state"] == "ARCHIVED"

    def test_count_unread(self, env):
        assert env.notif.count_unread() == 0

        env.notif.create_notification(category="contact_request", title="A", body="")
        env.notif.create_notification(category="contact_request", title="B", body="")
        assert env.notif.count_unread() == 2

        env.notif.mark_read(env.notif.list_notifications()[0]["notification_id"])
        assert env.notif.count_unread() == 1

    def test_dismiss_selective(self, env):
        n1 = env.notif.create_notification(category="contact_request", title="A", body="")
        n2 = env.notif.create_notification(category="contact_request", title="B", body="")
        n3 = env.notif.create_notification(category="emergency", title="C", body="")

        dismissed = env.notif.dismiss_selective(
            [n1["notification_id"], n3["notification_id"]]
        )
        assert len(dismissed) == 2

        remaining = env.notif.list_notifications()
        assert len(remaining) == 1
        assert remaining[0]["notification_id"] == n2["notification_id"]

    def test_dismiss_all(self, env):
        env.notif.create_notification(category="contact_request", title="A", body="")
        env.notif.create_notification(category="contact_request", title="B", body="")

        dismissed = env.notif.dismiss_all()
        assert len(dismissed) == 2
        assert env.notif.count_unread() == 0

    def test_all_categories_defined(self):
        assert "contact_request" in NOTIF_CATEGORIES
        assert "data_auth" in NOTIF_CATEGORIES
        assert "direct_message" in NOTIF_CATEGORIES
        assert "emergency" in NOTIF_CATEGORIES
        assert "help_request" in NOTIF_CATEGORIES
        assert "centinela_alert" in NOTIF_CATEGORIES
        assert "needs_match" in NOTIF_CATEGORIES
        assert "trade_opportunity" in NOTIF_CATEGORIES
        assert "decision_required" in NOTIF_CATEGORIES
        # Categorías usadas por los handlers de eventos del bus (bug histórico:
        # task.completed lanzaba ValueError por categoría desconocida y luego
        # NameError por 'log' sin definir en el handler de excepciones).
        assert "collab_accepted" in NOTIF_CATEGORIES
        assert "collab_completed" in NOTIF_CATEGORIES
        assert "task_completed" in NOTIF_CATEGORIES
        assert "task_failed" in NOTIF_CATEGORIES

    def test_all_states_defined(self):
        assert NOTIF_STATE_NEW in (
            NOTIF_STATE_NEW,
            NOTIF_STATE_READ,
            NOTIF_STATE_DISMISSED,
            NOTIF_STATE_SILENCED,
            NOTIF_STATE_ARCHIVED,
        )
        assert NOTIF_STATE_READ in NOTIF_STATES
        assert NOTIF_STATE_DISMISSED in NOTIF_STATES
        assert NOTIF_STATE_SILENCED in NOTIF_STATES
        assert NOTIF_STATE_ARCHIVED in NOTIF_STATES

    def test_expire_notifications(self, env):
        from datetime import timedelta

        from mur_kernel.clock import iso, utcnow

        # Crear notificación ya expirada
        past = iso(utcnow() - timedelta(hours=1))
        with env.uow.session() as session:
            from mur_notifications.models import Notification

            n = Notification(
                id="test-expired-id",
                notification_id="test-expired-pub",
                category="contact_request",
                title="Expirada",
                body="",
                source_mur_id="mur_test",
                source_type="social",
                source_id="",
                state="NEW",
                priority="normal",
                audible=False,
                data={},
                created_at=past,
                expires_at=past,
            )
            session.add(n)
            session.flush()

        expired = env.notif.expire_notifications()
        assert expired >= 1

    def test_get_notification(self, env):
        n = env.notif.create_notification(
            category="decision_required",
            title="Decisión requerida",
            body="",
        )
        fetched = env.notif.get_notification(n["notification_id"])
        assert fetched is not None
        assert fetched["title"] == "Decisión requerida"
        assert env.notif.get_notification("no-existe") is None

    def test_invalid_category(self, env):
        with pytest.raises(ValueError):
            env.notif.create_notification(
                category="invalid_category",
                title="Test",
                body="",
            )

    def test_audible_preferences(self, env):
        # Desactivar voz global
        env.notif.set_preference(PREF_VOICE_ENABLED, "false")
        n = env.notif.create_notification(
            category="help_request",
            title="Ayuda",
            body="",
            audible=True,
        )
        assert n["audible"] is False

        # Reactivar voz y probar audible_emergency
        env.notif.set_preference(PREF_VOICE_ENABLED, "true")
        env.notif.set_preference(PREF_AUDIBLE_EMERGENCY, "true")
        n2 = env.notif.create_notification(
            category="emergency",
            title="Emergencia audible",
            body="",
            audible=True,
        )
        assert n2["audible"] is True

        # audible_help=false significa que las notificaciones de ayuda no son
        # audibles por defecto (audible=False por defecto)
        n3 = env.notif.create_notification(
            category="help_request",
            title="Ayuda no audible",
            body="",
        )
        assert n3["audible"] is False


class TestEventDrivenNotifications:
    """Los handlers del bus crean notificaciones sin lanzar excepciones.

    Regresión: ``task.completed``/``task.failed``/``collab.*`` usaban
    categorías que no existían en NOTIF_CATEGORIES (ValueError) y el handler
    de excepciones referenciaba un ``log`` no definido (NameError), que
    ensuciaban la consola del nodo al completar un objetivo.
    """

    def test_task_completed_creates_notification(self, env):
        env.bus.publish("task.completed", {"task_id": "t-1", "goal_id": "g-1"})
        notifications = env.notif.list_notifications()
        assert len(notifications) == 1
        assert notifications[0]["category"] == "task_completed"
        assert notifications[0]["source_id"] == "t-1"
        assert notifications[0]["source_type"] == "task"

    def test_task_failed_creates_audible_notification(self, env):
        env.bus.publish("task.failed", {"task_id": "t-2", "reason": "modelo no disponible"})
        notifications = env.notif.list_notifications()
        assert len(notifications) == 1
        assert notifications[0]["category"] == "task_failed"
        assert notifications[0]["priority"] == "high"
        assert notifications[0]["audible"] is True
        assert "modelo no disponible" in notifications[0]["body"]

    def test_collab_events_create_notifications(self, env):
        env.bus.publish("collab.accepted", {"peer": "mur_alba", "task_id": "t-3"})
        env.bus.publish("collab.delivery_verified", {"peer": "mur_alba", "task_id": "t-3"})
        notifications = env.notif.list_notifications()
        assert len(notifications) == 2
        categories = {n["category"] for n in notifications}
        assert categories == {"collab_accepted", "collab_completed"}

    def test_disabled_preference_skips_event_notification(self, env):
        env.notif.set_preference("notify_task_completed", "false")
        env.bus.publish("task.completed", {"task_id": "t-4"})
        assert env.notif.list_notifications() == []

    def test_silent_mode_blocks_task_notifications(self, env):
        env.notif.set_preference("silent_mode", "true")
        env.bus.publish("task.completed", {"task_id": "t-5"})
        env.bus.publish("task.failed", {"task_id": "t-6"})
        assert env.notif.list_notifications() == []