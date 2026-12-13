import uuid
import base64
import binascii
import json
from datetime import datetime
from typing import Annotated
from app.schemas.customers import CustomerUpdate
from app.services import business_client
from sqlalchemy.exc import IntegrityError
from app.models import CustomerContact

from app.schemas.customers import (
    CustomerContactIn,
    CustomerContactOut,
    CustomerContactPage,
)

from fastapi import Query
from sqlalchemy import or_, tuple_
from app.schemas.customers import CustomerPage, CustomerQuery
from app.schemas.customers import CustomerOut
from sqlalchemy import select, func
from app.schemas.customers import CustomerIn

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

# Return the details of a customer in the current organization.
@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(
    customer_id: uuid.UUID,
    member: Member = Depends(require_permission("customer.read")),
    db: Session = Depends(get_db),
):
    customer = db.get(Customer, customer_id)

    # Prevent access to customers belonging to another organization.
    if customer is None or customer.organization_id != member.organization_id:
        raise AppError(404, "NOT_FOUND", "Not found")

    return customer

# Create a new customer in the current organization.
@router.post("", response_model=CustomerOut, status_code=201)
def create_customer(
    body: CustomerIn,
    member: Member = Depends(require_permission("customer.write")),
    db: Session = Depends(get_db),
):
    org_id = member.organization_id

    # Check field lengths against the existing database model.
    for field, max_length in (
        ("primary_email", 254),
        ("primary_phone", 32),
        ("company_name", 160),
    ):
        value = getattr(body, field)

        if value is not None and len(value) > max_length:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                f"{field} must not exceed {max_length} characters",
            )

    # Check for duplicate email within the organization.
    if body.primary_email is not None:
        existing_email = db.scalar(
            select(Customer.id).where(
                Customer.organization_id == org_id,
                func.lower(Customer.primary_email)
                == body.primary_email.lower(),
            )
        )

        if existing_email is not None:
            raise AppError(
                409,
                "CONFLICT",
                "Customer email already exists",
            )

    # Check for duplicate phone number within the organization.
    if body.primary_phone is not None:
        existing_phone = db.scalar(
            select(Customer.id).where(
                Customer.organization_id == org_id,
                Customer.primary_phone == body.primary_phone,
            )
        )

        if existing_phone is not None:
            raise AppError(
                409,
                "CONFLICT",
                "Customer phone number already exists",
            )

    # Use existing database defaults for omitted fields.
    customer = Customer(
        organization_id=org_id,
        **body.model_dump(exclude_unset=True),
    )

    # Save the new customer to the database.
    db.add(customer)
    db.commit()
    db.refresh(customer)

    return customer


# Encode the last customer's position for pagination.
def encode_customer_cursor(
    customer: Customer | CustomerContact,
) -> str:
    data = json.dumps([
        customer.created_at.isoformat(),
        str(customer.id),
    ])

    return base64.urlsafe_b64encode(
        data.encode()
    ).decode()


# Decode and validate the pagination cursor.
def decode_customer_cursor(cursor: str):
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

        customer_id = uuid.UUID(data[1])

        return created_at, customer_id

    except (ValueError, TypeError, AttributeError,
            binascii.Error, OverflowError):
        raise AppError(
            400,
            "VALIDATION_ERROR",
            "Invalid pagination cursor",
        )


# Return customers belonging to the current organization.
@router.get("", response_model=CustomerPage)
def list_customers(
    query: Annotated[CustomerQuery, Query()],
    member: Member = Depends(require_permission("customer.read")),
    db: Session = Depends(get_db),
):
    # Prevent access to customers of other organizations.
    statement = select(Customer).where(
        Customer.organization_id == member.organization_id
    )

    # Search by name, email or phone number.
    if query.q:
        search = query.q.strip()

        if search:
            statement = statement.where(
                or_(
                    Customer.full_name.icontains(
                        search, autoescape=True
                    ),
                    Customer.primary_email.icontains(
                        search, autoescape=True
                    ),
                    Customer.primary_phone.icontains(
                        search, autoescape=True
                    ),
                )
            )

    # Filter customers by their status.
    if query.status is not None:
        statement = statement.where(
            Customer.status == query.status
        )

    # Continue from the previous page.
    if query.cursor is not None:
        created_at, customer_id = decode_customer_cursor(
            query.cursor
        )

        statement = statement.where(
            tuple_(Customer.created_at, Customer.id)
            < tuple_(created_at, customer_id)
        )

    # Return the newest customers first.
    statement = statement.order_by(
        Customer.created_at.desc(),
        Customer.id.desc(),
    ).limit(query.limit + 1)

    customers = list(db.scalars(statement))

    has_more = len(customers) > query.limit
    customers = customers[:query.limit]

    next_cursor = (
        encode_customer_cursor(customers[-1])
        if has_more else None
    )

    return CustomerPage(
        items=[
            CustomerOut.model_validate(customer)
            for customer in customers
        ],
        next_cursor=next_cursor,
    )

    # Update an existing customer in the current organization.
