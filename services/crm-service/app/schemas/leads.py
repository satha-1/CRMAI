
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
)


LeadStatus = Literal[
    "new",
    "contacted",
    "qualified",
    "unqualified",
    "converted",
    "lost",
]

ChannelCode = Literal[
    "website",
    "email",
    "whatsapp",
    "facebook",
    "instagram",
    "voice",
]

LeadTitle = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=3,
        max_length=120,
    ),
]

ProductName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=120,
    ),
]

InterestSummary = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=1000,
    ),
]

EstimatedValue = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2),
]


# Validate new lead data.
class LeadIn(BaseModel):
    customer_id: uuid.UUID
    title: LeadTitle
    product_name: ProductName | None = None
    interest_summary: InterestSummary
    source_channel: ChannelCode
    estimated_value: EstimatedValue | None = None


# Validate partial lead updates.
class LeadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: LeadTitle | None = None
    product_name: ProductName | None = None
    interest_summary: InterestSummary | None = None
    status: LeadStatus | None = None
    estimated_value: EstimatedValue | None = None
    assigned_user_id: uuid.UUID | None = None

    @field_validator("title", "interest_summary", "status")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


# Lead response structure.
class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    conversation_id: uuid.UUID | None
    title: str
    product_name: str | None

    source_channel: ChannelCode = Field(
        validation_alias="source_channel_code"
    )

    status: LeadStatus
    interest_summary: str
    estimated_value: Decimal | None
    assigned_user_id: uuid.UUID | None
    created_actor_type: str
    created_at: datetime
    updated_at: datetime

    @field_serializer("estimated_value")
    def serialize_estimated_value(self, value):
        return float(value) if value is not None else None


# Pagination response.
class LeadPage(BaseModel):
    items: list[LeadOut]
    next_cursor: str | None = None


# Lead filtering parameters.
class LeadQuery(BaseModel):
    # One status or several, comma-separated: "new,contacted".
    status: str | None = None
    unassigned: Literal["marketing", "sales"] | None = None

    @field_validator("status")
    @classmethod
    def known_statuses(cls, value):
        if value is None:
            return None
        statuses = [part.strip() for part in value.split(",")]
        if not all(part in get_args(LeadStatus) for part in statuses):
            raise ValueError("Unknown lead status")
        return ",".join(statuses)
    assignee: Literal["me"] | uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = None


class LeadAssignIn(BaseModel):
    team: Literal["marketing", "sales"]
    user_id: uuid.UUID
    lead_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    call_by: datetime | None = None


class CallAssignIn(BaseModel):
    user_id: uuid.UUID
    lead_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    call_at: datetime
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
