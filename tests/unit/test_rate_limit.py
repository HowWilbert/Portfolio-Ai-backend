"""Unit tests for the sliding-window rate limiter (controllable clock)."""

import threading

import pytest

from portfolio_ai.core.rate_limit import (
    Limit,
    RateLimitedError,
    RateLimiter,
    chat_rate_limiter,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _limiter(clock, per_minute=2, global_per_minute=10, per_day=100) -> RateLimiter:
    return RateLimiter(
        [
            Limit("visitor-minute", per_minute, 60, per_visitor=True),
            Limit("visitor-day", per_day, 86400, per_visitor=True),
            Limit("global-minute", global_per_minute, 60, per_visitor=False),
        ],
        clock=clock,
    )


def test_allows_requests_up_to_the_limit(clock) -> None:
    limiter = _limiter(clock, per_minute=2)

    limiter.check("1.1.1.1")
    limiter.check("1.1.1.1")
    with pytest.raises(RateLimitedError):
        limiter.check("1.1.1.1")


def test_retry_after_is_time_until_the_oldest_request_expires(clock) -> None:
    limiter = _limiter(clock, per_minute=2)
    limiter.check("ip")
    clock.now += 20
    limiter.check("ip")
    clock.now += 10  # 30s after the first request

    with pytest.raises(RateLimitedError) as error:
        limiter.check("ip")

    assert error.value.retry_after_seconds == 30
    assert error.value.headers == {"Retry-After": "30"}
    assert error.value.status_code == 429


def test_window_slides(clock) -> None:
    limiter = _limiter(clock, per_minute=1)
    limiter.check("ip")
    clock.now += 60.5

    limiter.check("ip")  # the first request has left the window


def test_visitors_are_counted_separately(clock) -> None:
    limiter = _limiter(clock, per_minute=1)

    limiter.check("visitor-a")
    limiter.check("visitor-b")  # not affected by visitor-a


def test_global_limit_applies_across_visitors(clock) -> None:
    limiter = _limiter(clock, per_minute=5, global_per_minute=2)
    limiter.check("a")
    limiter.check("b")

    with pytest.raises(RateLimitedError):
        limiter.check("c")


def test_rejected_request_does_not_use_up_personal_quota(clock) -> None:
    """Checks are atomic: a request blocked by the global limit must not be
    recorded against the visitor's own limit."""
    limiter = _limiter(clock, per_minute=1, global_per_minute=1)
    limiter.check("a")
    with pytest.raises(RateLimitedError):
        limiter.check("b")  # blocked globally

    clock.now += 61
    limiter.check("b")  # b's personal quota is still unused


def test_daily_limit(clock) -> None:
    limiter = _limiter(clock, per_minute=100, per_day=3)
    for _ in range(3):
        limiter.check("ip")
        clock.now += 61

    with pytest.raises(RateLimitedError) as error:
        limiter.check("ip")
    assert error.value.retry_after_seconds > 3600


def test_concurrent_requests_never_exceed_the_limit(clock) -> None:
    limiter = _limiter(clock, per_minute=10, global_per_minute=10)
    allowed = []

    def attempt() -> None:
        try:
            limiter.check("same-ip")
            allowed.append(True)
        except RateLimitedError:
            pass

    threads = [threading.Thread(target=attempt) for _ in range(50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(allowed) == 10


def test_chat_limiter_defaults() -> None:
    limiter = chat_rate_limiter(per_minute=5, per_day=50, global_per_minute=2)

    assert [(lim.max_requests, lim.window_seconds) for lim in limiter._limits] == [
        (5, 60),
        (50, 86400),
        (2, 60),
    ]
