# ADR-0010: Public chat access, candidate selection and rate limiting

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Milestone 9 exposes the answer service publicly as `POST /api/v1/chat` for
recruiters and, later, the Next.js frontend. The handoff requires public
endpoints to be read-only (§7.5) and the request/response contract to be
designed and documented before implementation.

Forces:

- The MVP has a single candidate; multi-candidate support is on the roadmap.
- The endpoint is unauthenticated, so anyone (including scripts) can call it.
- Each question costs one Voyage embedding request and one Groq LLM request.
  Groq's free tier allows ~8K tokens/minute ≈ **2 questions/minute** at our
  request size (ADR-0009); Voyage accounts without a payment method are
  limited further.
- Internal details (database ids, model, prompt version) are useful for
  operators but not for recruiters.

## Decision

1. **Contract:** `POST /api/v1/chat` with `{"message"}` →
   `{"answer", "status", "sources":[{"type","title","location","quote"}]}`.
   No ids, model name, prompt version or verification internals in public
   responses (those stay in admin `/ask` and logs). Documented in
   `docs/06-api/API_SPECIFICATION.md`.
2. **Candidate selection:** a server setting, `PUBLIC_CANDIDATE_ID`. Unset →
   `503 chat_unavailable` (fail closed). A configured id that doesn't exist also
   returns `chat_unavailable` and logs the misconfiguration, without revealing
   the id.
3. **Rate limiting, in memory, per server process** (`core/rate_limit.py`),
   sliding windows checked atomically:

   | Limit | Default |
   |---|---|
   | Per visitor (client IP), per minute | 5 |
   | Per visitor, per rolling 24 h | 50 |
   | All visitors, per minute | 2 (matches Groq's free tier) |

   Exceeding a limit returns `429 rate_limited` with `Retry-After`. Only valid
   requests count. Upstream `llm_rate_limited` (503) also carries
   `Retry-After: 60`.
4. **Client IP:** taken from the connection; behind a proxy (Render), uvicorn
   runs with `--proxy-headers` so the visitor's IP comes from
   `X-Forwarded-For` (see `docs/09-deployment/DEPLOYMENT_NOTES.md`).
5. **CORS:** an explicit allow-list (`CORS_ALLOWED_ORIGINS`, empty by default),
   `GET`/`POST`, only the `Content-Type` request header. Browsers on allowed
   origins can call the public chat but cannot send `X-Admin-API-Key`.
6. **Logging:** request facts only (status, source count, latency, tokens) —
   never the question text. Application logging is configured with `LOG_LEVEL`.

## Alternatives considered

- **Candidate in the URL** (`/api/v1/candidates/{id}/chat`): ready for multiple
  candidates, but exposes ids and departs from the handoff contract. Can be
  added later (e.g. under a slug) without breaking `/api/v1/chat`.
- **Shared rate-limit store (Redis):** correct across multiple processes and
  instances, but adds infrastructure the single-process MVP doesn't need.
- **A rate-limiting library (e.g. slowapi):** works, but a ~100-line limiter
  with atomic multi-window checks is easy to understand and test, and avoids a
  dependency.
- **No global limit:** simpler, but excess requests would fail inside Groq
  (503) after spending embedding quota, instead of a clean, early 429.

## Consequences

**Easier**

- Recruiters get a stable, minimal contract; internals can change freely.
- Free-tier quotas are protected; abusive clients get 429 without costing
  provider calls.

**Harder / to watch**

- **Limits are per process.** Running several uvicorn workers or instances
  multiplies the effective limits; move to a shared store (e.g. Redis) before
  scaling out.
- **The global limit of 2/minute is low**: two recruiters asking at once will
  see 429s. Raise `CHAT_GLOBAL_RATE_LIMIT_PER_MINUTE` after upgrading the Groq
  plan (and add a Voyage payment method).
- **IP-based limits are approximate:** visitors behind one corporate NAT share
  a limit; attackers can rotate IPs (the global limit still caps total cost).
- Restarting the server resets all counters.
