"""Alembic migration environment for Portfolio AI.

Alembic runs this file for every command (upgrade, downgrade, revision ...).
It connects Alembic to:
- the database URL from the application settings (not alembic.ini), and
- the SQLAlchemy models' metadata, so ``--autogenerate`` can compare the
  models with the real database schema.
"""

from logging.config import fileConfig
from typing import Any

from alembic import context
from alembic.autogenerate.api import AutogenContext
from pgvector.sqlalchemy import Vector
from sqlalchemy import engine_from_config, pool

import portfolio_ai.models  # noqa: F401  (registers all models on Base.metadata)
from portfolio_ai.core.config import get_settings
from portfolio_ai.db.base import Base

# The Alembic Config object, giving access to values in alembic.ini.
config = context.config

# Use the application's database URL. "%" is escaped as "%%" because
# alembic.ini values go through Python's configparser interpolation.
config.set_main_option(
    "sqlalchemy.url", str(get_settings().database_url).replace("%", "%%")
)

# Configure Python logging from the [loggers] sections of alembic.ini.
# disable_existing_loggers=False keeps the application's own loggers working
# when migrations run inside the same process (e.g. from the test suite).
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# The models' metadata: what the schema *should* look like.
target_metadata = Base.metadata


def render_item(type_: str, obj: Any, autogen_context: AutogenContext) -> str | bool:
    """Render pgvector columns as ``Vector(N)`` with the import added.

    By default Alembic would write ``pgvector.sqlalchemy.vector.VECTOR(dim=N)``
    without importing pgvector, producing a migration that crashes.
    Returning False means "use Alembic's default rendering".
    """
    if type_ == "type" and isinstance(obj, Vector):
        autogen_context.imports.add("from pgvector.sqlalchemy import Vector")
        return f"Vector({obj.dim})"
    return False


def run_migrations_offline() -> None:
    """Generate migration SQL as text without connecting to a database.

    Used by ``alembic upgrade head --sql`` to review or hand SQL to a DBA.
    """
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        render_item=render_item,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and apply migrations directly."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        # Migrations are a one-off run: no need to keep a connection pool.
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_item=render_item,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
