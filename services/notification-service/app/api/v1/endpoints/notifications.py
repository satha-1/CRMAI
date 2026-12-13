import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, require_permission
from app.core.errors import AppError
from app.models import Notification
from app.schemas.notifications import NotificationOut, NotificationPage

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _own(member: Member):
    return select(Notification).where(
        Notification.organization_id == member.organization_id, Notification.user_id == member.user_id
    )


@router.get("", response_model=NotificationPage)
def list_notifications(
    unread: bool | None = None,
    member: Member = Depends(require_permission("notification.read")),
    db: Session = Depends(get_db),
):
    query = _own(member)
    if unread is not None:
        query = query.where(Notification.is_read == (not unread))
    # shortcut: the newest 100; add the cursor when someone needs older ones.
    rows = db.scalars(query.order_by(Notification.created_at.desc()).limit(100))
    return NotificationPage(items=[NotificationOut.model_validate(r, from_attributes=True) for r in rows])


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(
    notification_id: uuid.UUID,
    member: Member = Depends(require_permission("notification.read")),
    db: Session = Depends(get_db),
):
    notification = db.scalar(_own(member).where(Notification.id == notification_id))
    # Someone else's notification looks the same as one that does not exist.
    if notification is None:
        raise AppError(404, "NOT_FOUND", "Notification not found")
    notification.is_read = True
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
