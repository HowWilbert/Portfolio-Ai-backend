# Frontend

The recruiter-facing web app lives in a **separate repository**,
`portfolio-ai-frontend` (local path `Portfolio_Ai/portfolio-ai-frontend`). It
is built with Next.js (App Router), TypeScript and Tailwind CSS, and will be
deployed to Vercel. Its own README, architecture document and ADRs describe it
in detail.

This page records what the **backend** must provide for the frontend to work.

## Integration contract

| Concern | Backend side |
|---|---|
| Endpoints used | `POST /api/v1/chat` (questions), `GET /health` (connection indicator). See [API_SPECIFICATION.md](../06-api/API_SPECIFICATION.md). |
| How the browser calls the API | Directly, cross-origin (no proxy), so per-visitor rate limiting sees each visitor's real IP ([ADR-0010](../02-architecture/ADR/0010-public-chat-access-and-rate-limiting.md)) |
| CORS | The frontend's origin must be listed in `CORS_ALLOWED_ORIGINS`. Local: `http://localhost:3000`. Production: the Vercel domain. Only `GET`/`POST` and the `Content-Type` header are allowed; no credentials. |
| Chat configured | `PUBLIC_CANDIDATE_ID` must be set, or the chat returns `503 chat_unavailable` |
| Errors | Standard error body `{"error": {"code", "message"}}`. The frontend shows its own wording per HTTP status/code and never displays backend messages. |

## Known limitation: Retry-After is not readable by the browser

`429` responses include a `Retry-After` header. The backend's CORS
configuration does not expose it (`expose_headers`), and Retry-After isn't on
the browser's CORS safelist, so cross-origin JavaScript can't read it. The
frontend falls back to a generic "wait about a minute" message. To show exact
wait times, add `expose_headers=["Retry-After"]` to the `CORSMiddleware` in
`src/portfolio_ai/main.py`.

## Local development

```bash
# Backend (this repo), with the frontend's origin allowed:
#   .env -> CORS_ALLOWED_ORIGINS=http://localhost:3000
uv run uvicorn portfolio_ai.main:app --reload

# Frontend (other repo):
cd ../portfolio-ai-frontend && npm run dev   # http://localhost:3000
```
