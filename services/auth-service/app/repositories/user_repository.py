import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User


def get_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    return db.get(User, user_id)


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def list_by_ids(db: Session, ids: list[uuid.UUID]) -> list[User]:
    return list(db.scalars(select(User).where(User.id.in_(ids))))
