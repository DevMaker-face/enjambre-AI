"""Entorno de Alembic: importa todos los modelos mur_* para el metadata."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from mur_kernel.db import Base

# Importar todos los modelos para poblar Base.metadata
import mur_cognition.models  # noqa: F401
import mur_cooperation.models  # noqa: F401
import mur_governance.models  # noqa: F401
import mur_knowledge.models  # noqa: F401
import mur_memory.models  # noqa: F401
import mur_observability.models  # noqa: F401
import mur_providers.models  # noqa: F401
import mur_social.models  # noqa: F401
import mur_transport.models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Ejecuta en modo offline (emite SQL sin conectar)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Ejecuta en modo online contra la base de la instancia."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()