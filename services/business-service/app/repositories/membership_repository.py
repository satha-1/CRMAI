import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Membership, Role


def get(db: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> Membership | None:
    return db.scalar(
        select(Membership).where(Membership.organization_id == organization_id, Membership.user_id == user_id)
    )


def has_active(db: Session, user_id: uuid.UUID) -> bool:
    return db.scalar(select(Membership.id).where(Membership.user_id == user_id, Membership.is_active).limit(1)) is not None


def list_active_for_user(db: Session, user_id: uuid.UUID) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .where(Membership.user_id == user_id, Membership.is_active)
            .order_by(Membership.created_at, Membership.id)
        )
    )


def list_for_organization(db: Session, organization_id: uuid.UUID) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .where(Membership.organization_id == organization_id)
            .order_by(Membership.created_at, Membership.id)
        )
    )


def clear_manager(db: Session, organization_id: uuid.UUID, manager_id: uuid.UUID) -> None:
    db.execute(
        update(Membership)
        .where(Membership.organization_id == organization_id, Membership.manager_id == manager_id)
        .values(manager_id=None)
    )


def get_role(db: Session, name: str) -> Role:
    return db.scalars(select(Role).where(Role.name == name)).one()
