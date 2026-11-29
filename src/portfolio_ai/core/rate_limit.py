"""In-memory sliding-window rate limiting for the public chat (ADR-0010).

A *sliding window* limit of N per W seconds allows a request only if fewer
than N requests were recorded in the last W seconds. Each key (a visitor's IP,
or "global") keeps the timestamps of its recent requests.

Several limits are checked together and **atomically**: a request is recorded
in every window only if it passes all of them. Otherwise a request rejected by
the global limit would still use up the visitor's personal quota.

Limitation: state lives in this process's memory. With several server
processes or instances, each keeps its own counts; shared limits would need a
store such as Redis. The MVP runs a single process.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from portfolio_ai.core.exceptions import AppError

GLOBAL_KEY = "global"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"
    default_message = "Too many questions. Please wait a moment and try again."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            f"Too many questions. Please try again in {retry_after_seconds} seconds.",
            headers={"Retry-After": str(retry_after_seconds)},
        )
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True, slots=True)
class Limit:
    name: str  # for logs, e.g. "per-visitor-minute"
    max_requests: int
    window_seconds: float
    per_visitor: bool  # True: counted per client key; False: one shared count


class RateLimiter:
    def __init__(
        self, limits: list[Limit], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._limits = limits
        self._clock = clock  # injectable for tests
        self._windows: dict[tuple[str, str], deque[float]] = {}
        # FastAPI runs sync endpoints in a thread pool: guard shared state.
        self._lock = threading.Lock()

    def check(self, visitor_key: str) -> None:
        """Record a request for ``visitor_key``, or raise RateLimitedError
        (with the seconds until a retry can succeed) without recording it."""
        now = self._clock()
        with self._lock:
            windows = []
            retry_after = 0.0
            for limit in self._limits:
                key = (limit.name, visitor_key if limit.per_visitor else GLOBAL_KEY)
                window = self._windows.setdefault(key, deque())
                while window and window[0] <= now - limit.window_seconds:
                    window.popleft()  # forget requests outside the window
                if len(window) >= limit.max_requests:
                    # Free again once the oldest counted request leaves the window.
                    retry_after = max(
                        retry_after, window[0] + limit.window_seconds - now
                    )
                windows.append(window)

            if retry_after > 0:
                raise RateLimitedError(max(1, math.ceil(retry_after)))

            for window in windows:
                window.append(now)
            self._forget_idle(now)

    def _forget_idle(self, now: float) -> None:
        """Drop empty windows so memory doesn't grow with every visitor."""
        if len(self._windows) < 1000:
            return
        longest = max(limit.window_seconds for limit in self._limits)
        for key in [
            k for k, w in self._windows.items() if not w or w[-1] <= now - longest
        ]:
            del self._windows[key]


def chat_rate_limiter(
    per_minute: int, per_day: int, global_per_minute: int
) -> RateLimiter:
    return RateLimiter(
        [
            Limit("per-visitor-minute", per_minute, 60, per_visitor=True),
            Limit("per-visitor-day", per_day, 24 * 3600, per_visitor=True),
            Limit("global-minute", global_per_minute, 60, per_visitor=False),
        ]
    )
