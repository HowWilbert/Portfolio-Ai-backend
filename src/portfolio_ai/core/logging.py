"""Logging setup for the application's own loggers (``portfolio_ai.*``).

Without this, Python only prints WARNING and above from our modules, so INFO
records such as "Public chat answered: status=... latency_ms=..." were lost.
uvicorn configures its own loggers separately; this leaves them alone.

Privacy: modules log facts about requests (status, counts, timings), never
question text, document contents or secrets.
"""

import logging

APP_LOGGER = "portfolio_ai"
_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def configure_logging(level: str) -> None:
    """Send portfolio_ai.* records at ``level`` and above to stderr.
    Safe to call more than once (e.g. one app per test)."""
    logger = logging.getLogger(APP_LOGGER)
    logger.setLevel(level)
    if not any(getattr(h, "_portfolio_ai", False) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_FORMAT))
        handler._portfolio_ai = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    # Don't also pass records to the root logger (avoids duplicate lines when
    # something else configures root logging).
    logger.propagate = False
