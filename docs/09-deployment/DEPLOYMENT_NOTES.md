# Deployment Notes

Working notes on what production deployment (initial target: Render) must
get right. A full deployment guide will be written when deployment work
begins; these notes capture requirements decided so far.

## Run command

```bash
uv run alembic upgrade head      # apply migrations before starting the app
uv run uvicorn portfolio_ai.main:app --host 0.0.0.0 --port $PORT \
  --proxy-headers --forwarded-allow-ips="*"
```

- **`--proxy-headers --forwarded-allow-ips="*"`** — Render terminates HTTPS at
  its proxy and forwards requests. Without these flags every request appears to
  come from the proxy's IP, so the **per-visitor rate limit would apply to all
  visitors together**. With them, uvicorn reads the visitor's IP from
  `X-Forwarded-For`. Only trust forwarded headers when the app is reachable
  solely through the proxy.
- **Single process.** Chat rate limits are kept in memory per process
  (ADR-0010). Do not add `--workers` or scale to several instances until the
  limiter uses a shared store (e.g. Redis).
- No `--reload` in production.

## Environment variables

Set in the hosting platform's environment, never committed. See
`.env.example` for the full list; production essentials:

| Variable | Notes |
|---|---|
| `DATABASE_URL` | Must use the `postgresql+psycopg://` scheme (Render provides `postgresql://` — adjust). The database must support the `vector` extension. |
| `ADMIN_API_KEY` | 32+ random characters; enables admin endpoints |
| `VOYAGE_API_KEY` | Embeddings |
| `GROQ_API_KEY` | LLM; enable Zero Data Retention in Groq's data controls |
| `PUBLIC_CANDIDATE_ID` | Enables the public chat |
| `CORS_ALLOWED_ORIGINS` | The frontend's origin(s), e.g. the Vercel URL |
| `CHAT_GLOBAL_RATE_LIMIT_PER_MINUTE` | Raise only after upgrading the Groq plan |
| `DEBUG` | Must be `false` (debug responses expose stack traces) |
| `LOG_LEVEL` | `INFO` |

## Health check

Point the platform's health check at `GET /health` (liveness only; it does not
check the database).

## Open items for the deployment milestone

- Convert Render's `DATABASE_URL` format automatically or document it.
- Confirm pgvector availability and version on the managed database.
- Shared rate-limit store before scaling beyond one process.
- Log shipping / retention policy.
