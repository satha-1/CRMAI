import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

FollowUpStatus = Literal["scheduled", "completed", "cancelled", "missed"]
ChannelCode = Literal["website", "email", "whatsapp", "facebook", "instagram", "voice"]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class FollowUpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID
    lead_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    assigned_user_id: uuid.UUID | None = None
    scheduled_at: datetime
    channel: ChannelCode
    reason: Reason


class FollowUpComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: Notes | None = None


class FollowUpOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    lead_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    scheduled_at: datetime
    channel: ChannelCode = Field(validation_alias="channel_code")
    reason: str
    status: FollowUpStatus
    assigned_user_id: uuid.UUID | None
    created_actor_type: str
    completed_at: datetime | None
    notes: str


class FollowUpPage(BaseModel):
    items: list[FollowUpOut]
    next_cursor: str | None = None
