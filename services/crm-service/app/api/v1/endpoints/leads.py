import base64
import binascii
import json
import urllib.error
import urllib.request
import uuid

from app.schemas.leads import LeadUpdate
from app.services import business_client
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, func, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, require_permission
from app.core.config import get_settings
from app.core.errors import AppError, _error_response
from app.models import Customer, CustomerContact, Lead
from app.schemas.leads import LeadIn, LeadOut, LeadPage, LeadQuery
from app.services import journey_service


router = APIRouter(prefix="/leads", tags=["leads"])

OPEN_STATUSES = ("new", "contacted", "qualified")


# Read enabled channels from the existing business-service API.
def get_enabled_channels(member: Member) -> set[str]:
    url = (
        f"{get_settings().business_service_url}"
        f"/internal/users/{member.user_id}/access"
    )

    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.load(response)

        for membership in data["memberships"]:
            organization = membership["organization"]

            if organization["id"] == str(member.organization_id):
                return {
                    channel["code"]
                    for channel in organization["channels"]
                    if channel["is_enabled"]
                }

    except (
        urllib.error.URLError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
    ):
        raise AppError(
            502,
            "UPSTREAM_FAILED",
            "Could not check enabled channels",
        ) from None

    raise AppError(
        403,
        "FORBIDDEN",
        "Workspace membership not found",
    )


# Restrict lead queries to the current organization and role.
def scoped_leads(member: Member):
    statement = select(Lead).where(
        Lead.organization_id == member.organization_id
    )

    if member.role.endswith("_executive"):
        statement = statement.where(
            Lead.assigned_user_id == member.user_id
        )

    elif member.role == "sales_manager":
        statement = statement.where(
            Lead.status.in_(
                ("qualified", "converted", "lost")
            )
        )

    return statement


# Find an existing open lead for the same customer and product.
def find_duplicate(db, org_id, customer_id, product_name):
    if product_name is None:
        return None

    return db.scalar(
        select(Lead.id).where(
            Lead.organization_id == org_id,
            Lead.customer_id == customer_id,
            func.lower(Lead.product_name)
            == func.lower(product_name),
            Lead.status.in_(OPEN_STATUSES),
        )
    )


# Return the existing lead ID when a duplicate is rejected.
def duplicate_response(request, existing_id):
    return _error_response(
        request,
        409,
        "CONFLICT",
        "An open lead already exists for this product",
        details=[
            {
                "field": "product_name",
                "issue": "duplicate_open_lead",
                "existing_id": str(existing_id),
            }
        ],
    )


