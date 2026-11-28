# ADR-0003: Database schema conventions

- **Status:** Accepted
- **Date:** 2026-11-28

## Context

Milestone 3 introduces the first product tables (the structured candidate
profile). Choices made now — how rows are identified, how fixed value sets are
stored, how dates and constraints are represented — will be repeated in every
future table and are expensive to change once data and APIs depend on them.

Relevant forces:

- Public, read-only HR endpoints will expose record identifiers in evidence
  references.
- Fixed value sets (experience type, project context, skill category) will
  evolve as the product grows.
- Resumes usually state dates at month precision.
- Later migrations must be able to refer to constraints by stable names.

## Decision

1. **Primary keys are UUIDv7**, generated in the database by PostgreSQL 18's
   built-in `uuidv7()` (column default), stored in a native `UUID` column.
2. **Enumerations are stored as `VARCHAR(32)` plus a `CHECK` constraint**
   listing the allowed values, mirrored by Python `StrEnum` classes shared by
   the models and the Pydantic schemas. Native PostgreSQL `ENUM` types are not
   used.
3. **Dates are month-precision `DATE`s stored as the 1st of the month.**
   `end_date` NULL means ongoing; a future `end_date` means an expected end.
4. **Every entity table has `created_at` / `updated_at`** (`TIMESTAMPTZ`,
   default `now()`).
5. **Deterministic constraint names** via a SQLAlchemy naming convention
   (`pk_`, `fk_`, `ck_`, `ix_`, `uq_` prefixes) defined on `Base.metadata`.
6. **Data rules are enforced in both layers:** Pydantic validates input and
   gives friendly errors; database constraints (NOT NULL, CHECK, UNIQUE,
   foreign keys) are the final guarantee even if application code has a bug.

## Alternatives considered

- **Auto-incrementing integer keys (`BIGINT IDENTITY`).** Smaller and easier
  to read, but sequential ids exposed in public URLs can be guessed and reveal
  record counts. Rejected for this product.
- **Random UUIDs (UUIDv4).** Unguessable, but random values scatter inserts
  across the primary-key index, hurting write and cache performance as tables
  grow. UUIDv7 keeps the unguessability while staying time-ordered.
- **Native PostgreSQL `ENUM` types.** Compact and self-documenting, but values
  cannot be removed or renamed without recreating the type and rewriting
  dependent columns. A `CHECK` constraint is changed with a normal migration.
- **Free-text dates (e.g. "Jun 2024").** Cannot be sorted, compared or
  validated. Rejected.

## Consequences

**Easier**

- Ids can be shared publicly without leaking information.
- Adding or retiring an enum value is a small, reversible migration
  (drop and recreate one named `CHECK` constraint).
- Later migrations can reliably reference constraints by name.
- Invalid data is rejected even if it bypasses the API (e.g. manual SQL).

**Harder / to watch**

- UUIDs are 16 bytes and awkward to read or type during debugging.
- Ids are assigned by the database, so a new ORM object has no `id` until the
  session is flushed.
- Month precision cannot represent exact days; acceptable for profile data.
- `updated_at` is refreshed by the ORM; raw SQL updates must set it
  themselves. A database trigger can be added later if needed.
