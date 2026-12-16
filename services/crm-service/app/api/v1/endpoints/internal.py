import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Customer, CustomerContact
from app.services import journey_service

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


CHANNEL_NAMES = {"website": "the website", "whatsapp": "WhatsApp", "facebook": "Messenger", "instagram": "Instagram"}


class VisitorIn(BaseModel):
    organization_id: uuid.UUID
    # The sender's handle on that channel: the widget's visitor_session_id, or a WhatsApp number (wa_id).
    external_identity: str | None = Field(default=None, min_length=1, max_length=320)
    channel: Literal["website", "whatsapp", "facebook", "instagram"] = "website"
    # What the channel tells us about a new sender, for example a WhatsApp profile name and number.
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    primary_phone: str | None = Field(default=None, min_length=1, max_length=32)


class VisitorOut(BaseModel):
    customer_id: uuid.UUID


@router.post("/customers/visitor", response_model=VisitorOut, status_code=201)
def create_visitor(body: VisitorIn, db: Session = Depends(get_db)):
    """Finds the customer behind a channel identity, or makes a provisional one (CRM-30)."""
    # Only this exact identity matches. An email or phone a visitor types is not proof of who they are.
    if body.external_identity:
        known = db.scalar(
            select(CustomerContact.customer_id).where(
                CustomerContact.organization_id == body.organization_id,
                CustomerContact.channel_code == body.channel,
                CustomerContact.external_identity == body.external_identity,
            )
        )
        if known:
            return VisitorOut(customer_id=known)
    customer = Customer(
        organization_id=body.organization_id,
        full_name=body.full_name or ("Website visitor" if body.channel == "website" else f"{CHANNEL_NAMES[body.channel]} contact"),
        primary_phone=body.primary_phone,
        status="provisional",
        preferred_channel=body.channel,
    )
    db.add(customer)
    db.flush()
    if body.external_identity:
        db.add(
            CustomerContact(
                organization_id=body.organization_id,
                customer_id=customer.id,
                channel_code=body.channel,
                external_identity=body.external_identity,
            )
        )
    journey_service.append(
        db,
        organization_id=body.organization_id,
        customer_id=customer.id,
        event_type="first_contact",
        summary="Started a chat on the website" if body.channel == "website" else f"First message on {CHANNEL_NAMES[body.channel]}",
        actor_type="system",
        channel_code=body.channel,
    )
    db.commit()
    return VisitorOut(customer_id=customer.id)
