# Architecture Decision Records (ADRs)

An ADR records **one significant technical decision**: the context that forced
it, what was decided, the alternatives considered, and the consequences we
accept. ADRs explain *why* the system looks the way it does, long after the
original discussion is forgotten.

## Rules

- One decision per file, numbered sequentially: `NNNN-short-title.md`.
- ADRs are **not edited** once accepted. To change a decision, write a new ADR
  that supersedes the old one, and set the old one's status to
  `Superseded by ADR-NNNN`.
- Write an ADR **before** a substantial change to the architecture, technology
  stack, database design, API contract, RAG design or scoring methodology.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-postgresql-with-pgvector.md) | PostgreSQL with pgvector as the single database | Accepted |
| [0002](0002-synchronous-sqlalchemy-with-psycopg3.md) | Synchronous SQLAlchemy with the psycopg 3 driver | Accepted |
| [0003](0003-schema-conventions.md) | Database schema conventions | Accepted |
| [0004](0004-pypdfium2-for-pdf-extraction.md) | pypdfium2 instead of PyMuPDF for PDF text extraction | Accepted |
| [0005](0005-interim-admin-api-key.md) | Interim admin authentication with a shared API key | Accepted (interim) |
| [0006](0006-embedding-model-voyage-4.md) | Voyage AI `voyage-4` (1,024 dimensions) as the embedding model | Accepted |
| [0007](0007-document-reingestion-strategy.md) | Replace documents in place on re-ingestion; don't store original files | Accepted |
| [0008](0008-retrieval-top-k-and-similarity-threshold.md) | Retrieval top-K and similarity threshold | Accepted |
| [0009](0009-llm-provider-groq-gpt-oss-120b.md) | Groq `openai/gpt-oss-120b` for grounded answer generation | Accepted |
| [0010](0010-public-chat-access-and-rate-limiting.md) | Public chat access, candidate selection and rate limiting | Accepted |

## Template

```markdown
# ADR-NNNN: Title

- **Status:** Proposed | Accepted | Superseded by ADR-NNNN
- **Date:** YYYY-MM-DD

## Context
What problem or force requires a decision?

## Decision
What we decided.

## Alternatives considered
Other options and why they were not chosen.

## Consequences
What becomes easier, what becomes harder, and what we must watch for.
```
