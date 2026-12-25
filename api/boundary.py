"""Bound request bodies before parsing, and log only generated IDs and status."""

import logging
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request

from .errors import ApiError

log = logging.getLogger("uvicorn.error")
JSON_LIMIT = 256 * 1024


class RequestBoundary:
    def __init__(self, app, error):
        self.app = app
        self.error = error

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = str(uuid4())
        scope["request_id"] = request_id
        path = scope["path"]

        started = False

        async def report(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                if path.startswith("/account") or path == "/demo/session":
                    headers["Cache-Control"] = "no-store"
                level = logging.ERROR if message["status"] >= 500 else logging.INFO
                log.log(level, "request_id=%s status=%d", request_id, message["status"])
            await send(message)

        # Keep unexpected errors inside CORS. Never restart a response midstream.
        try:
            await self.dispatch(scope, receive, report)
        except Exception:
            if started:
                raise
            response = await self.error(
                Request(scope), ApiError(500, "INTERNAL", "Internal server error")
            )
            await response(scope, receive, report)

    async def dispatch(self, scope, receive, report):
        path = scope["path"]

        async def reject():
            response = await self.error(
                Request(scope), ApiError(413, "TOO_LARGE", "Request body too large")
            )
            await response(scope, receive, report)

        headers = Headers(scope=scope)
        limit = JSON_LIMIT
        if path in {"/captures/voice", "/captures/image", "/captures/statement"}:
            limit = 11 * 1024 * 1024
        length = headers.get("content-length", "0")
        if not length.isdecimal() or len(length) > 12 or int(length) > limit:
            return await reject()
        if (
            scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}
            or int(length)
            or "transfer-encoding" in headers
        ):
            body = bytearray()
            while True:
                part = await receive()
                if part["type"] == "http.disconnect":
                    return
                chunk = part.get("body", b"")
                if len(body) + len(chunk) > limit:
                    return await reject()
                body.extend(chunk)
                if not part.get("more_body"):
                    break
            pending = True

            async def replay():
                nonlocal pending
                if pending:
                    pending = False
                    return {
                        "type": "http.request",
                        "body": bytes(body),
                        "more_body": False,
                    }
                return await receive()

            return await self.app(scope, replay, report)
        return await self.app(scope, receive, report)
