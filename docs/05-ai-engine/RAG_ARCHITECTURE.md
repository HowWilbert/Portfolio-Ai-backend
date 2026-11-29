# RAG Architecture

How Portfolio AI prepares candidate documents for retrieval and (in later
milestones) answers questions from them. This document grows with each
milestone and describes only what is implemented, plus clearly marked
next steps.

| Stage | Status | Milestone |
|---|---|---|
| Text extraction | Implemented | 4 — see [DOCUMENT_INGESTION.md](../03-backend/DOCUMENT_INGESTION.md) |
| Chunking | Implemented | 5 |
| Embedding generation | Implemented | 5 |
| Storing chunks and vectors (pgvector) | Implemented | 6 |
| Retrieval (similarity search) | Implemented | 7 |
| **Grounded answer generation (LLM)** | **Implemented** | **8** |

## Pipeline so far

```
PDF / DOCX ──► extract (M4) ──► ExtractedDocument: segments with page / heading
           ──► chunk (M5)   ──► Chunk: index, text, token_count, page_number, heading
           ──► embed (M5)   ──► one 1,024-dimension vector per chunk
           ──► store (M6)   ──► documents + document_chunks tables (vector column)
```

Code: `ingestion/tokens.py`, `ingestion/chunking.py`,
`ai/embeddings/` (provider interface and implementations),
`services/document_processing.py` (chunk + embed),
`services/document_ingestion.py` (the full pipeline including storage),
`models/document.py`, `repositories/documents.py`.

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

## Storage (Milestone 6)

```
candidates ──1:N──► documents ──1:N──► document_chunks
                    (metadata,          (text, page/heading,
                     sha256, model)      embedding vector(1024))
```

Each chunk stores its **text and location next to its vector**: retrieval
finds chunks by vector, and the text and location are the citable evidence.
Table details: [DATA_DICTIONARY.md](../04-database/DATA_DICTIONARY.md).

**Ingestion order** (`services/document_ingestion.py`):

1. Cheap checks: the candidate exists; the file (by SHA-256) isn't already
   stored for this candidate (`409 document_already_exists`).
2. End the read transaction.
3. Extract → chunk → embed — slow, includes the Voyage API call, **no
   transaction open**.
4. One short transaction writes the document and all chunks.

Anything failing before the commit stores nothing.

**Re-ingestion** (`PUT /api/v1/admin/documents/{id}`): same steps, then in one
transaction delete the old chunks, update the document, insert the new ones.
Searches see the whole old version or the whole new one — never stale or
partial evidence ([ADR-0007](../02-architecture/ADR/0007-document-reingestion-strategy.md)).

