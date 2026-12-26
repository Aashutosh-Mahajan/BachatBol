import logging
from traceback import walk_tb
from uuid import uuid4

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from services.money import label


class ApiError(Exception):
    def __init__(self, status, code, message, *, details=None, retry_after=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details or {}
        self.retry_after = retry_after


def register_errors(app: FastAPI):
    @app.exception_handler(ApiError)
    async def error(request: Request, exc: ApiError):
        language = request.query_params.get("language") or request.headers.get(
            "Language"
        )
        message = str(exc)
        if language and language != "en-IN":
            if exc.code == "VALIDATION" and "max_pages" in exc.details:
                key = "error_statement_over" if "pages_over" in exc.details else "error_statement_pages"
                message = label(key, language, message).format(**exc.details)
            else:
                message = label("error_" + exc.code.lower(), language, message)
        headers = {}
        if exc.status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        if exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": message,
                    "details": exc.details,
                    "request_id": request.scope.get("request_id") or str(uuid4()),
                    "retryable": exc.status in (429, 503),
                    "retry_after_s": exc.retry_after,
                }
            },
            status_code=exc.status,
            headers=headers,
        )

    # A specific handler runs inside CORS, unlike the catch-all 500 handler.
    @app.exception_handler(psycopg.OperationalError)
    async def database_unavailable(request: Request, exc: psycopg.OperationalError):
        # Never log raw URLs, parameters, credentials or driver messages.
        route = getattr(request.scope.get("route"), "path", "unknown")
        phase = (
            "connect"
            if any(
                frame.f_code.co_name == "connect"
                for frame, _ in walk_tb(exc.__traceback__)
            )
            else "operation"
        )
        logging.getLogger("uvicorn.error").warning(
            "database unavailable method=%s route=%s pool=none phase=%s error=%s sqlstate=%s",
            request.method,
            route,
            phase,
            type(exc).__name__,
            exc.sqlstate or "none",
        )
        return await error(
            request,
            ApiError(
                503,
                "DATABASE_UNAVAILABLE",
                "We could not reach your data. Please try again.",
                retry_after=5,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        return await error(request, ApiError(422, "VALIDATION", "Invalid request"))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code = {404: "NOT_FOUND", 413: "TOO_LARGE", 401: "UNAUTHENTICATED"}.get(
            exc.status_code, "NOT_FOUND"
        )
        return await error(
            request, ApiError(exc.status_code, code, "Request could not be served")
        )

    @app.exception_handler(Exception)
    async def internal(request: Request, exc: Exception):
        return await error(request, ApiError(500, "INTERNAL", "Internal server error"))

    return error
