# Portfolio AI — Backend

Backend for **Portfolio AI**, an evidence-based AI assistant that lets recruiters
ask questions about a candidate's professional profile and evaluate role fit
against job descriptions.

Built with Python, FastAPI, SQLAlchemy and PostgreSQL + pgvector.
See [docs/01-product/PRD.md](docs/01-product/PRD.md) for the product requirements
and [docs/02-architecture/ADR/](docs/02-architecture/ADR/) for key technical decisions.

## Prerequisites

- macOS (other platforms should work but are untested)
- [uv](https://docs.astral.sh/uv/) — Python package and project manager
  (`brew install uv`)
- Python 3.13 — uv installs it automatically if missing
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) — runs the
  local PostgreSQL database (must be running)

## Setup

```bash
# 1. Install all dependencies (runtime + dev) into a local .venv
uv sync

# 2. Create your local environment file (required: holds DATABASE_URL)
cp .env.example .env
#    To use admin endpoints, set ADMIN_API_KEY in .env (32+ characters):
#    python3 -c "import secrets; print(secrets.token_urlsafe(32))"

# 3. Start PostgreSQL + pgvector in Docker (runs in the background)
docker compose up -d

# 4. Apply database migrations (creates the schema, enables pgvector)
uv run alembic upgrade head

# 5. (Optional) Load the fictional sample candidate profile
uv run python -m portfolio_ai.db.seed data/sample/candidate_profile.json
```

## Run the application

```bash
uv run uvicorn portfolio_ai.main:app --reload
```

`--reload` restarts the server when code changes — use it for local development only.

Then verify:

| URL | Expected |
|---|---|
| http://127.0.0.1:8000/health | `{"status":"healthy","application":"Portfolio AI"}` |
| http://127.0.0.1:8000/docs | Interactive Swagger API documentation |

All endpoints, request/response shapes and error codes are documented in
[docs/06-api/API_SPECIFICATION.md](docs/06-api/API_SPECIFICATION.md).

### Try document text extraction

Admin endpoints need the `X-Admin-API-Key` header (interim scheme, see
[ADR-0005](docs/02-architecture/ADR/0005-interim-admin-api-key.md)). In Swagger,
click **Authorize** and paste your `ADMIN_API_KEY`, then use
`POST /api/v1/admin/documents/extract`. Or with curl:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/admin/documents/extract \
  -H "X-Admin-API-Key: $(grep '^ADMIN_API_KEY=' .env | cut -d= -f2-)" \
  -F "file=@data/private/your-resume.pdf"
```

Nothing is stored; the response shows the extracted text per page (PDF) or
section (DOCX). How files are validated and processed:
[docs/03-backend/DOCUMENT_INGESTION.md](docs/03-backend/DOCUMENT_INGESTION.md).

Add query parameters to preview the RAG preparation steps:

| URL suffix | Adds to the response |
|---|---|
| `?chunk=true` | The retrieval chunks (≤ 400 tokens, 60-token overlap) |
| `?embed=true` | Chunks plus an embedding for each (first 8 values shown) |

`embed=true` calls Voyage AI and needs `VOYAGE_API_KEY` in `.env` (create one
at https://dashboard.voyageai.com). For offline work set
`EMBEDDING_PROVIDER=fake`. Details:
[docs/05-ai-engine/RAG_ARCHITECTURE.md](docs/05-ai-engine/RAG_ARCHITECTURE.md).

### Store documents for retrieval

The `/extract` endpoint stores nothing. To **ingest** a document (extract,
chunk, embed with Voyage and store in PostgreSQL), upload it for a candidate:

```bash
KEY=$(grep '^ADMIN_API_KEY=' .env | cut -d= -f2-)
# 1. Find the candidate's id
curl -s -H "X-Admin-API-Key: $KEY" http://127.0.0.1:8000/api/v1/admin/candidates
# 2. Upload
curl -X POST "http://127.0.0.1:8000/api/v1/admin/candidates/<candidate-id>/documents" \
  -H "X-Admin-API-Key: $KEY" \
  -F "file=@data/private/your-resume.pdf" -F "document_type=resume"
