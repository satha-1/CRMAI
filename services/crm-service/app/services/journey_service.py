import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ACTOR_TYPES, EVENT_TYPES, VISIBILITIES, CustomerInteraction


def append(
    db: Session,
    *,
    organization_id: uuid.UUID,
    customer_id: uuid.UUID,
    event_type: str,
    summary: str,
    actor_type: str,
    actor_id: uuid.UUID | None = None,
    channel_code: str | None = None,
    visibility: str = "customer_safe",
    lead_id: uuid.UUID | None = None,
    follow_up_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    escalation_id: uuid.UUID | None = None,
    metadata: dict | None = None,
) -> CustomerInteraction:
    """Adds one timeline event. The caller commits, so the event saves in the same transaction as its change."""
    if event_type not in EVENT_TYPES or actor_type not in ACTOR_TYPES or visibility not in VISIBILITIES:
        raise ValueError(f"Unknown timeline value: {event_type}, {actor_type}, {visibility}")
    event = CustomerInteraction(
        organization_id=organization_id,
        customer_id=customer_id,
        event_type=event_type,
        summary=summary[:500],
        actor_type=actor_type,
        actor_id=actor_id,
        channel_code=channel_code,
        visibility=visibility,
        lead_id=lead_id,
        follow_up_id=follow_up_id,
        conversation_id=conversation_id,
        escalation_id=escalation_id,
        metadata_=metadata or {},
    )
    db.add(event)
    return event


def timeline(db: Session, organization_id: uuid.UUID, customer_id: uuid.UUID, include_staff: bool) -> list[CustomerInteraction]:
    query = select(CustomerInteraction).where(
        CustomerInteraction.organization_id == organization_id, CustomerInteraction.customer_id == customer_id
    )
    if not include_staff:
        query = query.where(CustomerInteraction.visibility == "customer_safe")
    return list(db.scalars(query.order_by(CustomerInteraction.occurred_at, CustomerInteraction.seq)))
