
from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.errors import AppError, register_error_handlers
from app.core.logging import (
    configure_logging,
    register_request_logging
)


# Load application settings
settings = get_settings()

# Configure structured logging
configure_logging()

# Create the FastAPI application
app = FastAPI(
    title=f"CRMAI {settings.service_name}",
    version="0.1.0"
)

# Register standard error handlers
register_error_handlers(app)

# Register request logging middleware
register_request_logging(app)

class HealthResponse(BaseModel):
    status: str
    service: str

# Check whether the service and database are working
@app.get(
    "/health",
    response_model=HealthResponse,
    responses={
        503: {"description": "Database unavailable"}
    }
)
def health(db: Session = Depends(get_db)):

    try:
        db.execute(text("SELECT 1"))

    except SQLAlchemyError:
        raise AppError(
            503,
            "SERVICE_UNAVAILABLE",
            "Database is unavailable"
        ) from None

    return {
        "status": "ok",
        "service": settings.service_name
    }
