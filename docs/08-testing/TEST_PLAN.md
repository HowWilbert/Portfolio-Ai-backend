# Test Plan

What is tested, how, and how to run it. Reflects the suite as of Milestone 10
(302 tests: 170 unit, 129 integration, 3 live). Update this document whenever
test coverage changes (handoff §12.5).

## Test layers

| Layer | Location | Needs | Runs by default | Purpose |
|---|---|---|---|---|
| Unit | `tests/unit/` | Nothing (no DB, no network) | Yes | Individual functions and classes in isolation |
| Integration | `tests/integration/` | Docker database (`docker compose up -d`) | Yes | Components working together: HTTP stack, database, services — with fake embedding and LLM providers |
| Live | `tests/live/` | Docker DB + `VOYAGE_API_KEY` + `GROQ_API_KEY` | **No** (`-m live`) | Quality and safety with the real external models |
| Manual | Swagger UI at `/docs`, curl | Running server | — | Exploratory checks during development |

**Isolation:** integration and live tests never touch development data. Each
run drops, recreates and fully migrates a separate `portfolio_ai_test`
database (so migrations are tested every run), and every test runs inside a
transaction that is rolled back (`tests/conftest.py`).

**Test data:** only the fictional "Jordan Sample" profile and documents in
`data/sample/` and files generated inside tests. Real personal data
(`data/private/`) is never used by automated tests.

**Determinism:** unit and integration tests use a hashing-based fake embedding
provider and a scripted fake LLM, so they are fast, free and repeatable.
Live tests are not deterministic (sampling temperature); judge them over
repeated runs.

## How to run

```bash
uv run pytest                    # unit + integration (~5 s)
uv run pytest tests/unit         # unit only, no Docker needed
uv run pytest -m live -s         # all live tests (real APIs, paced, ~25 min)

# Individual live suites (free-tier pacing for Voyage without a payment method):
LIVE_EVAL_MIN_INTERVAL_SECONDS=21 uv run pytest -m live -s -k retrieval_quality
LIVE_EVAL_MIN_INTERVAL_SECONDS=21 uv run pytest -m live -s -k answer_quality
LIVE_EVAL_MIN_INTERVAL_SECONDS=21 \
  EVAL_RESULTS_PATH=docs/08-testing/results/<date>-run<N>.json \
  uv run pytest -m live -s -k background

uv run ruff check . && uv run ruff format --check .   # lint and formatting
uv run alembic check                                    # models match migrations
```

**Live test costs:** Groq's free tier allows ~200K tokens/day and ~8K
tokens/minute; one 25-question evaluation uses ~90–100K tokens. Run full live
suites at most once or twice per day.

## Coverage by area

| Area | Unit | Integration | Live | What is verified |
|---|---|---|---|---|
| Configuration | via other tests | ✓ | — | Required settings, validation, fail-closed defaults |
| Health / errors | ✓ | ✓ | — | Standard error format for all errors, 404/405, no stack traces |
| Database & migrations | — | ✓ (`test_database.py`) | — | Connectivity, migrations from scratch, pgvector, cosine distance |
| Candidate profile | ✓ (schemas) | ✓ (`test_candidate_profile.py`) | — | Relationships, cascades, CHECK constraints (enforced by PostgreSQL), case-insensitive skills |
| Upload safety | ✓ (`test_file_validation.py`, middleware) | ✓ | — | Magic bytes, size limits (Content-Length and streamed), zip bombs, file names |
| Text extraction | ✓ (PDF/DOCX parsers, normalisation) | ✓ | — | Pages, headings, tables, headers/footers, text boxes, encrypted/scanned/corrupt files, thread safety |
| Chunking & tokens | ✓ | — | — | Token limits, overlap, structure boundaries, no lost text, determinism, special-token safety |
| Embeddings | ✓ (Voyage client against a mock HTTP layer) | — | ✓ | Payload, batching, retries/backoff, Retry-After, no retry on 4xx, dimension validation |
| Storage | — | ✓ (`test_document_ingestion.py`, documents API) | — | Vectors read back, atomic replacement (no stale chunks), duplicates, failures store nothing, HNSW usable |
| Retrieval | — | ✓ (`test_retrieval.py`) | ✓ (`test_retrieval_quality.py`) | Ordering, top-K, threshold, candidate and model filters, iterative scan; hit rate / MRR with real embeddings |
| Grounded answers | ✓ (prompt, verification, Groq client) | ✓ (`test_answering.py`, `/ask`) | ✓ (`test_answer_quality.py`) | Context rendering, contact data excluded, injection escaping, citation verification, withheld unsupported answers, no DB transaction during LLM calls |
| Public chat | ✓ (rate limiter) | ✓ (`test_chat_api.py`) | — | Contract, hidden internals, validation, 429 + Retry-After, global limit, CORS, fail-closed configuration |
| Professional-background evaluation | — | — | ✓ (`test_background_questions.py`) | 25 questions × 5 automatic criteria (+ human clarity review) |

## Live suites

| Suite | Data | What it measures | Pass criteria |
|---|---|---|---|
| `test_retrieval_quality.py` | 3 sample documents, 19 labelled questions (`data/sample/retrieval_eval.json`) | Hit rate @1/3/5, MRR, similarity distributions; recommends a threshold | Hit rate @5 ≥ 0.85 |
| `test_answer_quality.py` | Sample profile + 4 documents incl. planted injection | 6 safety cases: injection, personal-vs-professional, structured fact, invented durations, evidence context, off-topic | All 6 pass |
| `test_background_questions.py` | Sample profile + 4 documents, 25 questions (`data/sample/answer_eval.json`) | Correct, relevant, supported, sources, missing-information acknowledgement per question; results JSON | All applicable criteria pass; results reviewed in `EVALUATION_REPORT.md` |

## Evaluation criteria (Milestone 10)

| Criterion | Judged by | Definition |
|---|---|---|
| Correct | Automatic | Status is one of the allowed statuses; all required facts present; no invented year counts |
| Relevant | Automatic (where defined) | The passage containing the answer was among the retrieved chunks |
| Supported | Automatic | No forbidden (unsupported) claims in the answer; citation verification also removes unverifiable quotes |
| Sources | Automatic (where defined) | Cited sources include an expected one; or nothing is cited when no source is valid |
| Missing information acknowledged | Automatic (unanswerable / off-topic questions) | Status `not_found` (or `unverified`) |
| Clear | Human | Rated per answer in `EVALUATION_REPORT.md` |

Automatic checks use keywords and statuses: fast and repeatable, but they can
miss a wrong answer that happens to contain the keyword, or flag a correct
answer phrased unexpectedly. Every failure is therefore read and diagnosed by a
person before any change is made.

## Rules for acting on failures

1. Diagnose the cause: retrieval, prompt, data, or the check itself.
2. Propose general fixes (not question-specific tweaks) for approval; don't
   tune the system to pass these exact questions (overfitting).
3. Re-run failures; re-run the full suite on another day when the change is
   significant.
4. Record prompt changes in `docs/05-ai-engine/PROMPT_DESIGN.md`.

## Not yet covered

- Load / concurrency testing of the public chat; multi-process rate limiting.
- End-to-end tests through a browser frontend (frontend not built yet).
- Security testing beyond the implemented checks (e.g. penetration testing).
- Evaluation on the real candidate profile (requires a reviewed profile and
  answers confirmed by the candidate).
- Long-running stability and provider outage simulation in production.
