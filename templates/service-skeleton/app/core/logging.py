
import json
import logging
import sys
import time

from datetime import datetime, timezone

from fastapi import FastAPI, Request

from app.core.config import get_settings
from app.core.errors import (
    get_request_id,
    error_response,
    log_unexpected_error
)


# Convert log records into structured JSON
class JsonFormatter(logging.Formatter):

    def format(self, record: logging.LogRecord) -> str:

        log_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname.lower(),
            "service": get_settings().service_name,
            "event": record.getMessage()
        }

        # Add request-related information when available
        fields = (
    "request_id",
    "method",
    "path",
    "status",
    "duration_ms",
    "user_id",
    "code",
    "exception_type",
    "stack_trace"
)

        for field in fields:
            if hasattr(record, field):
                log_data[field] = getattr(record, field)

        return json.dumps(log_data, default=str)


# Configure application logging
def configure_logging() -> None:

    logger = logging.getLogger("crmai")

    logger.setLevel(
        get_settings().log_level.upper()
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    logger.handlers.clear()
    logger.addHandler(handler)
    logger.propagate = False


# Register middleware to log every HTTP request
def register_request_logging(app: FastAPI) -> None:

    logger = logging.getLogger("crmai.requests")

    @app.middleware("http")
    async def log_request(request: Request, call_next):

        request_id = get_request_id(request)
        start_time = time.perf_counter()
        status = 500

        try:
            response = await call_next(request)

            status = response.status_code
            response.headers["X-Request-ID"] = request_id

            return response

        except Exception as exc:
                        status = 500
                        log_unexpected_error(request, exc)
                        return error_response(
                                request,
                                500,
                                "INTERNAL",
                                "Something went wrong"
                        )

        finally:

            duration_ms = round(
                (time.perf_counter() - start_time) * 1000,
                2
            )

            route = request.scope.get("route")
            path = getattr(route, "path", "unmatched")

            log_data = {
                "request_id": request_id,
                "method": request.method,
                "path": path,
                "status": status,
                "duration_ms": duration_ms
            }

            user_id = getattr(
                request.state, "user_id", None
            )

            if user_id is not None:
                log_data["user_id"] = str(user_id)

            # Avoid filling logs with repeated health checks
            if path == "/health" and status == 200:
                level = logging.DEBUG

            elif status >= 500:
                level = logging.ERROR

            else:
                level = logging.INFO

            logger.log(
                level,
                "request_finished",
                extra=log_data
            )
