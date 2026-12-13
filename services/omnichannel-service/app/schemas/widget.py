import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionOut(BaseModel):
    visitor_session_id: uuid.UUID
    conversation_id: uuid.UUID
    customer_id: uuid.UUID


class WidgetMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visitor_session_id: uuid.UUID
    client_message_id: uuid.UUID | None = None  # the same id on a retry saves the message once
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class WidgetMessageAccepted(BaseModel):
    message_id: uuid.UUID


class WidgetMessageOut(BaseModel):
    """What a visitor may see. No staff ids or names."""

    id: uuid.UUID
    direction: str
    sender_type: str
    content: str
    created_at: datetime


class WidgetMessagePage(BaseModel):
    items: list[WidgetMessageOut]
    next_cursor: None = None
