# RAG Architecture

How Portfolio AI prepares candidate documents for retrieval and (in later
milestones) answers questions from them. This document grows with each
milestone and describes only what is implemented, plus clearly marked
next steps.

| Stage | Status | Milestone |
|---|---|---|
| Text extraction | Implemented | 4 — see [DOCUMENT_INGESTION.md](../03-backend/DOCUMENT_INGESTION.md) |
| **Chunking** | **Implemented** | **5** |
| **Embedding generation** | **Implemented** | **5** |
| Storing chunks and vectors (pgvector) | Planned | 6 |
| Retrieval (similarity search) | Planned | 7 |
| Grounded answer generation (LLM) | Planned | 8 |

## Pipeline so far

```
PDF / DOCX ──► extract (M4) ──► ExtractedDocument: segments with page / heading
           ──► chunk (M5)   ──► Chunk: index, text, token_count, page_number, heading
           ──► embed (M5)   ──► one 1,024-dimension vector per chunk
           ──► store (M6)   ──► documents + document_chunks tables (vector column)
```

Code: `ingestion/tokens.py`, `ingestion/chunking.py`,
`ai/embeddings/` (provider interface and implementations),
`services/document_processing.py` (orchestration).

## Tokens

Models process *tokens* (frequent word pieces), not characters; limits and
prices are per token. Chunk sizes are measured with tiktoken's `o200k_base`
encoding as a neutral counter (`ingestion/tokens.py`). Voyage's tokenizer
counts slightly differently, which doesn't matter: chunks (<= 400 tokens) are
far below Voyage's 32,000-token limit per text.

Security note: text such as `<|endoftext|>` in an uploaded document is
counted as ordinary text. tiktoken's default would raise an error, letting a
crafted document crash ingestion.

## Chunking

**Why:** one vector per document is a blurry average of everything in it.
Small, self-contained chunks let retrieval find the specific passage that
answers a question, and those passages become the evidence shown to recruiters.

**Settings:** `CHUNK_MAX_TOKENS=400`, `CHUNK_OVERLAP_TOKENS=60` (15%).
A one-page resume (~900 tokens) becomes about 3 chunks.

**Algorithm** (`ingestion/chunking.py`, deterministic):

1. **Never cross a segment** (PDF page / DOCX section), so every chunk's page
   number or heading is exact.
2. **Split by structure, coarsest first**, going finer only when a piece is
   still over the limit:
   paragraphs (`\n\n`) → lines (`\n`) → sentences → words → tokens
   (the last resort, only for a single "word" longer than the limit).
3. **Pack** pieces greedily into chunks of at most `CHUNK_MAX_TOKENS`,
   re-joining them with their original separators (paragraph breaks survive).
4. **Overlap:** each new chunk starts with the last *whole* pieces (lines or
   sentences) of the previous chunk, up to `CHUNK_OVERLAP_TOKENS`, so an idea
   spanning a boundary appears complete in at least one chunk. Overlap never
   starts mid-sentence.

**Context header for embedding:** the text sent to the embedding model is
prefixed with where the chunk comes from, e.g. `resume.pdf · page 1` or
`report.docx · Architecture`. This gives the model context and improves
retrieval. The stored evidence text (`chunk.text`) has no header.

## Embeddings

An embedding model maps text to a fixed-length vector; texts with similar
meaning get vectors with a small **cosine distance**. Retrieval (M7) will
embed the question and find the closest chunks.

**Model:** Voyage AI `voyage-4`, 1,024 dimensions ([ADR-0006](../02-architecture/ADR/0006-embedding-model-voyage-4.md)).

**Asymmetric embedding:** chunks are embedded with `input_type="document"`,
questions with `input_type="query"`; Voyage tunes each for retrieval.

**Provider interface** (`ai/embeddings/base.py`): `embed_documents(texts)`,
`embed_query(text)`, plus `name`, `model`, `dimensions`. Selected by
`EMBEDDING_PROVIDER`:

| Provider | Use |
|---|---|
| `voyage` | Real embeddings (requires `VOYAGE_API_KEY`) |
| `fake` | Tests and offline development: deterministic word-hashing vectors. Texts sharing words are similar; it has no understanding of meaning. Never for production. |

If `voyage` is selected without a key, embedding fails with
`503 embedding_not_configured`; it never silently falls back to fake vectors.

**Voyage client behaviour** (`ai/embeddings/voyage.py`):

| Concern | Behaviour |
|---|---|
| Batching | `EMBEDDING_BATCH_SIZE` texts per request (default 128; Voyage allows 1,000 texts / 320K tokens for voyage-4) |
| Timeouts | `EMBEDDING_TIMEOUT_SECONDS` per request (default 30) |
| Retries | Up to `EMBEDDING_MAX_RETRIES` (default 4) on 429, 500, 502, 503, 504, timeouts and connection errors |
| Backoff | Exponential with jitter: 0.5–1s, 1–2s, 2–4s, 4–8s … capped at 20s; a `Retry-After` header is honoured if sent |
| No retry | 400 (bad request), 401/403 (credentials) — repeating can't help |
| Truncation | `truncation=false`: an over-long text is an error, never silently cut (cut text would lose evidence) |
| Validation | Vector count = text count, every vector has 1,024 finite numbers |
| Errors | `502 embedding_provider_error` with a generic message; details are logged server-side |

Voyage does not document whether its vectors are unit-length. Cosine
distance is independent of vector length, so retrieval is correct either way.

## Previewing

`POST /api/v1/admin/documents/extract?chunk=true` returns the chunks;
`?embed=true` also embeds them and returns the first 8 values of each vector.
Nothing is stored. See [API_SPECIFICATION.md](../06-api/API_SPECIFICATION.md).

## Next (Milestone 6)

- `documents` and `document_chunks` tables; `embedding vector(1024)` column.
- Re-ingesting a document replaces its chunks in one transaction (no stale
  evidence).
- A vector index (HNSW, cosine) — pgvector's HNSW index supports up to 2,000
  dimensions, which 1,024 fits.

## Known limitations

- Chunk size and overlap are reasonable defaults, not yet tuned; Milestone 10's
  evaluation will show whether to change them.
- PDF line wraps are preserved as line breaks, so a "line" piece can be a
  fragment of a sentence.
- Sentence splitting uses punctuation (`.`, `!`, `?`), so abbreviations like
  "e.g." may split early (harmless: pieces are re-joined when packed).
