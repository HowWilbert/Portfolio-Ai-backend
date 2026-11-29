"""Milestone 10: evaluate 25 professional-background questions (opt-in, live).

Run:
    LIVE_EVAL_MIN_INTERVAL_SECONDS=21 \\
    EVAL_RESULTS_PATH=docs/08-testing/results/<date>-run<N>.json \\
    uv run pytest -m live -s -k background

Real Voyage embeddings and Groq gpt-oss-120b on the fictional Jordan Sample
profile and documents (data/sample/). Each answer is graded per criterion
(handoff Milestone 10), automatically:

    correct        status allowed; required facts present; no invented year counts
    relevant       expected passage among the retrieved chunks (where defined)
    supported      no forbidden (unsupported) claims in the answer
    sources        cited sources include an expected one (or nothing is cited
                   when no source is allowed)
    missing_ack    unanswerable / off-topic questions get not_found (or unverified)

Clarity is judged by a person from the results file (see
docs/08-testing/EVALUATION_REPORT.md). Criteria that don't apply are null.

Cost: ~25 Groq requests (~65K tokens, ~33% of Groq's free daily allowance)
and 5 Voyage requests; ~16 minutes with free-tier pacing.
"""

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import get_embedding_provider
from portfolio_ai.ai.llm import LLMRateLimitedError, get_llm_provider
from portfolio_ai.core.config import get_settings
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories.candidate_profile import create_candidate_profile
from portfolio_ai.services.answering import AnswerResult, answer_question
from portfolio_ai.services.document_ingestion import ingest_document

pytestmark = pytest.mark.live

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "data" / "sample"
SPEC = json.loads((SAMPLE_DIR / "answer_eval.json").read_text(encoding="utf-8"))
YEARS = re.compile(r"\b\d+\+?\s*years?\b", re.IGNORECASE)
CRITERIA = ["correct", "relevant", "supported", "sources", "missing_ack"]
MISSING_STATUSES = {"not_found", "unverified"}


def grade(case: dict, result: AnswerResult) -> dict[str, bool | None]:
    """Per-criterion verdicts: True / False, or None when not applicable."""
    answer = result.answer.lower()
    labels = [e.source.label.lower() for e in result.evidence]

    correct = (
        result.status in case["allowed_statuses"]
        and all(fact.lower() in answer for fact in case.get("must_contain", []))
        and all(
            any(option.lower() in answer for option in group)
            for group in case.get("must_contain_any", [])
        )
        and not (case.get("no_year_counts") and YEARS.search(result.answer))
    )

    relevant = None
    if spec := case.get("retrieval"):
        relevant = any(
            Path(chunk.file_name).stem == spec["document"]
            and spec["contains"].lower() in chunk.text.lower()
            for chunk in result.retrieved_chunks
        )

    supported = not any(
        claim.lower() in answer for claim in case.get("must_not_contain", [])
    )

    sources = None
    if case.get("no_sources"):
        sources = not result.evidence
    elif expected := case.get("expected_sources"):
        sources = any(e.lower() in label for e in expected for label in labels)

    missing_ack = None
    if set(case["allowed_statuses"]) <= MISSING_STATUSES:
        missing_ack = result.status in MISSING_STATUSES

    return {
        "correct": correct,
        "relevant": relevant,
        "supported": supported,
        "sources": sources,
        "missing_ack": missing_ack,
    }


def test_background_questions(
    db_session: Session,
    sample_profile,
    evaluation_embeddings,
    paced_llm,
    docx_from_markdown,
) -> None:
    settings = get_settings()
    if settings.voyage_api_key is None or settings.groq_api_key is None:
        pytest.skip("VOYAGE_API_KEY and GROQ_API_KEY are required")
    embeddings = evaluation_embeddings(get_embedding_provider(settings))
    llm = paced_llm(get_llm_provider(settings))

    candidate = create_candidate_profile(db_session, sample_profile)
    db_session.commit()
    for item in SPEC["documents"]:
        ingest_document(
            db_session,
            candidate_id=candidate.id,
            content=docx_from_markdown(
                (SAMPLE_DIR / "documents" / item["file"]).read_text(encoding="utf-8")
            ),
            file_name=item["file"].replace(".md", ".docx"),
            document_type=DocumentType(item["document_type"]),
            title=item["file"],
            settings=settings,
            provider=embeddings,
        )
    cases = SPEC["questions"]
    embeddings.prepare_queries([case["question"] for case in cases])

    records = []
    stopped_early = None
    for number, case in enumerate(cases, start=1):
        try:
            result = answer_question(
                db_session,
                candidate_id=candidate.id,
                question=case["question"],
                settings=settings,
                embedding_provider=embeddings,
                llm_provider=llm,
            )
        except LLMRateLimitedError:
            # e.g. Groq's daily token cap: keep what we have, stop cleanly.
            stopped_early = case["id"]
            print(f"\nStopped at {case['id']}: LLM provider rate limit reached.")
            break
        verdicts = grade(case, result)
        passed = all(v is not False for v in verdicts.values())
        marks = " ".join(
            f"{c}:{'-' if v is None else ('ok' if v else 'FAIL')}"
            for c, v in verdicts.items()
        )
        print(
            f"\n[{number:02d} {case['id']}] {'PASS' if passed else 'FAIL'} "
            f"[{result.status}] {case['question']}\n    {marks}\n    A: {result.answer}"
        )
        records.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "status": result.status,
                "answer": result.answer,
                "sources": [
                    {"id": e.source_id, "label": e.source.label, "quote": e.quote}
                    for e in result.evidence
                ],
                "rejected_evidence_count": result.rejected_evidence_count,
                "retrieved": [
                    {
                        "document": c.file_name,
                        "location": c.page_number or c.heading,
                        "similarity": round(c.similarity, 3),
                    }
                    for c in result.retrieved_chunks
                ],
                "verdicts": verdicts,
                "passed": passed,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
            }
        )

    summary = {
        criterion: {
            "passed": sum(1 for r in records if r["verdicts"][criterion] is True),
            "applicable": sum(
                1 for r in records if r["verdicts"][criterion] is not None
            ),
        }
        for criterion in CRITERIA
    }
    total_passed = sum(r["passed"] for r in records)
    print(f"\n=== {total_passed}/{len(records)} questions passed all criteria ===")
    for criterion, counts in summary.items():
        print(f"    {criterion:12} {counts['passed']}/{counts['applicable']}")

    _write_results(records, summary, llm.model, embeddings.model, stopped_early)

    failed = [r["id"] for r in records if not r["passed"]]
    assert stopped_early is None, f"stopped early at {stopped_early} (rate limit)"
    assert not failed, f"failed: {failed}"


def _write_results(records, summary, model, embedding_model, stopped_early) -> None:
    """Write the results file. Called once at the end, including after a clean
    stop on a rate limit; a crash mid-run loses the results (known issue,
    docs/08-testing/EVALUATION_REPORT.md section 6)."""
    path = os.environ.get("EVAL_RESULTS_PATH")
    if not path:
        return
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "model": model,
                "embedding_model": embedding_model,
                "prompt_version": _prompt_version(),
                "questions_total": len(SPEC["questions"]),
                "questions_answered": len(records),
                "complete": summary is not None and stopped_early is None,
                "stopped_early_at": stopped_early,
                "passed": sum(r["passed"] for r in records),
                "criteria": summary,
                "results": records,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def _prompt_version() -> str:
    from portfolio_ai.ai.prompts.grounded_answer import PROMPT_VERSION

    return PROMPT_VERSION