**Vector index:** HNSW with `vector_cosine_ops` on `document_chunks.embedding`
(pgvector's HNSW supports up to 2,000 dimensions; we use 1,024). HNSW is
*approximate*: much faster on large tables, but it can occasionally miss a
close match. At our size PostgreSQL usually scans all rows exactly instead.

**Configuration guard:** the column is fixed at 1,024 dimensions. Ingestion
refuses to start (`503 embedding_configuration_error`) if the provider's
dimension differs, before any work or API call.

**Precision:** pgvector stores 32-bit floats, so stored values match the
provider's output to about 7 significant digits.

**Verified with real data:** the candidate's resume (3 chunks, voyage-4).
Ranking stored chunks by cosine distance to "Has the candidate worked on
phishing or security projects?" put the Network Security chunk first
(distance 0.494 vs 0.673 next); "experience with healthcare data?" put the
Docstribe/healthcare chunk first (0.478 vs 0.717).

## Retrieval (Milestone 7)

Code: `ai/retrieval/retriever.py` (`retrieve_chunks`). Independent of the LLM:
it returns evidence and can be tested and evaluated on its own.

```
question ──► embed_query (input_type="query")
         ──► SELECT chunk + document fields, 1 - (embedding <=> :q) AS similarity
             WHERE candidate_id = :candidate AND embedding_model = :model
               [AND document_type IN (...)]
             ORDER BY embedding <=> :q LIMIT :top_k
         ──► drop chunks with similarity < min_similarity
         ──► RetrievedChunk(text, similarity, page/heading, document id/title/type/file)
```

| Concern | Behaviour |
|---|---|
| Score | `similarity = 1 − cosine distance`; higher is more relevant |
| top-K | `RETRIEVAL_TOP_K` (default 5, max 20) |
| Threshold | `RETRIEVAL_MIN_SIMILARITY` = 0.25 — a noise floor, see below |
| Filters | Candidate (always), current embedding model and dimensions (always; ADR-0006), document types (optional) |
| Filtered HNSW search | `SET LOCAL hnsw.iterative_scan = strict_order`: the index keeps searching until enough rows pass the filters, in exact distance order. Without it, an approximate index search can return fewer than K rows once many candidates share the table. |
| Empty result | Means "nothing relevant found" — the basis for acknowledging missing information |

**Evaluation** (opt-in, real Voyage): `uv run pytest -m live -s` ingests the
fictional sample documents (`data/sample/documents/`) into the test database
and runs `data/sample/retrieval_eval.json` (14 answerable, 5 unanswerable
questions). On accounts with low Voyage rate limits, set
`LIVE_EVAL_MIN_INTERVAL_SECONDS=21` to pace requests (4 API requests total:
3 documents + all questions in one batch via `embed_queries`).

Results with voyage-4:

| Metric | Value |
|---|---|
| Hit rate @1 / @3 / @5 | 0.93 / 1.00 / 1.00 |
| MRR@5 | 0.96 |
| Best relevant similarity (answerable) | min 0.317, mean 0.514 |
| Best similarity (unanswerable) | max 0.452, mean 0.347 |

**Interpretation:** ranking is excellent, but scores of answerable and
unanswerable questions overlap — similarity measures topical closeness, not
whether a passage contains the answer ("Kubernetes?" is close to Docker
deployment text). So the threshold is a **noise floor** that must never drop
real evidence; deciding whether retrieved passages actually answer the
question is the LLM's job in Milestone 8
([ADR-0008](../02-architecture/ADR/0008-retrieval-top-k-and-similarity-threshold.md)).
Exact-term questions (NSL-KDD, MLflow) rank first, so keyword/hybrid search
isn't needed yet.

**Structured facts:** short factual questions ("current CPI?") score lowest
against dense document chunks. The structured profile (Milestone 3 tables)
is not embedded; Milestone 8 should give it to the LLM directly.

**Admin search endpoint:** `POST /api/v1/admin/candidates/{id}/search` — see
[API_SPECIFICATION.md](../06-api/API_SPECIFICATION.md).

## Grounded answer generation (Milestone 8)

Code: `services/answering.py` (orchestration and verification),
`ai/prompts/grounded_answer.py` (prompt, context rendering, output schema),
`ai/llm/` (provider interface, Groq provider, fake provider).
Model: Groq `openai/gpt-oss-120b` ([ADR-0009](../02-architecture/ADR/0009-llm-provider-groq-gpt-oss-120b.md)).
Prompt details: [PROMPT_DESIGN.md](PROMPT_DESIGN.md).

```
question
  ├─► retrieve_chunks (top 5, threshold 0.25)      → D1..D5
  ├─► structured profile from the database          → P1..Pn (context-labelled facts)
  ▼     (read transaction ends here: no DB connection held during the LLM call)
LLM (strict JSON): {status, answer, evidence[{source_id, quote}]}
  ▼
verify_draft: unknown ids removed · quotes must appear in the cited source
              · answer with no verified evidence → withheld ("unverified")
  ▼
AnswerResult: status, answer, verified evidence with document/page or profile
              record, rejected count, model, prompt version, token usage
```

| Status | Meaning |
|---|---|
| `answered` / `partially_answered` | Supported by at least one verified quote |
| `not_found` | The profile doesn't contain the information (never "the candidate lacks it") |
| `unverified` | The model claimed an answer but no evidence survived verification; the answer is withheld and a fixed safe message is returned |

**Why the structured profile is given directly:** for one candidate it is
small (~1.6K tokens for the real profile), and structured facts (CPI, dates,
experience types) score poorly in document retrieval (ADR-0008). Giving it
directly keeps those answers reliable and lets every fact carry its context
label (personal / internship / professional).

**Prompt injection:** source text and the question are wrapped in tags and
HTML-escaped; the instructions (system message) say tagged content is data;
verification blocks unsupported claims. Live checks include a planted
injection document.

**Cost and limits (measured):** ~3.5K input and ~150–200 output tokens per
question; with Groq's listed 8K tokens/minute, about two questions per minute.
Each question also makes one Voyage embedding request.

**Live checks** (opt-in): `uv run pytest -m live -s -k answer` — six safety
cases on the fictional sample data (injection, personal-vs-professional,
structured fact, invented durations, evidence context, off-topic).

## Public chat (Milestone 9)

`POST /api/v1/chat` exposes the answer service to recruiters:

```
router (api/v1/chat.py)      validate · rate-limit (per IP + global) · map to public schema
  └─► services/chat.py       resolve PUBLIC_CANDIDATE_ID · log request facts
        └─► services/answering.py   retrieval → LLM → verification (above)
```

The public response carries `answer`, `status` and verified `sources`
(type, title, location, quote) — no internal ids, model or prompt version.
Access, limits and CORS: [ADR-0010](../02-architecture/ADR/0010-public-chat-access-and-rate-limiting.md).
Measured end-to-end latency on the real profile: ~1.6 s per question.

## Evaluation (Milestone 10)

25 professional-background questions were evaluated with real models on the
fictional sample profile: **23/25 passed**, with **0 unsupported claims**, 5/5
relevant retrieval and 4/4 missing-information acknowledgements. Chunk size
and threshold needed no change. Two findings are deferred as known issues:
Unicode dashes (such as U+2011) break citation matching, and project answers
can leave out team context. See
[EVALUATION_REPORT.md](../08-testing/EVALUATION_REPORT.md).

## Known limitations

- Chunk size and overlap are defaults that Milestone 10's evaluation found
  adequate (5/5 relevant retrieval); they are not systematically tuned.
- Citation verification normalises Unicode with NFKC, which doesn't map
  non-breaking hyphens (U+2011) to `-`, so a correct quote can be rejected
  ([EVALUATION_REPORT.md § 5.1](../08-testing/EVALUATION_REPORT.md)).
- PDF line wraps are preserved as line breaks, so a "line" piece can be a
  fragment of a sentence.
- Sentence splitting uses punctuation (`.`, `!`, `?`), so abbreviations like
  "e.g." may split early (harmless: pieces are re-joined when packed).
