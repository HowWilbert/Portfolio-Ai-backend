"""enable pgvector extension

Enables the pgvector extension, which adds the ``vector`` column type and the
similarity-search operators used for embeddings (Milestones 5-7).

The extension's code ships with the database image/server; this migration
switches it on for this specific database. Doing it in a migration (rather
than a Docker init script) means production is set up the same way as local
development, by running ``alembic upgrade head``.

Revision ID: 0001
Revises:
Create Date: 2026-11-27 12:25:32.525752

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Enable pgvector. IF NOT EXISTS makes it safe if already enabled."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    """Disable pgvector.

    Fails (intentionally) if any table still uses a vector column, because
    PostgreSQL refuses to drop an extension that data depends on.
    """
    op.execute("DROP EXTENSION IF EXISTS vector")
