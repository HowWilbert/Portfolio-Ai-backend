# ADR-0005: Interim admin authentication with a shared API key

- **Status:** Accepted (interim — to be superseded by real authentication)
- **Date:** 2026-11-28

## Context

Milestone 4 adds the first endpoint that accepts uploads
(`POST /api/v1/admin/documents/extract`). The handoff requires administrative
endpoints to be authenticated (§7.5), but user accounts, login and roles are
on the future roadmap, not in Milestones 1–10.

We need protection now that is simple, safe by default and easy to replace.

## Decision

Protect all `/api/v1/admin/*` routes with a **shared secret API key**:

- The server reads `ADMIN_API_KEY` from its environment (`SecretStr`, minimum
  32 characters; never logged).
- Clients send it in the `X-Admin-API-Key` header.
- Comparison uses `secrets.compare_digest` (constant time), preventing timing
  attacks that guess the key character by character.
- **Fail closed:** if `ADMIN_API_KEY` is not set, admin endpoints return
  `503 admin_api_disabled`; they are never open by accident.
- Applied as a router-level FastAPI dependency (`core/security.py`), so every
  route added to the admin router is protected automatically.
- Declared as an OpenAPI `apiKey` security scheme, giving Swagger UI an
  "Authorize" button.

## Alternatives considered

- **No upload endpoint until real authentication exists** (service and tests
  only). Safest, but postpones learning and testing file uploads over HTTP
  (handoff Milestone 4, task 1).
- **HTTP Basic auth with one admin user.** Similar security to an API key but
  browser login prompts and username handling add nothing for a single admin.
- **Full authentication now** (users table, password hashing, JWT sessions,
  roles). The right long-term answer, but a substantial feature outside the
  current milestones; building it now would be premature.

## Consequences

**Easier**

- Admin endpoints are protected from day one with very little code.
- Replacing the scheme later only changes `require_admin`; routes don't change.

**Harder / to watch**

- One shared key: no per-user identity, no audit of *who* acted, no roles.
- Rotating the key means updating the server environment and every client.
- Anyone with the key has full admin access; it must be kept out of Git,
  logs and screenshots, and sent only over HTTPS in production.
- **Supersede this ADR** when user authentication and role-based access
  control are implemented (future roadmap items 1 and 13).
