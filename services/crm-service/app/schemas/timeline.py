import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TimelineItem(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    event_type: str
    summary: str
    occurred_at: datetime
    channel: str | None = Field(validation_alias="channel_code")
    actor_type: str
    # shortcut: names live in auth-service; the timeline shows none until a lookup is worth the extra call.
    actor_name: str | None = None
    visibility: str
    lead_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    escalation_id: uuid.UUID | None


class TimelinePage(BaseModel):
    items: list[TimelineItem]
    next_cursor: None = None
