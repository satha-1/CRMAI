import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Customer

# Kong has no route to /internal and this service publishes no port, so only other containers reach it.
router = APIRouter(prefix="/internal", tags=["internal"])


class CustomerLookupIn(BaseModel):
    organization_id: uuid.UUID
    ids: list[uuid.UUID] = Field(max_length=500)


class CustomerNameOut(BaseModel):
    id: uuid.UUID
    full_name: str


@router.post("/customers/lookup", response_model=list[CustomerNameOut])
def lookup_customers(body: CustomerLookupIn, db: Session = Depends(get_db)):
    """Names for the inbox in omnichannel-service. Only this company's customers are returned."""
    query = select(Customer.id, Customer.full_name).where(
        Customer.organization_id == body.organization_id, Customer.id.in_(body.ids)
    )
    return [CustomerNameOut(id=row.id, full_name=row.full_name) for row in db.execute(query)]
