# ADR-0001: PostgreSQL with pgvector as the single database

- **Status:** Accepted
- **Date:** 2026-11-27

## Context

Portfolio AI stores two kinds of candidate information:

1. **Structured data:** candidate, education, skills, projects, experience,
   certifications, achievements and document metadata. This data has
   relationships (a candidate has many projects; projects use many skills),
   needs integrity rules (unique, required, valid references) and is queried
   with filters, sorting and joins.
2. **Unstructured data:** resumes, project write-ups and reports, which are
   split into chunks and converted to embeddings for semantic retrieval (RAG).

Evidence-based answers are a core product requirement: every retrieved chunk
must link back to its source document, and through it to the candidate's
structured records. When a document is re-uploaded, its old chunks must be
replaced without leaving stale data in retrieval.

## Decision

Use **PostgreSQL** as the single database for both kinds of data, with the
**pgvector** extension providing the `vector` column type and similarity
search (cosine distance) for embeddings.

- Structured data lives in normal relational tables.
- Each chunk's text, source metadata and embedding live in the same row of a
  chunk table, related to its document by a foreign key.
- The extension is enabled by an Alembic migration (`0001`), so every
  environment (local, test, production) is set up the same way.
- For local development, PostgreSQL runs in Docker using the pinned image
  `pgvector/pgvector:0.8.7-pg18` (see `docker-compose.yml`), so every developer
  gets an identical database with pgvector pre-installed.

## Alternatives considered

- **Relational tables only, embeddings stored as arrays and compared in
  Python.** Rejected: every search would load all embeddings into application
  memory; no indexing; does not scale beyond trivial data sizes.
- **Installing PostgreSQL and pgvector directly on the developer machine
  (Homebrew) for local development.** Rejected in favour of Docker: the
  pgvector build must match the PostgreSQL version, setup differs per machine,
  and resetting to a clean database is manual.

## Consequences

**Easier**

- Document, chunk and embedding writes happen in **one transaction**: a
  re-ingestion either fully replaces old chunks or changes nothing.
- Retrieval results join directly to documents and structured records,
  supporting evidence references in answers.
- One system to deploy, secure, back up and monitor.
- Schema changes, including vector columns and indexes, are versioned with
  Alembic like everything else.

**Harder / to watch**

- The embedding model chosen in Milestone 5 fixes the `vector(N)` column
  dimension. Changing models later requires a migration and re-embedding all
  chunks; this deserves its own ADR when the model is selected.
- Vector search performance depends on choosing an appropriate index (e.g.
  HNSW) in Milestone 6; this will be measured against real query patterns.
- The production host must support the pgvector extension.
- Local development requires Docker Desktop to be running.
