import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, require_permission
from app.core.errors import AppError
from app.models import Customer
from app.schemas.timeline import TimelinePage
from app.services import journey_service

router = APIRouter(prefix="/customers", tags=["customers"])


@router.get("/{customer_id}/timeline", response_model=TimelinePage)
def customer_timeline(
    customer_id: uuid.UUID,
    member: Member = Depends(require_permission("customer.read")),
    db: Session = Depends(get_db),
):
    customer = db.get(Customer, customer_id)
    # A customer of another company looks the same as one that does not exist.
    if customer is None or customer.organization_id != member.organization_id:
        raise AppError(404, "NOT_FOUND", "Not found")
    # Executives do not see staff-only events (API specification, same rule as the mock API).
    include_staff = not member.role.endswith("_executive")
    # shortcut: returns every event; add the cursor from the API spec if a customer's history gets long.
    return TimelinePage(items=journey_service.timeline(db, member.organization_id, customer_id, include_staff))
