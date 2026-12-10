
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)


# Common field types used by customer schemas
CustomerName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=160,
    ),
]

NonEmptyText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
    ),
]

Email = Annotated[
    EmailStr,
    AfterValidator(str.lower),
]


# Valid customer statuses
CustomerStatus = Literal[
    "provisional",
    "active",
    "inactive",
]


# Supported communication channels
ChannelCode = Literal[
    "website",
    "email",
    "whatsapp",
    "facebook",
    "instagram",
    "voice",
]


# Request schema for creating a customer

# Request schema for creating a customer
class CustomerIn(BaseModel):
    full_name: CustomerName
    primary_email: Email | None = None
    primary_phone: NonEmptyText | None = None
    company_name: NonEmptyText | None = None
    preferred_channel: ChannelCode | None = None
    status: CustomerStatus | None = None
    notes: str | None = None

    # Optional fields can be omitted but cannot be explicitly null
    @field_validator("status", "notes")
    @classmethod
    def reject_null_values(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")

        return value



# Request schema for updating a customer
class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: CustomerName | None = None
    primary_email: Email | None = None
    primary_phone: NonEmptyText | None = None
    company_name: NonEmptyText | None = None
    preferred_channel: ChannelCode | None = None
    notes: str | None = None
    status: CustomerStatus | None = None
    owner_user_id: uuid.UUID | None = None

    # These fields can be omitted but cannot be null
    @field_validator("full_name", "status", "notes")
    @classmethod
    def reject_null_values(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")

        return value


# Response schema for returning customer details
class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    full_name: str
    primary_email: str | None
    primary_phone: str | None
    company_name: str | None
    preferred_channel: ChannelCode | None
    status: CustomerStatus
    notes: str
    owner_user_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


# Response schema for customer list pagination
class CustomerPage(BaseModel):
    items: list[CustomerOut]
    next_cursor: str | None = None


# Query parameters for searching customers
class CustomerQuery(BaseModel):
    q: str | None = None
    status: CustomerStatus | None = None
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = None

# Validate a new customer contact identity.
class CustomerContactIn(BaseModel):
    channel: ChannelCode
    external_identity: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=320,
        ),
    ]
    is_verified: bool


# Response returned for a customer contact.
class CustomerContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel: ChannelCode = Field(
        validation_alias="channel_code"
    )
    external_identity: str
    is_verified: bool


# Paginated list of customer contacts.
class CustomerContactPage(BaseModel):
    items: list[CustomerContactOut]
    next_cursor: str | None = None