"""Declarative base class shared by every SQLAlchemy model.

All models (Milestone 3 onward) inherit from ``Base``. Alembic reads
``Base.metadata`` to compare the models with the real database when it
autogenerates migrations.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Deterministic names for indexes and constraints.
# Without this, PostgreSQL invents names like "projects_candidate_id_fkey1",
# which differ between databases and make later migrations (which must refer
# to a constraint by name to alter or drop it) fragile.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Parent class for all database models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
