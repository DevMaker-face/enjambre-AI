"""Pruebas unitarias de círculos sociales y categorías de canal."""

from types import SimpleNamespace

import pytest

from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_identity import IdentityStore
from mur_social import SocialService
from mur_social.models import (
    CIRCLE_PRIVACY_PRIVATE,
    CIRCLE_PRIVACY_PUBLIC,
    CIRCLE_ROLE_MEMBER,
    CIRCLE_ROLE_OWNER,
    CIRCLE_TYPE_CUSTOM,
    CIRCLE_TYPE_FAMILY,
    CIRCLE_TYPE_HELP,
    CIRCLE_TYPE_TRUST,
    Circle,
    CircleMembership,
    ChannelCategory,
    MEMBERSHIP_ACTIVE,
    MEMBERSHIP_PENDING,
)

import mur_cognition.models  # noqa: F401
import mur_cooperation.models  # noqa: F401
import mur_governance.models  # noqa: F401
import mur_knowledge.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_providers.models  # noqa: F401
import mur_social.models  # noqa: F401
import mur_transport.models  # noqa: F401


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    engine = create_engine_for(data_dir)
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    identity = IdentityStore(data_dir).load_or_create(name="CircleTest")
    from mur_governance import GovernanceService
    from mur_kernel.events import EventBus

    bus = EventBus()
    gov = GovernanceService(uow, identity.mur_id, bus)
    return SimpleNamespace(
        data_dir=data_dir,
        uow=uow,
        identity=identity,
        bus=bus,
        gov=gov,
        social=SocialService(uow, identity, gov),
    )


class TestCircles:
    def test_create_circle(self, env):
        circle = env.social.create_circle(
            "Familia",
            circle_type=CIRCLE_TYPE_FAMILY,
            privacy=CIRCLE_PRIVACY_PRIVATE,
            description="Familia cercana",
        )
        assert circle["name"] == "Familia"
        assert circle["circle_type"] == CIRCLE_TYPE_FAMILY
        assert circle["privacy"] == CIRCLE_PRIVACY_PRIVATE
        assert circle["owner_mur_id"] == env.identity.mur_id

    def test_create_circle_invalid_type(self, env):
        with pytest.raises(Exception):
            env.social.create_circle(
                "Test",
                circle_type="tipo_inexistente",
            )

    def test_create_circle_temporary(self, env):
        circle = env.social.create_circle(
            "Evento temporal",
            circle_type=CIRCLE_TYPE_HELP,
            privacy=CIRCLE_PRIVACY_PUBLIC,
            is_temporary=True,
            expires_in_hours=24,
        )
        assert circle["is_temporary"] is True
        assert circle["expires_at"] is not None

    def test_list_circles(self, env):
        env.social.create_circle("Círculo 1", circle_type=CIRCLE_TYPE_FAMILY)
        env.social.create_circle("Círculo 2", circle_type=CIRCLE_TYPE_HELP)
        circles = env.social.list_circles()
        assert len(circles) == 2

    def test_get_circle(self, env):
        created = env.social.create_circle("Mi círculo", circle_type=CIRCLE_TYPE_TRUST)
        fetched = env.social.get_circle(created["circle_id"])
        assert fetched is not None
        assert fetched["name"] == "Mi círculo"
        assert env.social.get_circle("no-existe") is None

    def test_add_and_accept_member(self, env):
        circle = env.social.create_circle("Mi círculo", circle_type=CIRCLE_TYPE_FAMILY)
        # Añadir miembro (pendiente)
        membership = env.social.add_member_to_circle(
            circle["circle_id"], "mur_miembro_1", CIRCLE_ROLE_MEMBER
        )
        assert membership["state"] == MEMBERSHIP_PENDING
        assert membership["member_mur_id"] == "mur_miembro_1"

        # Aceptar invitación
        accepted = env.social.accept_circle_invitation(
            circle["circle_id"], "mur_miembro_1"
        )
        assert accepted["state"] == MEMBERSHIP_ACTIVE

        # Listar miembros
        members = env.social.list_circle_members(circle["circle_id"])
        assert len(members) == 2  # owner + miembro aceptado

    def test_add_duplicate_member_rejected(self, env):
        circle = env.social.create_circle("Mi círculo", circle_type=CIRCLE_TYPE_FAMILY)
        # Añadir un miembro
        env.social.add_member_to_circle(
            circle["circle_id"], "mur_miembro_1", CIRCLE_ROLE_MEMBER
        )
        # Añadir el mismo miembro otra vez debe fallar
        with pytest.raises(Exception):
            env.social.add_member_to_circle(
                circle["circle_id"], "mur_miembro_1", CIRCLE_ROLE_MEMBER
            )


class TestChannelCategories:
    def test_create_channel_category(self, env):
        cat = env.social.create_channel_category(
            "Canal de ayuda",
            category_type=CIRCLE_TYPE_HELP,
            description="Canal para solicitudes de ayuda",
            is_public=True,
            requires_approval=True,
            max_members=50,
        )
        assert cat["name"] == "Canal de ayuda"
        assert cat["category_type"] == CIRCLE_TYPE_HELP
        assert cat["is_public"] is True
        assert cat["requires_approval"] is True
        assert cat["max_members"] == 50

    def test_create_channel_category_invalid_type(self, env):
        with pytest.raises(Exception):
            env.social.create_channel_category(
                "Test",
                category_type="tipo_inexistente",
            )

    def test_list_channel_categories(self, env):
        env.social.create_channel_category("Cat 1", category_type=CIRCLE_TYPE_FAMILY)
        env.social.create_channel_category("Cat 2", category_type=CIRCLE_TYPE_HELP)
        cats = env.social.list_channel_categories()
        assert len(cats) == 2