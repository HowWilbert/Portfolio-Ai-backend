"""Integration tests for the PostgreSQL + pgvector database layer.

These run against the isolated test database created in tests/conftest.py.
They need the local database server running: `docker compose up -d`.
"""

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.orm import Session


def test_database_connection(db_session: Session) -> None:
    result = db_session.execute(text("SELECT 1")).scalar_one()

    assert result == 1


def test_all_migrations_apply_cleanly(
    db_session: Session, alembic_config: Config
) -> None:
    """The test database is migrated from scratch each run; it must reach head."""
    head = ScriptDirectory.from_config(alembic_config).get_current_head()
    current = MigrationContext.configure(db_session.connection()).get_current_revision()

    assert current == head


def test_pgvector_extension_is_installed(db_session: Session) -> None:
    version = db_session.execute(
        text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    ).scalar_one_or_none()

    assert version is not None, "pgvector is not enabled in this database"


@pytest.mark.parametrize(
    ("vector_a", "vector_b", "expected_distance"),
    [
        ("[1, 0]", "[1, 0]", 0.0),  # same direction  -> identical meaning
        ("[1, 0]", "[0, 1]", 1.0),  # perpendicular   -> unrelated
        ("[1, 0]", "[-1, 0]", 2.0),  # opposite        -> opposite meaning
    ],
)
def test_pgvector_cosine_distance(
    db_session: Session, vector_a: str, vector_b: str, expected_distance: float
) -> None:
    """`<=>` is pgvector's cosine distance operator (0 = most similar)."""
    distance = db_session.execute(
        text("SELECT CAST(:a AS vector) <=> CAST(:b AS vector)"),
        {"a": vector_a, "b": vector_b},
    ).scalar_one()

    assert distance == pytest.approx(expected_distance)
