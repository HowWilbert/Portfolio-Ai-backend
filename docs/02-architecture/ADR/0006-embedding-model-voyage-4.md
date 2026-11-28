# ADR-0006: Voyage AI `voyage-4` (1,024 dimensions) as the embedding model

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Retrieval (RAG) needs an embedding model to turn document chunks and
recruiter questions into vectors. The choice is long-lived:

- The vector dimension fixes the size of the pgvector column (Milestone 6).
- Vectors from different models are not comparable, so changing models means
  re-embedding every stored chunk and migrating the column.

Constraints and facts considered (checked November 2026):

- The project already has a Groq key (for the LLM), but Groq's embedding
  support is not confirmed by its official documentation.
- Anthropic does not offer an embedding model.
- Qdrant's embedding options (Cloud Inference, FastEmbed) either require
  storing vectors in Qdrant, which conflicts with
  [ADR-0001](0001-postgresql-with-pgvector.md), or are a self-hosted model (the
  local option below).
- pgvector's HNSW index supports at most 2,000 dimensions for the `vector` type.
- Data volume is small (one candidate: thousands of tokens), so cost is
  dominated by free allowances, not per-token prices.

## Decision

Use **Voyage AI `voyage-4`** with **1,024-dimension** float vectors.

- Documents are embedded with `input_type="document"`, queries with
  `input_type="query"`.
- The provider is behind the `EmbeddingProvider` interface
  (`ai/embeddings/base.py`) and selected by `EMBEDDING_PROVIDER`; a
  deterministic `fake` provider is used for tests and offline work.
- Model and dimension are configuration (`EMBEDDING_MODEL`,
  `EMBEDDING_DIMENSIONS`), but changing them requires a migration and
  re-embedding (see Consequences).

## Alternatives considered

| Option | Why not chosen |
|---|---|
| `voyage-4-lite` | Cheaper ($0.02 vs $0.06 per million tokens after the free allowance), slightly lower quality. Cost is irrelevant at our volume, so quality wins. |
| Google `gemini-embedding-001` | 3,072 dimensions by default must be reduced (768/1,536) to fit pgvector's HNSW limit; free-tier terms were unclear in current sources. |
| Local model via FastEmbed (e.g. bge-small, 384 dims) | No API key, data stays on our server, free. Lower retrieval quality, adds ~100 MB+ of model files and memory to small hosting instances. Reconsider if data must never leave our infrastructure. |
| OpenAI `text-embedding-3-small` | Comparable option, but requires a separate paid account; no advantage over Voyage here. |

## Consequences

**Easier**

- Strong retrieval quality; 200 million free tokens on current Voyage models
  makes cost negligible for a single-candidate product.
- 1,024 dimensions fit pgvector's HNSW index with room to spare.
- Tests and local development need no network or key (fake provider).

**Harder / to watch**

- **Candidate text is sent to Voyage AI** (a third party, owned by MongoDB)
  for embedding. Review Voyage's data-usage settings and opt out of training
  on API data if offered.
- **Changing model or dimension later** requires: a new ADR, a migration
  changing `vector(1024)`, and re-embedding every chunk. Vectors from
  different models must never be mixed; Milestone 6 should store the model
  name with each chunk to make this detectable.
- External dependency: Voyage outages or rate limits surface as
  `502 embedding_provider_error` after retries; ingestion must be retryable.
- Voyage does not document whether vectors are unit-length; we use cosine
  distance, which is independent of vector length.

## Sources

- Voyage pricing: https://docs.voyageai.com/docs/pricing
- Voyage embeddings API reference: https://docs.voyageai.com/reference/embeddings-api
- Voyage models: https://www.mongodb.com/docs/voyageai/models/
- Qdrant embedding providers: https://qdrant.tech/documentation/embeddings/
- Gemini Embedding: https://developers.googleblog.com/gemini-embedding-available-gemini-api/