@router.patch("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: uuid.UUID,
    body: CustomerUpdate,
    member: Member = Depends(require_permission("customer.write")),
    db: Session = Depends(get_db),
):
    org_id = member.organization_id

    # Find the customer within the current organization.
    customer = db.scalar(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == org_id,
        ).with_for_update()
    )

    if customer is None:
        raise AppError(404, "NOT_FOUND", "Not found")

    # Update only the fields provided in the request.
    changes = body.model_dump(exclude_unset=True)

    # Ignore fields whose values have not changed.
    changes = {
        field: value
        for field, value in changes.items()
        if getattr(customer, field) != value
    }

    if not changes:
        return customer

    # Validate lengths according to the database model.
    for field, max_length in (
        ("primary_email", 254),
        ("primary_phone", 32),
        ("company_name", 160),
    ):
        value = changes.get(field)

        if value is not None and len(value) > max_length:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                f"{field} must not exceed {max_length} characters",
            )

    # Check whether another customer uses the new email.
    if changes.get("primary_email") is not None:
        existing_email = db.scalar(
            select(Customer.id).where(
                Customer.organization_id == org_id,
                Customer.id != customer_id,
                func.lower(Customer.primary_email)
                == changes["primary_email"].lower(),
            )
        )

        if existing_email is not None:
            raise AppError(
                409,
                "CONFLICT",
                "Customer email already exists",
            )

    # Check whether another customer uses the new phone.
    if changes.get("primary_phone") is not None:
        existing_phone = db.scalar(
            select(Customer.id).where(
                Customer.organization_id == org_id,
                Customer.id != customer_id,
                Customer.primary_phone == changes["primary_phone"],
            )
        )

        if existing_phone is not None:
            raise AppError(
                409,
                "CONFLICT",
                "Customer phone number already exists",
            )

    # Validate the assigned owner through business-service.
    if changes.get("owner_user_id") is not None:
        owner = business_client.get_member_access(
            org_id,
            changes["owner_user_id"],
        )

        if owner is None:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                "Owner must be an active workspace member",
            )

    # Apply the provided changes.
    for field, value in changes.items():
        setattr(customer, field, value)

    # Record the profile update in the customer timeline.
    journey_service.append(
        db,
        organization_id=org_id,
        customer_id=customer.id,
        event_type="profile_updated",
        summary="Customer profile updated",
        actor_type="user",
        actor_id=member.user_id,
        channel_code=customer.preferred_channel,
    )

    # Save the customer and timeline event together.
    db.commit()
    db.refresh(customer)

    return customer

# Add a communication identity to an existing customer.
@router.post(
    "/{customer_id}/contacts",
    response_model=CustomerContactOut,
    status_code=201,
)
def create_customer_contact(
    customer_id: uuid.UUID,
    body: CustomerContactIn,
    member: Member = Depends(require_permission("customer.write")),
    db: Session = Depends(get_db),
):
    org_id = member.organization_id

    customer = db.scalar(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == org_id,
        )
    )

    if customer is None:
        raise AppError(404, "NOT_FOUND", "Not found")

    contact = CustomerContact(
        organization_id=org_id,
        customer_id=customer_id,
        channel_code=body.channel,
        external_identity=body.external_identity,
        is_verified=body.is_verified,
    )

    db.add(contact)

    try:
        db.commit()

    except IntegrityError as error:
        db.rollback()

        # PostgreSQL unique constraint violation.
        if getattr(error.orig, "sqlstate", None) != "23505":
            raise

        existing = db.scalar(
            select(CustomerContact).where(
                CustomerContact.organization_id == org_id,
                CustomerContact.channel_code == body.channel,
                CustomerContact.external_identity
                == body.external_identity,
            )
        )

        if existing is None:
            raise

        if existing.customer_id != customer_id:
            raise AppError(
                409,
                "CONFLICT",
                "Contact identity belongs to another customer",
            )

        # Do not create another copy of the same identity.
        return existing

    db.refresh(contact)

    return contact


# Return the communication identities of a customer.
@router.get(
    "/{customer_id}/contacts",
    response_model=CustomerContactPage,
)
def list_customer_contacts(
    customer_id: uuid.UUID,
    member: Member = Depends(require_permission("customer.read")),
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = None,
):
    org_id = member.organization_id

    customer = db.scalar(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.organization_id == org_id,
        )
    )

    if customer is None:
        raise AppError(404, "NOT_FOUND", "Not found")

    statement = select(CustomerContact).where(
        CustomerContact.organization_id == org_id,
        CustomerContact.customer_id == customer_id,
    )

    if cursor is not None:
        created_at, contact_id = decode_customer_cursor(cursor)

        statement = statement.where(
            tuple_(
                CustomerContact.created_at,
                CustomerContact.id,
            ) < tuple_(created_at, contact_id)
        )

    statement = statement.order_by(
        CustomerContact.created_at.desc(),
        CustomerContact.id.desc(),
    ).limit(limit + 1)

    contacts = list(db.scalars(statement))

    has_more = len(contacts) > limit
    contacts = contacts[:limit]

    return CustomerContactPage(
        items=[
            CustomerContactOut.model_validate(contact)
            for contact in contacts
        ],
        next_cursor=(
            encode_customer_cursor(contacts[-1])
            if has_more else None
        ),
    )