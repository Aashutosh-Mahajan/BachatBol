from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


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
        headers = {}
        if exc.status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        if exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                    "details": exc.details,
                    "request_id": str(uuid4()),
                    "retryable": exc.status in (429, 503),
                    "retry_after_s": exc.retry_after,
                }
            },
            status_code=exc.status,
            headers=headers,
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
