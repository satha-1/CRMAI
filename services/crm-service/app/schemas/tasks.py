import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

Priority = Literal["low", "medium", "high", "urgent"]
TaskStatus = Literal["open", "in_progress", "done", "cancelled"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=140)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description | None = None
    customer_id: uuid.UUID | None = None
    priority: Priority = "medium"
    due_at: datetime | None = None
    assigned_user_id: uuid.UUID | None = None


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TaskStatus | None = None
    assigned_user_id: uuid.UUID | None = None
    priority: Priority | None = None
    due_at: datetime | None = None

    @field_validator("status", "priority")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    title: str
    description: str
    priority: Priority
    status: TaskStatus
    customer_id: uuid.UUID | None
    assigned_user_id: uuid.UUID | None
    due_at: datetime | None
    created_actor_type: str


class TaskPage(BaseModel):
    items: list[TaskOut]
    next_cursor: str | None = None
