import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.business import AccessOut, OrganizationIn, OrganizationOut, WorkspaceIn
from app.services import access_service, organization_service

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
