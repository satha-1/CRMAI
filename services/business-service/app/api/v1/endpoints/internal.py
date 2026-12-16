import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.errors import AppError
from app.repositories import membership_repository
from sqlalchemy import select
from app.models import Organization
from app.schemas.business import AccessOut, MemberAccessOut, OrganizationIn, OrganizationOut, StaffPage, WorkspaceIn
from app.services import access_service, organization_service, staff_service

# Kong has no route to /internal and this service publishes no port, so only other containers reach it.
router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/users/{user_id}/access", response_model=AccessOut)
def get_access(user_id: uuid.UUID, db: Session = Depends(get_db)):
    return access_service.get_access(db, user_id)


@router.post("/workspaces", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_workspace(body: WorkspaceIn, db: Session = Depends(get_db)):
    """Signup in auth-service: a new company with this account as its admin."""
    return organization_service.create_for_signup(
        db, body.user_id, OrganizationIn(name=body.name, industry=body.industry)
    )
    return organization_service.create(db, body.user_id, OrganizationIn(name=body.name, industry=body.industry))


@router.get("/organizations/{organization_id}/members/{user_id}", response_model=MemberAccessOut)
def get_member_access(organization_id: uuid.UUID, user_id: uuid.UUID, db: Session = Depends(get_db)):
    """Other services check permissions here for the workspace in X-Organization-Id (ADR-012)."""
    membership = membership_repository.get(db, organization_id, user_id)
    if membership is None or not membership.is_active:
        raise AppError(404, "NOT_FOUND", "Not a member of this workspace")
    return MemberAccessOut(role=membership.role.name, permissions=sorted(p.code for p in membership.role.permissions))


@router.get("/organizations/{organization_id}/staff", response_model=StaffPage)
def list_staff(organization_id: uuid.UUID, db: Session = Depends(get_db)):
    """crm-service builds a manager's team view from this: names, roles and who reports to whom."""
    return staff_service.list_staff(db, organization_id)


@router.get("/widget-keys/{widget_key}")
def resolve_widget_key(widget_key: str, db: Session = Depends(get_db)):
    """omnichannel-service turns the public widget key into a company here."""
    organization_id = db.scalar(select(Organization.id).where(Organization.widget_key == widget_key))
    if organization_id is None:
        raise AppError(404, "NOT_FOUND", "Unknown widget key")
    return {"organization_id": str(organization_id)}
