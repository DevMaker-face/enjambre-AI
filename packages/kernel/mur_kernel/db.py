"""Fundamentos de persistencia: Base declarativa, motor SQLite y migraciones.

Cada nodo MUR tiene su propia base de datos SQLite dentro de su data_dir
(local-first). No existe ninguna base de datos compartida entre nodos.
"""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Base declarativa común a todos los modelos mur_*."""


def database_path(data_dir: Path) -> Path:
    return Path(data_dir) / "mur.db"


def create_engine_for(data_dir: Path) -> Engine:
    """Crea el motor SQLite de la instancia con pragmas de concurrency."""
    db_path = database_path(data_dir)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _record):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

    return engine


class UnitOfWork:
    """Fábrica de sesiones vinculada a un motor."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()


def run_migrations(data_dir: Path, ini_path: Path) -> None:
    """Ejecuta `alembic upgrade head` contra la base de la instancia."""
    from alembic import command
    from alembic.config import Config

    ini_path = Path(ini_path)
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(ini_path.parent / "migrations"))
    cfg.set_main_option(
        "sqlalchemy.url", f"sqlite:///{database_path(data_dir).as_posix()}"
    )
    command.upgrade(cfg, "head")