import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.services import business_client


@dataclass(frozen=True)
class Member:
    """The signed-in person in the workspace named by X-Organization-Id."""

    user_id: uuid.UUID
    organization_id: uuid.UUID
    role: str
    permissions: frozenset[str]


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db


def get_member(request: Request) -> Member:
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
    try:
        organization_id = uuid.UUID(request.headers.get("x-organization-id", ""))
    except ValueError:
        raise AppError(403, "FORBIDDEN", "Choose a workspace") from None
    # Roles are per company and live in business-service (ADR-012), so they are read on each request.
    # shortcut: one internal call per request, add a short cache if it shows up in latency.
    access = business_client.get_member_access(organization_id, user_id)
    if access is None:
        raise AppError(403, "FORBIDDEN", "You are not a member of this workspace")
    return Member(user_id, organization_id, access["role"], frozenset(access["permissions"]))


def require_permission(code: str) -> Callable[..., Member]:
    def check(member: Member = Depends(get_member)) -> Member:
        if code not in member.permissions:
            raise AppError(403, "FORBIDDEN", "You do not have permission to do this")
        return member

    return check