```

Then `GET /api/v1/admin/documents/{id}` shows the stored chunks, `PUT` with a
new file replaces it (old chunks are swapped atomically), and `DELETE`
removes it. Uploading the same file twice returns `409`. See the
[API specification](docs/06-api/API_SPECIFICATION.md#candidates-and-stored-documents-admin)
and [ADR-0007](docs/02-architecture/ADR/0007-document-reingestion-strategy.md).

### Search stored documents

Ask a question and see which stored chunks retrieval would use as evidence:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/admin/candidates/<candidate-id>/search" \
  -H "X-Admin-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"query": "What MLOps tools has the candidate used?", "top_k": 3}'
```

Results are ranked by similarity (1 = identical meaning); an empty list means
nothing relevant was found. See
[RAG_ARCHITECTURE.md § Retrieval](docs/05-ai-engine/RAG_ARCHITECTURE.md#retrieval-milestone-7).

### Public chat

The recruiter-facing endpoint (no admin key). Set `PUBLIC_CANDIDATE_ID` in
`.env` to the candidate's id first:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Has the candidate worked with healthcare data?"}'
```

Returns `answer`, `status` and verified `sources`. Rate-limited per visitor
and overall (defaults: 5/min and 50/day per IP, 2/min overall to match Groq's
free tier) — `429` with `Retry-After` when exceeded. For a browser frontend,
set `CORS_ALLOWED_ORIGINS`. Contract:
[API specification](docs/06-api/API_SPECIFICATION.md#post-apiv1chat);
decisions: [ADR-0010](docs/02-architecture/ADR/0010-public-chat-access-and-rate-limiting.md);
production notes: [DEPLOYMENT_NOTES.md](docs/09-deployment/DEPLOYMENT_NOTES.md).

### Ask questions (grounded answers)

Ask a question and get an answer built only from the candidate's profile and
documents, with verified evidence:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/admin/candidates/<candidate-id>/ask" \
  -H "X-Admin-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"question": "Has the candidate used FastAPI professionally?"}'
```

Needs `GROQ_API_KEY` in `.env` (LLM: Groq `openai/gpt-oss-120b`,
[ADR-0009](docs/02-architecture/ADR/0009-llm-provider-groq-gpt-oss-120b.md))
and `VOYAGE_API_KEY`. Recommended: enable Zero Data Retention in Groq's data
controls. Groq's free tier allows roughly two questions per minute. See
[RAG_ARCHITECTURE.md § Grounded answer generation](docs/05-ai-engine/RAG_ARCHITECTURE.md#grounded-answer-generation-milestone-8)
and [PROMPT_DESIGN.md](docs/05-ai-engine/PROMPT_DESIGN.md).

## Run tests and checks

```bash
uv run pytest              # run the whole test suite
uv run pytest tests/unit   # unit tests only (no database needed)
uv run ruff check .        # lint (find bugs and style problems)
uv run ruff format .       # auto-format code

# Opt-in: retrieval quality with real Voyage embeddings (network + API key)
uv run pytest -m live -s
# ...on a Voyage account with low rate limits, pace the requests:
LIVE_EVAL_MIN_INTERVAL_SECONDS=21 uv run pytest -m live -s
# Only the answer safety checks (real Groq + Voyage, ~5 minutes paced):
LIVE_EVAL_MIN_INTERVAL_SECONDS=21 uv run pytest -m live -s -k answer
```

Integration tests need the database server running (`docker compose up -d`).
They never touch your development data: each test run drops, recreates and
fully migrates a separate `portfolio_ai_test` database, and every test is
rolled back when it finishes. Live tests are excluded from normal runs.

## Database

Local PostgreSQL 18 with pgvector runs in Docker, defined in
[docker-compose.yml](docker-compose.yml). Data persists in a Docker volume
between restarts.

```bash
docker compose up -d       # start the database
docker compose ps          # check it is running and "healthy"
docker compose down        # stop it (data is kept)
docker compose down -v     # stop it and DELETE all local data (fresh start)

# Open a SQL shell inside the database container
docker exec -it portfolio-ai-db psql -U portfolio_ai -d portfolio_ai
```

### Migrations (Alembic)

Every schema change is a migration file in [alembic/versions/](alembic/versions/).
Never change the database schema by hand.

```bash
uv run alembic upgrade head                        # apply all pending migrations
uv run alembic current                             # show the database's current revision
uv run alembic history                             # list all migrations
uv run alembic downgrade -1                        # undo the most recent migration
uv run alembic revision --autogenerate -m "msg"    # create a migration from model changes
```

Always review an autogenerated migration before applying it, and update
[docs/04-database/DATA_DICTIONARY.md](docs/04-database/DATA_DICTIONARY.md)
in the same change.

### Candidate profile data

The structured profile (education, experience, projects, skills, …) is
described in the [data dictionary](docs/04-database/DATA_DICTIONARY.md).
Load a profile from JSON with the seed command:

```bash
uv run python -m portfolio_ai.db.seed data/sample/candidate_profile.json
uv run python -m portfolio_ai.db.seed data/private/candidate_profile.json --replace
```

The file is validated before anything is written, and the profile is inserted
in one transaction. `--replace` overwrites an existing candidate with the same
name. See [data/README.md](data/README.md) for what may and may not be committed.

## Configuration

All configuration is read from environment variables (or `.env` locally) through
[src/portfolio_ai/core/config.py](src/portfolio_ai/core/config.py).
[.env.example](.env.example) lists every supported variable.
Never commit `.env` or any secret.

## Project structure

```text
src/portfolio_ai/
├── main.py          # Entry point: creates the FastAPI app, registers routers
├── api/             # HTTP routes (thin: validate input, call services, return output)
│   └── v1/          # Versioned product API (e.g. /api/v1/chat)
├── core/            # Config, errors, admin auth, middleware, rate limiting, logging
├── schemas/         # Pydantic models: shape of API requests and responses
├── services/        # Business logic and orchestration
├── repositories/    # Database queries and persistence (never commit)
├── models/          # SQLAlchemy models: shape of database tables
├── db/              # Engine & sessions (session.py), model base (base.py), seed command
├── ai/              # embeddings/, retrieval/, llm/ (Groq + fake), prompts/
├── ingestion/       # Validation, normalisation, tokens, chunking; parsers/ for PDF, DOCX
└── utils/           # Small shared helpers
tests/
├── unit/            # Tests for individual functions in isolation
├── integration/     # Tests across components (API, database)
└── live/            # Opt-in tests calling real external APIs (pytest -m live)
alembic/             # Database migrations (versions/) and Alembic environment (env.py)
data/                # Profile JSON: sample/ (fictional, committed), private/ (git-ignored)
docs/                # PRD, architecture (incl. ADRs), API, database and operations docs
docker-compose.yml   # Local PostgreSQL + pgvector
```

## Development status

- Milestone 1 — project structure and FastAPI initialisation: complete.
- Milestone 2 — PostgreSQL, pgvector, SQLAlchemy and Alembic: complete.
- Milestone 3 — structured candidate profile: complete.
- Milestone 4 — PDF and DOCX text extraction: complete.
- Milestone 5 — chunking and embedding generation: complete.
- Milestone 6 — storing chunks and embeddings in PostgreSQL: complete.
- Milestone 7 — retrieval function: complete.
- Milestone 8 — LLM connected to retrieved context: complete.
- Milestone 9 — public chat API: complete.
- Milestone 10 — evaluation of 25 professional-background questions:
  complete (23/25 passed, 0 unsupported claims; see
  [EVALUATION_REPORT.md](docs/08-testing/EVALUATION_REPORT.md)).

The milestone roadmap is described in the product handoff documentation. The
recruiter web app is a separate repository, `portfolio-ai-frontend`; see
[docs/07-frontend](docs/07-frontend/README.md) for the integration contract.
