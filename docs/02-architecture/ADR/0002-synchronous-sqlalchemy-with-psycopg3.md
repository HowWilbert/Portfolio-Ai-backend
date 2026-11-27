# ADR-0002: Synchronous SQLAlchemy with the psycopg 3 driver

- **Status:** Accepted
- **Date:** 2026-11-27

## Context

The backend needs an ORM and a PostgreSQL driver. SQLAlchemy 2.x supports two
styles:

- **Synchronous:** a request's database call blocks its thread until the
  result arrives.
- **Asynchronous (`asyncio`):** the call yields control while waiting, so one
  thread can serve many requests concurrently.

FastAPI supports both. It runs ordinary `def` route handlers in a thread pool,
so synchronous database access does not block the server's event loop.

Current scale is a single candidate profile with modest recruiter traffic. The
developer is learning backend engineering alongside building the product, so
clarity and debuggability matter.

## Decision

Use **synchronous SQLAlchemy 2.x** with the **psycopg 3** driver
(`psycopg[binary]`), connection URL scheme `postgresql+psycopg://`.

- One engine (connection pool) per process, created lazily in
  `portfolio_ai.db.session.get_engine()`, with `pool_pre_ping=True`.
- One session per request via the `get_db_session` FastAPI dependency.
  The service layer commits; uncommitted work is rolled back on close.
- Database access is confined to the `db/` and `repositories/` packages.

## Alternatives considered

- **Async SQLAlchemy with asyncpg or async psycopg.** Better throughput when
  many requests wait on slow I/O at once. Not chosen now because it adds
  complexity that the current scale does not need: async sessions, explicit
  eager-loading to avoid lazy-load errors, an async Alembic environment, and
  harder debugging.
- **psycopg2 (the older driver).** Mature, but in maintenance mode. psycopg 3
  is its actively developed successor, with native support for both sync and
  async, which keeps a future migration to async straightforward.

## Consequences

**Easier**

- Simple, widely documented code; Alembic works with its default setup.
- Straightforward debugging and stack traces.

**Harder / to watch**

- Each in-flight request holds a thread while waiting on the database or, in
  later milestones, on LLM and embedding APIs. Throughput is bounded by
  FastAPI's thread pool and the connection pool size.
- **Revisit when:** concurrent load grows (e.g. multi-candidate support) and
  measurements show requests waiting on the thread or connection pool. Because
  database access is confined to `db/` and `repositories/`, switching to async
  is contained to those layers plus their callers.
- LLM provider calls (Milestone 8) may be made async independently of the
  database layer if needed; that decision will be recorded separately.
