import uuid
from collections.abc import Callable, Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models import Membership
from app.repositories import membership_repository


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def get_current_user(request: Request, db: Session = Depends(get_db)) -> uuid.UUID:
    """The signed-in person's account id. The account itself lives in auth-service (ADR-012)."""
    # Kong has already checked the signature and expiry. This service checks again,
    # so a request that skips Kong is still rejected.
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError(401, "AUTH_INVALID", "Please sign in")
    claims = decode_access_token(token)
    try:
        user_id = uuid.UUID(claims["sub"])
    except ValueError:
        raise AppError(401, "AUTH_INVALID", "Please sign in") from None
    # Someone removed from every company is signed out, as auth-service also refuses their refresh.
    if not membership_repository.has_active(db, user_id):
        raise AppError(401, "AUTH_INVALID", "Please sign in")
    return user_id


def get_membership(request: Request, user_id: uuid.UUID = Depends(get_current_user), db: Session = Depends(get_db)) -> Membership:
    """The person's place in the company named by X-Organization-Id (ADR-010)."""
    try:
        organization_id = uuid.UUID(request.headers.get("x-organization-id", ""))
    except ValueError:
        raise AppError(403, "FORBIDDEN", "Choose a workspace") from None
    membership = membership_repository.get(db, organization_id, user_id)
    if membership is None or not membership.is_active:
        raise AppError(403, "FORBIDDEN", "You are not a member of this workspace")
    return membership


def require_permission(code: str) -> Callable[..., Membership]:
    def check(membership: Membership = Depends(get_membership)) -> Membership:
        # Loaded from the database on each request, so a role change applies at once.
        if code not in {p.code for p in membership.role.permissions}:
            raise AppError(403, "FORBIDDEN", "You do not have permission to do this")
        return membership

    return check
