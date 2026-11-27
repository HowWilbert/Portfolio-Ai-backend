# Portfolio AI — Backend

Backend for **Portfolio AI**, an evidence-based AI assistant that lets recruiters
ask questions about a candidate's professional profile and evaluate role fit
against job descriptions.

Built with Python, FastAPI and (from Milestone 2) PostgreSQL + pgvector.
See [docs/01-product/PRD.md](docs/01-product/PRD.md) for the product requirements.

## Prerequisites

- macOS (other platforms should work but are untested)
- [uv](https://docs.astral.sh/uv/) — Python package and project manager
  (`brew install uv`)
- Python 3.13 — uv installs it automatically if missing

## Setup

```bash
# 1. Install all dependencies (runtime + dev) into a local .venv
uv sync

# 2. (Optional) create a local environment file. The app runs on defaults without it.
cp .env.example .env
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

## Run tests and checks

```bash
uv run pytest              # run the test suite
uv run ruff check .        # lint (find bugs and style problems)
uv run ruff format .       # auto-format code
```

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
├── core/            # Cross-cutting concerns: configuration, (later) security, logging
├── schemas/         # Pydantic models: shape of API requests and responses
├── services/        # Business logic and orchestration
├── repositories/    # Database queries and persistence
├── models/          # SQLAlchemy models: shape of database tables
├── db/              # Database engine and session management
├── ai/              # LLM, embeddings, retrieval and prompts
├── ingestion/       # Document upload processing; parsers/ for PDF and DOCX
└── utils/           # Small shared helpers
tests/
├── unit/            # Tests for individual functions in isolation
└── integration/     # Tests across components (API, database)
docs/                # PRD, architecture, API, database and operations documentation
```

## Development status

Milestone 1 (project structure and FastAPI initialisation) is in progress.
The milestone roadmap is described in the product handoff documentation.
