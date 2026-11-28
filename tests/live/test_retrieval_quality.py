"""Live retrieval-quality evaluation with real Voyage embeddings (opt-in).

Run:  uv run pytest -m live -s

Ingests the fictional sample documents (data/sample/documents/) into the
isolated test database, runs every question in data/sample/retrieval_eval.json
and reports:

- hit rate @1/@3/@5: how often a relevant chunk is in the top K;
- MRR (mean reciprocal rank): how high the first relevant chunk ranks
  (1st = 1.0, 2nd = 0.5, 3rd = 0.33 ...);
- the similarity of the best relevant chunk for answerable questions versus
  the best chunk for unanswerable ones, and the threshold that best
  separates them.

Calls the Voyage API (~25 requests, a few thousand tokens). Skipped if no
VOYAGE_API_KEY is configured.
"""

import io
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import docx
import pytest
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import EmbeddingProvider, get_embedding_provider
from portfolio_ai.ai.retrieval import MAX_TOP_K, RetrievedChunk, retrieve_chunks
from portfolio_ai.core.config import get_settings
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories.candidate_profile import create_candidate_profile
from portfolio_ai.services.document_ingestion import ingest_document

pytestmark = pytest.mark.live

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "data" / "sample"
EVAL = json.loads((SAMPLE_DIR / "retrieval_eval.json").read_text(encoding="utf-8"))


def markdown_to_docx(markdown: str) -> bytes:
    """'# ' / '## ' lines become Word headings; other lines become paragraphs."""
    document = docx.Document()
    for line in markdown.splitlines():
        if line.startswith("## "):
            document.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            document.add_heading(line[2:], level=1)
        elif line.strip():
            document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def is_relevant(chunk: RetrievedChunk, evidence: list[dict]) -> bool:
    stem = Path(chunk.file_name).stem
    return any(
        stem == item["document"] and item["contains"].lower() in chunk.text.lower()
        for item in evidence
    )


@dataclass
class AnswerableOutcome:
    question: str
    rank: int | None  # 1-based rank of the first relevant chunk, None if absent
    best_relevant_similarity: float | None
    top_similarity: float


def best_threshold(relevant: list[float], negative: list[float]) -> tuple[float, int]:
    """Threshold maximising correct decisions: answerable questions keep their
    relevant chunk (similarity >= t), unanswerable ones return nothing
    (top similarity < t). Ties prefer the higher threshold (stricter)."""
    best = (0.0, -1)
    for step in range(0, 101):
        t = step / 100
        correct = sum(s >= t for s in relevant) + sum(s < t for s in negative)
        if correct >= best[1]:
            best = (t, correct)
    return best


class EvaluationProvider:
    """Wraps the real provider to keep API usage small and polite.

    - All questions are embedded up front in ONE request (``prepare_queries``);
      ``embed_query`` then answers from that cache.
    - Optionally waits ``min_interval`` seconds between API requests, for
      accounts with low rate limits (set LIVE_EVAL_MIN_INTERVAL_SECONDS).
    """

    def __init__(self, inner: EmbeddingProvider, min_interval: float) -> None:
        self.inner, self.min_interval = inner, min_interval
        self.name, self.model, self.dimensions = (
            inner.name,
            inner.model,
            inner.dimensions,
        )
        self._cache: dict[str, list[float]] = {}
        self._last_call = 0.0

    def _pace(self) -> None:
        wait = self._last_call + self.min_interval - time.monotonic()
        if self._last_call and wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self._pace()
        return self.inner.embed_documents(texts)

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        self._pace()
        return self.inner.embed_queries(texts)

    def prepare_queries(self, questions: list[str]) -> None:
        self._cache.update(zip(questions, self.embed_queries(questions), strict=True))

    def embed_query(self, text: str) -> list[float]:
        return (
            self._cache[text] if text in self._cache else self.embed_queries([text])[0]
        )


@pytest.fixture
def live_setup(db_session: Session, sample_profile):
    settings = get_settings()  # real .env values, pointed at the test database
    if settings.embedding_provider != "voyage" or settings.voyage_api_key is None:
        pytest.skip("VOYAGE_API_KEY not configured")
    provider = EvaluationProvider(
        get_embedding_provider(settings),
        min_interval=float(os.environ.get("LIVE_EVAL_MIN_INTERVAL_SECONDS", "0")),
    )

    candidate = create_candidate_profile(db_session, sample_profile)
    db_session.commit()
    for item in EVAL["documents"]:
        markdown = (SAMPLE_DIR / "documents" / item["file"]).read_text(encoding="utf-8")
        ingest_document(
            db_session,
            candidate_id=candidate.id,
            content=markdown_to_docx(markdown),
            file_name=item["file"].replace(".md", ".docx"),
            document_type=DocumentType(item["document_type"]),
            title=item["file"],
            settings=settings,
            provider=provider,
        )
    return candidate, provider


def test_retrieval_quality(db_session: Session, live_setup) -> None:
    candidate, provider = live_setup
    provider.prepare_queries(
        [case["question"] for case in EVAL["answerable"]] + EVAL["unanswerable"]
    )

    def search(question: str) -> list[RetrievedChunk]:
        return retrieve_chunks(
            db_session,
            candidate_id=candidate.id,
            query=question,
            provider=provider,
            top_k=MAX_TOP_K,
            min_similarity=0.0,
        ).chunks

    answerable: list[AnswerableOutcome] = []
    for case in EVAL["answerable"]:
        ranked = search(case["question"])
        rank = next(
            (i for i, c in enumerate(ranked, 1) if is_relevant(c, case["evidence"])),
            None,
        )
        answerable.append(
            AnswerableOutcome(
                question=case["question"],
                rank=rank,
                best_relevant_similarity=ranked[rank - 1].similarity if rank else None,
                top_similarity=ranked[0].similarity,
            )
        )
    negatives = {q: search(q)[0].similarity for q in EVAL["unanswerable"]}

    n = len(answerable)
    hit = {
        k: sum(1 for o in answerable if o.rank and o.rank <= k) / n for k in (1, 3, 5)
    }
    mrr = sum(1 / o.rank for o in answerable if o.rank and o.rank <= 5) / n
    relevant_sims = [o.best_relevant_similarity or 0.0 for o in answerable]
    threshold, correct = best_threshold(relevant_sims, list(negatives.values()))

    print("\n=== Retrieval evaluation (voyage-4, fictional sample documents) ===")
    print(f"{'rank':>4}  {'rel.sim':>7}  question")
    for o in answerable:
        sim = (
            f"{o.best_relevant_similarity:.3f}"
            if o.best_relevant_similarity
            else "  -  "
        )
        print(f"{o.rank or '-':>4}  {sim:>7}  {o.question}")
    print(f"\n{'top.sim':>13}  unanswerable question")
    for question, sim in negatives.items():
        print(f"{sim:>13.3f}  {question}")
    print(f"\nhit@1 {hit[1]:.2f} | hit@3 {hit[3]:.2f} | hit@5 {hit[5]:.2f}", end="")
    print(f" | MRR@5 {mrr:.2f}")
    print(
        f"relevant similarity: min {min(relevant_sims):.3f}, "
        f"mean {sum(relevant_sims) / n:.3f}"
    )
    print(
        f"unanswerable top similarity: max {max(negatives.values()):.3f}, "
        f"mean {sum(negatives.values()) / len(negatives):.3f}"
    )
    print(
        f"best threshold: {threshold:.2f} "
        f"({correct}/{n + len(negatives)} decisions correct)"
    )

    # Regression guard: the right evidence should almost always be in the top 5.
    assert hit[5] >= 0.85
