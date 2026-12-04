import uuid

from sqlalchemy.orm import Session

from app.repositories import membership_repository
from app.schemas.business import AccessOut, MembershipOut, OrganizationOut


def get_access(db: Session, user_id: uuid.UUID) -> AccessOut:
    """What auth-service puts in tokens and /auth/me. The first company joined sets the role."""
    memberships = membership_repository.list_active_for_user(db, user_id)
    first = memberships[0].role if memberships else None
    return AccessOut(
        role=first.name if first else None,
        permissions=sorted(p.code for p in first.permissions) if first else [],
        memberships=[
            MembershipOut(organization=OrganizationOut.model_validate(m.organization), role=m.role.name)
            for m in memberships
        ],
    )
