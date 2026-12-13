
from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.db.session import SessionLocal


def get_db() -> Iterator[Session]:
    # Open a database session for the request
    with SessionLocal() as db:
        yield db