# Create a new lead.
@router.post("", response_model=LeadOut, status_code=201)
def create_lead(
    body: LeadIn,
    request: Request,
    member: Member = Depends(require_permission("lead.write")),
    db: Session = Depends(get_db),
):
    org_id = member.organization_id

    customer = db.scalar(
        select(Customer).where(
            Customer.id == body.customer_id,
            Customer.organization_id == org_id,
        )
    )

    if customer is None:
        raise AppError(404, "NOT_FOUND", "Customer not found")

    # A source channel must be enabled or known to the customer.
    known_contact = db.scalar(
        select(CustomerContact.id).where(
            CustomerContact.organization_id == org_id,
            CustomerContact.customer_id == customer.id,
            CustomerContact.channel_code == body.source_channel,
        ).limit(1)
    )

    if (
        body.source_channel != customer.preferred_channel
        and known_contact is None
        and body.source_channel not in get_enabled_channels(member)
    ):
        raise AppError(
            400,
            "VALIDATION_ERROR",
            "Source channel is not enabled or known to the customer",
        )

    existing_id = find_duplicate(
        db, org_id, customer.id, body.product_name
    )

    if existing_id is not None:
        return duplicate_response(request, existing_id)

    lead = Lead(
        organization_id=org_id,
        customer_id=customer.id,
        title=body.title,
        product_name=body.product_name,
        interest_summary=body.interest_summary,
        source_channel_code=body.source_channel,
        estimated_value=body.estimated_value,
        status="new",
        created_actor_type="user",
        created_actor_id=member.user_id,
        assigned_user_id=(
            member.user_id
            if member.role == "marketing_executive"
            else None
        ),
    )

    db.add(lead)

    try:
        db.flush()

        # Record the lead creation in the customer timeline.
        journey_service.append(
            db,
            organization_id=org_id,
            customer_id=customer.id,
            lead_id=lead.id,
            event_type="lead_created",
            summary=f"Lead created: {lead.title}",
            actor_type="user",
            actor_id=member.user_id,
            channel_code=lead.source_channel_code,
        )

        db.commit()

    except IntegrityError as error:
        db.rollback()

        # Handle concurrent duplicate lead requests.
        constraint = getattr(
            getattr(error.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint != "uq_leads_open_product":
            raise

        existing_id = find_duplicate(
            db, org_id, body.customer_id, body.product_name
        )

        if existing_id is None:
            raise AppError(
                409, "CONFLICT", "Duplicate open lead"
            )

        return duplicate_response(request, existing_id)

    db.refresh(lead)
    return lead


# Create an opaque pagination cursor.
def encode_cursor(lead):
    data = json.dumps([
        lead.created_at.isoformat(),
        str(lead.id),
    ])

    return base64.urlsafe_b64encode(
        data.encode()
    ).decode()


# Decode a pagination cursor.
def decode_cursor(cursor):
    try:
        data = json.loads(
            base64.b64decode(
                cursor,
                altchars=b"-_",
                validate=True,
            ).decode()
        )

        if not isinstance(data, list) or len(data) != 2:
            raise ValueError("Invalid cursor")

        created_at = datetime.fromisoformat(data[0])

        if created_at.tzinfo is None:
            raise ValueError("Invalid timestamp")

        return created_at, uuid.UUID(data[1])

    except (
        ValueError,
        TypeError,
        AttributeError,
        binascii.Error,
        OverflowError,
    ):
        raise AppError(
            400,
            "VALIDATION_ERROR",
            "Invalid pagination cursor",
        ) from None


# List and filter leads.
@router.get("", response_model=LeadPage)
def list_leads(
    query: Annotated[LeadQuery, Query()],
    member: Member = Depends(require_permission("lead.read")),
    db: Session = Depends(get_db),
):
    statement = scoped_leads(member)

    if query.status is not None:
        statement = statement.where(
            Lead.status == query.status
        )

    if query.customer_id is not None:
        statement = statement.where(
            Lead.customer_id == query.customer_id
        )

    if query.assignee is not None:
        assignee = (
            member.user_id
            if query.assignee == "me"
            else query.assignee
        )

        statement = statement.where(
            Lead.assigned_user_id == assignee
        )

    if query.cursor is not None:
        created_at, lead_id = decode_cursor(query.cursor)

        statement = statement.where(
            tuple_(Lead.created_at, Lead.id)
            < tuple_(created_at, lead_id)
        )

    statement = statement.order_by(
        Lead.created_at.desc(),
        Lead.id.desc(),
    ).limit(query.limit + 1)

    leads = list(db.scalars(statement))
    has_more = len(leads) > query.limit
    leads = leads[:query.limit]

    return LeadPage(
        items=[
            LeadOut.model_validate(lead)
            for lead in leads
        ],
        next_cursor=(
            encode_cursor(leads[-1])
            if has_more else None
        ),
    )


# Return an individual lead.
@router.get("/{lead_id}", response_model=LeadOut)
def get_lead(
    lead_id: uuid.UUID,
    member: Member = Depends(require_permission("lead.read")),
    db: Session = Depends(get_db),
):
    lead = db.scalar(
        scoped_leads(member).where(Lead.id == lead_id)
    )

    if lead is None:
        raise AppError(404, "NOT_FOUND", "Not found")

    return lead

# Update lead information and enforce status rules.
@router.patch("/{lead_id}", response_model=LeadOut)
def update_lead(
    lead_id: uuid.UUID,
    body: LeadUpdate,
    request: Request,
    member: Member = Depends(require_permission("lead.write")),
    db: Session = Depends(get_db),
):
    lead = db.scalar(
        scoped_leads(member)
        .where(Lead.id == lead_id)
        .with_for_update()
    )

    if lead is None:
        raise AppError(404, "NOT_FOUND", "Not found")

    changes = body.model_dump(exclude_unset=True)

    old_status = lead.status
    new_status = changes.get("status", old_status)

    # Closed leads cannot move directly back to new.
    if old_status in ("converted", "lost") and new_status == "new":
        raise AppError(
            400,
            "VALIDATION_ERROR",
            "Cannot move a converted or lost lead back to new",
        )

    # Conversion requires additional permission.
    if (
        new_status == "converted"
        and old_status != new_status
        and "customer.write" not in member.permissions
    ):
        raise AppError(
            403,
            "FORBIDDEN",
            "Customer write permission is required",
        )

    # Validate assigned user membership.
    if changes.get("assigned_user_id") is not None:
        access = business_client.get_member_access(
            member.organization_id,
            changes["assigned_user_id"],
        )

        if access is None:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                "Assigned user is not an active workspace member",
            )

    product_name = changes.get(
        "product_name", lead.product_name
    )

    customer_id = lead.customer_id
    org_id = member.organization_id

    # Prevent duplicate open leads after an update.
    if new_status in OPEN_STATUSES and product_name is not None:
        existing_id = db.scalar(
            select(Lead.id).where(
                Lead.organization_id == org_id,
                Lead.customer_id == customer_id,
                Lead.id != lead_id,
                func.lower(Lead.product_name)
                == func.lower(product_name),
                Lead.status.in_(OPEN_STATUSES),
            )
        )

        if existing_id is not None:
            return duplicate_response(request, existing_id)

    # Apply only fields provided by the request.
    for field, value in changes.items():
        if getattr(lead, field) != value:
            setattr(lead, field, value)

    try:
        db.flush()

        # Record timeline events only when status changes.
        if old_status != new_status:
            events = []

            if new_status == "qualified":
                events.append(
                    ("qualification", f"Lead qualified: {lead.title}")
                )

            elif new_status == "converted":
                events.extend([
                    ("conversion", f"Lead converted: {lead.title}"),
                    ("purchase", "Purchase confirmed by staff"),
                ])

            for event_type, summary in events:
                journey_service.append(
                    db,
                    organization_id=org_id,
                    customer_id=customer_id,
                    lead_id=lead_id,
                    event_type=event_type,
                    summary=summary,
                    actor_type="user",
                    actor_id=member.user_id,
                    channel_code=lead.source_channel_code,
                )

        db.commit()

    except IntegrityError as error:
        db.rollback()

        constraint = getattr(
            getattr(error.orig, "diag", None),
            "constraint_name",
            None,
        )

        if constraint != "uq_leads_open_product":
            raise

        existing_id = find_duplicate(
            db, org_id, customer_id, product_name
        )

        if existing_id is not None:
            return duplicate_response(request, existing_id)

        raise AppError(
            409, "CONFLICT", "Duplicate open lead"
        )

    db.refresh(lead)
    return lead