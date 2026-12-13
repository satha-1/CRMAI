import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, require_permission
from app.core.errors import AppError
from app.models import Customer, FollowUp, Lead
from app.schemas.followups import FollowUpComplete, FollowUpIn, FollowUpOut, FollowUpPage, FollowUpStatus
from app.services import business_client, journey_service

router = APIRouter(prefix="/followups", tags=["followups"])

MAX_DAYS_AHEAD = 30


def rejected(message: str) -> AppError:
    return AppError(400, "FOLLOWUP_REJECTED", message)


def load(db: Session, member: Member, followup_id: uuid.UUID) -> FollowUp:
    followup = db.get(FollowUp, followup_id)
    # A follow-up of another company looks the same as one that does not exist.
    if followup is None or followup.organization_id != member.organization_id:
        raise AppError(404, "NOT_FOUND", "Not found")
    return followup


@router.post("", response_model=FollowUpOut, status_code=201)
def create_followup(
    body: FollowUpIn,
    member: Member = Depends(require_permission("followup.write")),
    db: Session = Depends(get_db),
):
    now = datetime.now(UTC)
    scheduled = body.scheduled_at if body.scheduled_at.tzinfo else body.scheduled_at.replace(tzinfo=UTC)
    if scheduled <= now:
        raise rejected("Pick a time in the future")
    if scheduled > now + timedelta(days=MAX_DAYS_AHEAD):
        raise rejected(f"Pick a time within the next {MAX_DAYS_AHEAD} days")

    customer = db.get(Customer, body.customer_id)
    if customer is None or customer.organization_id != member.organization_id:
        raise rejected("Customer not found")
    if body.lead_id is not None:
        lead = db.get(Lead, body.lead_id)
        if lead is None or lead.organization_id != member.organization_id or lead.customer_id != customer.id:
            raise rejected("Lead not found for this customer")
    assignee = body.assigned_user_id or member.user_id
    if assignee != member.user_id and business_client.get_member_access(member.organization_id, assignee) is None:
        raise rejected("The assignee is not in this workspace")

    followup = FollowUp(
        organization_id=member.organization_id,
        customer_id=customer.id,
        lead_id=body.lead_id,
        conversation_id=body.conversation_id,
        assigned_user_id=assignee,
        channel_code=body.channel,
        scheduled_at=scheduled,
        reason=body.reason,
        status="scheduled",
        created_actor_type="user",
        created_actor_id=member.user_id,
    )
    db.add(followup)
    db.flush()
    journey_service.append(
        db,
        organization_id=member.organization_id,
        customer_id=customer.id,
        lead_id=body.lead_id,
        follow_up_id=followup.id,
        event_type="follow_up_scheduled",
        summary=f"Follow-up scheduled: {body.reason}",
        actor_type="user",
        actor_id=member.user_id,
        channel_code=body.channel,
    )
    db.commit()
    db.refresh(followup)
    return followup


@router.get("", response_model=FollowUpPage)
def list_followups(
    status: FollowUpStatus | None = None,
    due_before: datetime | None = None,
    assignee: Literal["me"] | uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    member: Member = Depends(require_permission("followup.read")),
    db: Session = Depends(get_db),
):
    query = select(FollowUp).where(FollowUp.organization_id == member.organization_id)
    if status is not None:
        query = query.where(FollowUp.status == status)
    if due_before is not None:
        query = query.where(FollowUp.scheduled_at <= due_before)
    if assignee is not None:
        query = query.where(FollowUp.assigned_user_id == (member.user_id if assignee == "me" else assignee))
    if customer_id is not None:
        query = query.where(FollowUp.customer_id == customer_id)
    try:
        offset = int(cursor) if cursor else 0
    except ValueError:
        raise AppError(400, "VALIDATION_FAILED", "Invalid cursor") from None
    # shortcut: offset cursor, fine for the follow-ups one company has; switch to a keyset cursor if it grows.
    rows = list(db.scalars(query.order_by(FollowUp.scheduled_at, FollowUp.id).offset(offset).limit(limit + 1)))
    more = len(rows) > limit
    return FollowUpPage(items=rows[:limit], next_cursor=str(offset + limit) if more else None)


@router.post("/{followup_id}/complete", response_model=FollowUpOut)
def complete_followup(
    followup_id: uuid.UUID,
    body: FollowUpComplete | None = None,
    member: Member = Depends(require_permission("followup.write")),
    db: Session = Depends(get_db),
):
    followup = load(db, member, followup_id)
    if followup.status != "scheduled":
        raise AppError(409, "CONFLICT", f"This follow-up is already {followup.status}")
    followup.status = "completed"
    followup.completed_at = datetime.now(UTC)
    if body and body.notes:
        followup.notes = body.notes
    journey_service.append(
        db,
        organization_id=member.organization_id,
        customer_id=followup.customer_id,
        lead_id=followup.lead_id,
        follow_up_id=followup.id,
        event_type="follow_up_completed",
        summary=f"Follow-up completed: {followup.reason}",
        actor_type="user",
        actor_id=member.user_id,
        channel_code=followup.channel_code,
    )
    db.commit()
    db.refresh(followup)
    return followup


@router.post("/{followup_id}/cancel", response_model=FollowUpOut)
def cancel_followup(
    followup_id: uuid.UUID,
    member: Member = Depends(require_permission("followup.write")),
    db: Session = Depends(get_db),
):
    followup = load(db, member, followup_id)
    if followup.status != "scheduled":
        raise AppError(409, "CONFLICT", f"This follow-up is already {followup.status}")
    followup.status = "cancelled"
    db.commit()
    db.refresh(followup)
    return followup
