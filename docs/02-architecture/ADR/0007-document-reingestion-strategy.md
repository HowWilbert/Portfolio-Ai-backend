# ADR-0007: Replace documents in place on re-ingestion; don't store original files

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Milestone 6 stores ingested documents, their chunks and embeddings. The
handoff requires that "updating a document does not leave stale chunks in the
retrieval system". Two related questions:

1. **Versioning:** when a candidate uploads a new version of a document, do
   we keep earlier versions?
2. **Original files:** do we store the uploaded PDF/DOCX itself, or only what
   we extracted from it?

Scale: one candidate with a handful of documents. Hosting (Render) has an
ephemeral file system, so storing files would mean the database or an object
store such as S3.

## Decision

1. **Replace in place.** A document has exactly one current version. Uploading
   a replacement (`PUT /api/v1/admin/documents/{id}`) re-runs extraction,
   chunking and embedding, then — in **one transaction** — deletes the old
   chunks, updates the document's metadata and inserts the new chunks.
   Readers see either the complete old version or the complete new one.
   Uploading the identical file re-processes it (e.g. after changing chunk
   settings or the embedding model). The document keeps its id, title and type.
2. **Don't store original files.** Only the extracted chunks (text, location,
   embedding) and file metadata are stored. A SHA-256 checksum of the file is
   kept to detect duplicate uploads (unique per candidate).

Supporting rules:

- Slow work (extraction, embedding API calls) runs **before** the write
  transaction opens, so no database transaction is held during network calls.
- If any step fails, nothing is written; a failed replacement leaves the old
  chunks untouched.
- Each document records `embedding_model` and `embedding_dimensions`, so
  chunks embedded by different models can be detected (ADR-0006).

## Alternatives considered

- **Version history** (a `document_versions` table; chunks belong to a
  version; retrieval filters to the current version). Gives an audit trail and
  rollback, but adds a table, a join or filter on every retrieval query, and
  more ways to accidentally retrieve an old version. Not justified at this
  scale.
- **Store original files** (in PostgreSQL `bytea` or S3). Enables one-click
  re-processing and letting recruiters open the source document. Costs:
  storage design, larger backups, and more sensitive data at rest. Deferred
  until a feature needs it.
- **Match re-uploads by file name** instead of an explicit `PUT`. Fragile:
  names change ("resume_final_v3.pdf") and two different documents can share
  a name.

## Consequences

**Easier**

- Retrieval never sees stale or partial documents; queries need no version filter.
- Simple schema: `documents` 1:N `document_chunks`.

**Harder / to watch**

- No history: a replaced version cannot be restored or audited.
- Re-processing after a model or chunk-setting change requires re-uploading
  each file (trivial with a handful of documents; would need stored originals
  at larger scale).
- Revisit when: multi-candidate support, an audit requirement, or a
  "view source document" feature arrives.
