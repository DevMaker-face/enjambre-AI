"""Pruebas unitarias de tablón de necesidades y publicaciones."""

from types import SimpleNamespace

import pytest

from mur_kernel.clock import iso, utcnow
from mur_kernel.db import Base, UnitOfWork, create_engine_for
from mur_identity import IdentityStore
from mur_knowledge import BoardMatch, BoardPost

import mur_knowledge.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_providers.models  # noqa: F401
import mur_social.models  # noqa: F401


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    engine = create_engine_for(data_dir)
    Base.metadata.create_all(engine)
    uow = UnitOfWork(engine)
    identity = IdentityStore(data_dir).load_or_create(name="BoardTest")
    return SimpleNamespace(
        data_dir=data_dir,
        uow=uow,
        identity=identity,
    )


class TestBoardPost:
    def test_create_board_post(self, env):
        with env.uow.session() as session:
            post = BoardPost(
                id="post-1",
                post_id="post-1",
                author_mur_id=env.identity.mur_id,
                title="Vendo bicicleta",
                body="Bicicleta de montaña en buen estado",
                category="trade",
                location="Madrid",
                price="150€",
                condition="bueno",
                tags=["bici", "deportes"],
                permissions=["use", "share"],
                is_active=True,
                created_at=iso(utcnow()),
            )
            session.add(post)
            session.flush()

        # Verificar que se guardó
        with env.uow.session() as session:
            from mur_knowledge.models import BoardPost as BP
            found = session.query(BP).filter(BP.post_id == "post-1").one_or_none()
            assert found is not None
            assert found.title == "Vendo bicicleta"
            assert found.category == "trade"
            assert found.author_mur_id == env.identity.mur_id
            assert found.is_active is True

    def test_create_board_match(self, env):
        # Primero crear un post
        with env.uow.session() as session:
            post = BoardPost(
                id="post-2",
                post_id="post-2",
                author_mur_id="mur_autor",
                title="Necesito ayuda",
                body="Necesito ayuda con mudanza",
                category="need",
                location="Barcelona",
                price="",
                condition="",
                tags=["mudanza"],
                permissions=["use"],
                is_active=True,
                created_at=iso(utcnow()),
            )
            session.add(post)
            session.flush()

        # Crear un match
        with env.uow.session() as session:
            match = BoardMatch(
                id="match-1",
                post_id="post-2",
                matcher_mur_id=env.identity.mur_id,
                matched_mur_id="mur_autor",
                score=85,
                reason="Tienes capacidades de logística",
                notified=False,
                created_at=iso(utcnow()),
            )
            session.add(match)
            session.flush()

        # Verificar
        with env.uow.session() as session:
            from mur_knowledge.models import BoardMatch as BM
            found = session.query(BM).filter(BM.post_id == "post-2").one_or_none()
            assert found is not None
            assert found.matcher_mur_id == env.identity.mur_id
            assert found.score == 85
            assert found.notified is False