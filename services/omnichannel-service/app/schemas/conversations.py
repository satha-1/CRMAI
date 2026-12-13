import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

ConversationStatus = Literal["open", "pending_human", "assigned", "resolved", "closed"]


class ConversationOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    channel: str
    status: str
    assigned_user_id: uuid.UUID | None
    assigned_user_name: str | None
    ai_enabled: bool
    locked_by_user_id: uuid.UUID | None
    locked_by_name: str | None
    subject: str | None
    last_message_at: datetime
    customer_name: str | None
    last_message_preview: str


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    next_cursor: None = None


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    direction: str
    sender_type: str
    sender_user_id: uuid.UUID | None
    sender_name: str | None
    message_type: str
    content: str
    created_at: datetime


class MessagePage(BaseModel):
    items: list[MessageOut]
    next_cursor: None = None


class StaffReplyIn(BaseModel):
    conversation_id: uuid.UUID
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
