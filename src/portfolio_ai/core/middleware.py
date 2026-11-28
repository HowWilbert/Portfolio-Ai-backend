"""ASGI middleware limiting the size of request bodies.

Why middleware and not a check in the route? FastAPI reads and stores the
whole multipart body (spooling large files to disk) *before* any route code
or dependency runs. Without an earlier limit, a client could send gigabytes
and fill the server's disk before we ever get a chance to reject it.

Two checks:
1. A declared ``Content-Length`` above the limit is rejected immediately,
   before any of the body is read.
2. Bodies without a declared length (chunked uploads) are counted as they
   arrive; once the limit is passed, reading stops and 413 is returned.
"""

import json
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from portfolio_ai.core.errors import error_body

# Room for multipart boundaries and part headers on top of the file itself.
MULTIPART_OVERHEAD_BYTES = 64 * 1024


class MaxBodySizeMiddleware:
    def __init__(self, app: ASGIApp, max_body_size: int) -> None:
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = self._declared_length(scope)
        if declared is not None and declared > self.max_body_size:
            await self._reject(send)
            return

        received = 0
        too_large = False
        response_started = False
        rejected = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_size:
                    too_large = True
                    # Pretend the client went away so the app stops reading.
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started, rejected
            if too_large and not response_started:
                # Replace whatever the app tries to send (typically a 400
                # "error parsing body") with our 413, exactly once.
                if not rejected:
                    rejected = True
                    await self._reject(send)
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not too_large:
                raise
            if not rejected and not response_started:
                await self._reject(send)

    @staticmethod
    def _declared_length(scope: Scope) -> int | None:
        for name, value in scope["headers"]:
            if name == b"content-length":
                try:
                    return int(value)
                except ValueError:
                    return None
        return None

    async def _reject(self, send: Send) -> None:
        limit_mb = (self.max_body_size - MULTIPART_OVERHEAD_BYTES) / 1_048_576
        body: dict[str, Any] = error_body(
            "file_too_large",
            f"The request is too large; the maximum upload size is {limit_mb:.0f} MB.",
        )
        payload = json.dumps(body).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(payload)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})
