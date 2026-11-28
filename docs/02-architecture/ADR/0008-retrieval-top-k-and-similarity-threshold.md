# ADR-0008: Retrieval top-K and similarity threshold

- **Status:** Proposed (threshold value awaiting approval)
- **Date:** 2026-11-29

## Context

Retrieval (Milestone 7) returns the stored chunks most similar to a question.
Two parameters shape what the LLM (Milestone 8) will see:

- **top-K:** how many chunks to return at most;
- **minimum similarity** (1 − cosine distance): chunks below it are dropped,
  so retrieval can return "nothing relevant" instead of always K chunks.

The threshold is specific to the embedding model, so it was measured rather
than guessed. Live evaluation (`uv run pytest -m live -s`) on the fictional
sample documents (3 documents, 14 answerable and 5 unanswerable questions;
`data/sample/retrieval_eval.json`) with voyage-4 gave:

| Metric | Value |
|---|---|
| Hit rate @1 / @3 / @5 | 0.93 / 1.00 / 1.00 |
| MRR@5 | 0.96 |
| Best relevant chunk, answerable questions | min **0.317**, mean 0.514 |
| Best chunk, unanswerable questions | max **0.452**, mean 0.347 |
| Best single threshold | 0.34 — still 3 of 19 decisions wrong |

**Ranking is excellent, but the score ranges overlap.** "Kubernetes?"
(unanswerable) scores 0.390 against the Docker deployment text, while "current
CPI?" (answerable) scores only 0.317 against the resume. Similarity measures
*topical closeness*, not *whether a passage contains the answer*, so no
threshold can decide answerability on its own.

## Decision

- **top-K = 5** (`RETRIEVAL_TOP_K`), maximum 20. The relevant chunk was in the
  top 3 for every evaluation question; 5 leaves margin without flooding the
  LLM context.
- **The threshold is a noise floor, not an answerability test.** It should drop
  clearly unrelated chunks but never drop real evidence. Deciding whether the
  retrieved chunks actually answer the question is the LLM's job in
  Milestone 8, under explicit instructions to say when the profile does not
  contain the information.
- **Proposed `RETRIEVAL_MIN_SIMILARITY = 0.25`**: below the lowest relevant
  score observed (0.317) with a margin for unseen questions, while still
  removing clearly unrelated matches (e.g. "Does the candidate speak
  Japanese?" scored 0.241).
- Always filter by candidate and by the current embedding model; use
  pgvector's `hnsw.iterative_scan = strict_order` so filters can't silently
  shrink results.
- No keyword/hybrid search for now: exact-term questions (NSL-KDD, MLflow)
  already rank first.

## Alternatives considered

- **Threshold 0.34** (best accuracy on this small set): rejects 2 of 5
  unanswerable questions but **drops the CPI evidence** (0.317). Losing real
  evidence is the worse error: the assistant would wrongly tell a recruiter
  the information is missing, and the LLM cannot recover a passage it never
  received.
- **No threshold (0.0):** always passes K chunks, even for questions
  completely unrelated to the profile, wasting context and inviting the LLM
  to stretch weak evidence.
- **Hybrid keyword + vector search:** unnecessary at current quality; revisit
  if evaluations show exact-term misses.

## Consequences

- Retrieval favours recall: some loosely related chunks reach the LLM, so
  Milestone 8's prompt must handle "the retrieved passages don't answer this".
- Short factual questions about structured facts (CPI, dates) score low against
  dense document chunks; the structured profile should be given to the LLM
  directly in Milestone 8 rather than relying on document retrieval for them.
- The evaluation set is small (19 questions); Milestone 10's broader evaluation
  may refine both values. Changing the embedding model requires re-measuring.
