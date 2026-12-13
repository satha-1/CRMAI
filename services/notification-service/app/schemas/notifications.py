import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# docs/features/NOTIFICATIONS.md, "Events".
NotificationType = Literal[
    "new_lead", "followup_due", "high_priority_customer", "ai_escalation",
    "conversation_assigned", "task_assigned", "sla_warning",
]
EntityType = Literal["lead", "follow_up", "escalation", "conversation", "task"]


class NotificationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: uuid.UUID
    user_id: uuid.UUID
    type: NotificationType
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=1000)
    entity_type: EntityType
    entity_id: uuid.UUID


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    body: str
    entity_type: str
    entity_id: uuid.UUID
    is_read: bool
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    next_cursor: None = None
