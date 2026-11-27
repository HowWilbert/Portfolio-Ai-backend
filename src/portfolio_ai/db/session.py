"""Database engine and session management.

- The *engine* owns a pool of open connections to PostgreSQL and is created
  once per process.
- A *session* is a short-lived unit of work: it tracks the objects you load
  and change, and sends them to the database when you commit.

Each API request gets its own session through the ``get_db_session``
dependency. Committing is the responsibility of the service layer; anything
left uncommitted when the request ends is rolled back automatically.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from portfolio_ai.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Return the process-wide engine, creating it on first use.

    Creating it lazily (rather than at import time) means importing this
    module never touches the database, and tests can control configuration.
    """
    settings = get_settings()
    return create_engine(
        str(settings.database_url),
        echo=settings.database_echo,
        # Test each pooled connection before handing it out, so a database
        # restart (or a hosting platform closing idle connections) causes a
        # silent reconnect instead of an error on the next request.
        pool_pre_ping=True,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    """Return the factory that creates new sessions bound to the engine."""
    return sessionmaker(
        bind=get_engine(),
        # Don't flush pending changes automatically before every query;
        # changes are sent when the service layer commits or flushes.
        autoflush=False,
        # Keep loaded objects usable after commit (e.g. to build the response)
        # without triggering an extra reload query.
        expire_on_commit=False,
    )


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency: provide one session per request, then close it.

    Usage in a route::

        def handler(session: Session = Depends(get_db_session)): ...

    Closing the session returns its connection to the pool and rolls back any
    transaction that was not committed.
    """
    with get_session_factory()() as session:
        yield session
