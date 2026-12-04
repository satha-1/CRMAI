
import logging
import uuid
import traceback

from fastapi import FastAPI, Request
from pathlib import Path
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


logger = logging.getLogger("crmai.errors")


# Custom exception for application-specific errors
class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


# Create or reuse the request ID for error tracking
def get_request_id(request: Request) -> str:
    request_id = (
        getattr(request.state, "request_id", None)
        or request.headers.get("X-Request-ID")
        or str(uuid.uuid4())
    )

    request.state.request_id = request_id
    return request_id


# Create a standard JSON error response
def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: list | None = None,
    headers: dict | None = None
):
    request_id = get_request_id(request)

    body = {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "request_id": request_id
        }
    }

    return JSONResponse(
        content=body,
        status_code=status,
        headers={
            **(headers or {}),
            "X-Request-ID": request_id
        }
    )


# Log exception locations without exposing sensitive values
def log_unexpected_error(
    request: Request,
    exc: Exception
) -> None:

    frames = traceback.extract_tb(exc.__traceback__)

    stack_trace = [
        {
            "file": Path(frame.filename).name,
            "line": frame.lineno,
            "function": frame.name
        }
        for frame in frames
    ]

    logger.error(
        "unexpected_error",
        extra={
            "request_id": get_request_id(request),
            "code": "INTERNAL",
            "exception_type": type(exc).__name__,
            "stack_trace": stack_trace
        }
    )

# Register all error handlers with the FastAPI application
def register_error_handlers(app: FastAPI) -> None:

    @app.exception_handler(AppError)
    async def handle_app_error(
        request: Request, exc: AppError
    ):
        return error_response(
            request,
            exc.status,
            exc.code,
            exc.message
        )

    # Handle invalid input data
    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ):
        details = [
            {
                "field": ".".join(
                    str(part)
                    for part in error["loc"]
                    if part != "body"
                ),
                "issue": error["type"]
            }
            for error in exc.errors()
        ]

        return error_response(
            request,
            400,
            "VALIDATION_ERROR",
            "Invalid request data",
            details
        )

    # Handle standard HTTP errors
    @app.exception_handler(HTTPException)
    async def handle_http_error(
        request: Request, exc: HTTPException
    ):
        error_codes = {
            400: "VALIDATION_ERROR",
            401: "AUTH_INVALID",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "CONFLICT",
            429: "RATE_LIMITED",
            500: "INTERNAL",
            502: "UPSTREAM_FAILED"
        }

        code = error_codes.get(
            exc.status_code,
            "HTTP_ERROR"
        )

        message = (
            "Something went wrong"
            if exc.status_code >= 500
            else str(exc.detail)
        )

        return error_response(
            request,
            exc.status_code,
            code,
            message,
            headers=exc.headers
        )

    # Handle unexpected server errors
    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, exc: Exception
    ):
        log_unexpected_error(request, exc)

        return error_response(
            request,
            500,
            "INTERNAL",
            "Something went wrong"
        )
