import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, require_permission
from app.core.errors import AppError
from app.models import Customer, Task
from app.schemas.tasks import TaskIn, TaskOut, TaskPage, TaskStatus, TaskUpdate
from app.services import business_client, notification_client

router = APIRouter(prefix="/tasks", tags=["tasks"])


def check_assignee(member: Member, user_id: uuid.UUID | None) -> None:
    if user_id is not None and user_id != member.user_id:
        if business_client.get_member_access(member.organization_id, user_id) is None:
            raise AppError(400, "VALIDATION_FAILED", "The assignee is not in this workspace")


def tell_assignee(member: Member, task: Task) -> None:
    # Nobody needs to hear about a task they gave themselves.
    if task.assigned_user_id and task.assigned_user_id != member.user_id:
        notification_client.notify(
            member.organization_id, task.assigned_user_id, "task_assigned", f"New task: {task.title}", "task", task.id
        )


@router.post("", response_model=TaskOut, status_code=201)
def create_task(
    body: TaskIn,
    member: Member = Depends(require_permission("task.write")),
    db: Session = Depends(get_db),
):
    if body.customer_id is not None:
        customer = db.get(Customer, body.customer_id)
        if customer is None or customer.organization_id != member.organization_id:
            raise AppError(400, "VALIDATION_FAILED", "Customer not found")
    check_assignee(member, body.assigned_user_id)
    task = Task(
        organization_id=member.organization_id,
        customer_id=body.customer_id,
        assigned_user_id=body.assigned_user_id,
        title=body.title,
        description=body.description or "",
        priority=body.priority,
        status="open",
        due_at=body.due_at,
        created_actor_type="user",
        created_actor_id=member.user_id,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    tell_assignee(member, task)
    return task


@router.get("", response_model=TaskPage)
def list_tasks(
    status: TaskStatus | None = None,
    assignee: Literal["me"] | uuid.UUID | None = None,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = None,
    member: Member = Depends(require_permission("task.read")),
    db: Session = Depends(get_db),
):
    query = select(Task).where(Task.organization_id == member.organization_id)
    if status is not None:
        query = query.where(Task.status == status)
    if assignee is not None:
        query = query.where(Task.assigned_user_id == (member.user_id if assignee == "me" else assignee))
    try:
        offset = int(cursor) if cursor else 0
    except ValueError:
        raise AppError(400, "VALIDATION_FAILED", "Invalid cursor") from None
    # shortcut: offset cursor, same as follow-ups.
    rows = list(db.scalars(query.order_by(Task.created_at.desc(), Task.id).offset(offset).limit(limit + 1)))
    more = len(rows) > limit
    return TaskPage(items=rows[:limit], next_cursor=str(offset + limit) if more else None)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: uuid.UUID,
    body: TaskUpdate,
    member: Member = Depends(require_permission("task.write")),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if task is None or task.organization_id != member.organization_id:
        raise AppError(404, "NOT_FOUND", "Not found")
    changes = body.model_dump(exclude_unset=True)
    check_assignee(member, changes.get("assigned_user_id"))
    previous = task.assigned_user_id
    for field, value in changes.items():
        setattr(task, field, value)
    db.commit()
    db.refresh(task)
    if task.assigned_user_id != previous:
        tell_assignee(member, task)
    return task
