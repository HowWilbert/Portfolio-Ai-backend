"""Unit tests for the request body size limit, called directly via ASGI.

Calling the middleware directly lets us simulate a chunked upload with no
Content-Length header, which the HTTP test client can't easily produce.
"""

import asyncio
import json

from starlette.requests import Request
from starlette.responses import PlainTextResponse

from portfolio_ai.core.middleware import MaxBodySizeMiddleware


async def _reading_app(scope, receive, send) -> None:
    """A tiny app that reads the whole body, then answers 200."""
    request = Request(scope, receive)
    try:
        body = await request.body()
        response = PlainTextResponse(f"read {len(body)} bytes")
    except Exception:  # the client "disconnected"
        response = PlainTextResponse("error parsing body", status_code=400)
    await response(scope, receive, send)


def _run(chunks: list[bytes], headers: list[tuple[bytes, bytes]], limit: int):
    """Send ``chunks`` through the middleware; return (status, body)."""
    messages = [
        {"type": "http.request", "body": chunk, "more_body": i < len(chunks) - 1}
        for i, chunk in enumerate(chunks)
    ]
    sent: list[dict] = []

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/", "headers": headers}
    asyncio.run(
        MaxBodySizeMiddleware(_reading_app, max_body_size=limit)(scope, receive, send)
    )

    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(
        m.get("body", b"") for m in sent if m["type"] == "http.response.body"
    )
    assert sum(m["type"] == "http.response.start" for m in sent) == 1  # one response
    return status, body


def test_small_body_passes_through() -> None:
    status, body = _run([b"abc", b"def"], [], limit=10)

    assert (status, body) == (200, b"read 6 bytes")


def test_declared_content_length_over_limit_is_rejected_immediately() -> None:
    status, body = _run([b"x"], [(b"content-length", b"999999")], limit=10)

    assert status == 413
    assert json.loads(body)["error"]["code"] == "file_too_large"


def test_chunked_body_over_limit_is_rejected_while_streaming() -> None:
    """No Content-Length: bytes are counted as they arrive."""
    status, body = _run([b"x" * 6, b"x" * 6, b"x" * 6], [], limit=10)

    assert status == 413
    assert json.loads(body)["error"]["code"] == "file_too_large"
