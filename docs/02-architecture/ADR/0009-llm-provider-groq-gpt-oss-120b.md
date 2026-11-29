# ADR-0009: Groq `openai/gpt-oss-120b` for grounded answer generation

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Milestone 8 connects an LLM to the retrieved context. The LLM reads the
candidate's structured profile and retrieved document passages and writes an
answer with evidence. The knowledge base is the source of truth; the LLM only
interprets the question and communicates what the evidence says.

A typical request is ~3.5K input tokens (instructions ~480, profile ~1.6K,
up to 5 passages) and ~150–200 output tokens (measured).

Options compared (November 2026):

| | Groq `openai/gpt-oss-120b` | Claude Opus 5.5 | Claude Sonnet 5.5 / Haiku 5.5 |
|---|---|---|---|
| Price (in / out per M tokens) | $0.15 / $0.60 | $4 / $20 | $2 / $10 · $0.10 / $0.50 |
| Approx. cost per question | ~$0.001 | ~$0.02–0.03 | ~$0.01 · <$0.001 |
| Guaranteed JSON schema | Yes (`strict: true`) | Yes | Yes |
| Rate limit (listed plan) | 8K tokens/min (~2 questions/min) | Per account tier | Per account tier |
| Account / key | Already available | New account needed | New account needed |

## Decision

Use **Groq `openai/gpt-oss-120b`** through the official `groq` SDK, chosen by
the product owner for zero/near-zero cost and an existing API key.

- **Structured output** (`response_format: json_schema`, `strict: true`) with
  the `AnswerDraft` schema: `{status, answer, evidence[{source_id, quote}]}`.
- `reasoning_effort="low"`, `include_reasoning=false`, `temperature=0.5`
  (Groq recommends 0.5–0.7), `max_completion_tokens=2048`.
- Instructions in a **system** message, context and question in the **user**
  message. (Groq's reasoning page suggests putting all instructions in the user
  message; we keep the system/user separation because prompt-injection defence
  depends on it, and live checks pass with it.)
- Behind the `LLMProvider` interface (`ai/llm/base.py`); a scripted
  `FakeLLMProvider` is used in tests. Switching provider means one new class
  and a configuration change.
- **Provider-neutral grounding:** citations are verified by our own code (every
  quote must appear in the cited source), not by a provider-specific citation
  feature, so the safety guarantee survives a provider change.

## Alternatives considered

- **Claude Opus 5.5** — strongest instruction following and grounding; ~20–30x
  the per-question cost (still a few dollars per month at expected volume);
  requires a new account. Recommended by the implementer; not chosen for cost.
- **Claude Sonnet 5.5 / Haiku 5.5** — cheaper Claude options; not chosen for the
  same account/cost reasons.
- **Claude's native Citations feature** — guarantees cited spans, but is
  Claude-only and cannot be combined with structured outputs.

## Consequences

**Easier**

- Effectively free at current volume; fast inference.
- Strict JSON schema means no fragile text parsing.

**Harder / to watch**

- **Rate limit:** ~8K tokens/minute on the listed plan allows roughly two
  questions per minute; concurrent recruiters will see
  `503 llm_rate_limited`. Upgrade the Groq plan or switch provider before
  public launch if traffic grows.
- **Data:** profile text is sent to Groq. Groq does not retain inference data by
  default but may log it for up to 30 days for troubleshooting or abuse
  investigation; **enable Zero Data Retention** at
  https://console.groq.com/settings/data-controls. Whether API data is used for
  training is not stated on Groq's data page. Email and phone are never sent.
- **Quality:** an open-weight model is more prone to subtle grounding errors
  (e.g. phrasing absence as fact). Mitigated by explicit prompt rules
  (prompt v2), deterministic citation verification, and the live checks in
  `tests/live/test_answer_quality.py`. Milestone 10's evaluation will measure it
  more broadly; revisit the provider if quality falls short.
- Output varies between runs (sampling temperature); evaluation must use
  repeated runs, not single samples.

## Sources

- Groq structured outputs: https://console.groq.com/docs/structured-outputs
- Groq reasoning: https://console.groq.com/docs/reasoning
- Groq rate limits: https://console.groq.com/docs/rate-limits
- Groq data: https://console.groq.com/docs/your-data
- Claude models and pricing: Anthropic API reference (November 2026)
