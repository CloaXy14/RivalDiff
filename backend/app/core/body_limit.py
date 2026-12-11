"""ASGI middleware capping HTTP request body size (blueprint §10.7 Abuse)."""

from __future__ import annotations

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

DEFAULT_MAX_BODY_BYTES = 64 * 1024


class BodySizeLimitMiddleware:
    """Reject requests whose body exceeds the per-route byte limit with HTTP 413.

    Checks Content-Length up front; chunked bodies without one are buffered up to
    the limit, so they cannot bypass the cap.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        default_max_bytes: int = DEFAULT_MAX_BODY_BYTES,
        route_limits: dict[tuple[str, str], int] | None = None,
    ) -> None:
        self.app = app
        self.default_max_bytes = default_max_bytes
        self.route_limits = route_limits or {}

    def _limit_for(self, scope: Scope) -> int:
        key = (scope.get("method", "GET").upper(), scope.get("path", ""))
        return self.route_limits.get(key, self.default_max_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self._limit_for(scope)
        declared_present = False
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                declared_present = True
                try:
                    declared = int(value)
                except ValueError:
                    declared = -1
                if declared < 0 or declared > limit:
                    await self._reject(send, limit)
                    return
                break

        if declared_present:
            # The ASGI server enforces Content-Length framing, so the check above suffices.
            await self.app(scope, receive, send)
            return

        # No Content-Length (chunked): buffer up to the limit, then replay to the app.
        # Raising mid-stream would be swallowed by FastAPI's body parser as a 400.
        chunks: list[bytes] = []
        received = 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return  # client disconnected
            body = message.get("body", b"")
            received += len(body)
            if received > limit:
                await self._reject(send, limit)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break

        buffered: Message | None = {
            "type": "http.request",
            "body": b"".join(chunks),
            "more_body": False,
        }

        async def replay_receive() -> Message:
            nonlocal buffered
            if buffered is not None:
                message, buffered = buffered, None
                return message
            return await receive()

        await self.app(scope, replay_receive, send)

    @staticmethod
    async def _reject(send: Send, limit: int) -> None:
        body = json.dumps(
            {"error": "payload_too_large", "max_bytes": limit},
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
