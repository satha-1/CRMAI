"""How other services create notifications. There is no public way to (API specification)."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Notification
from app.schemas.notifications import NotificationIn
from app.services import live_client

# Kong has no route to /internal and this service publishes no port, so only other containers reach it.
router = APIRouter(prefix="/internal", tags=["internal"])


@router.post("/notifications", status_code=status.HTTP_201_CREATED)
def create_notification(body: NotificationIn, db: Session = Depends(get_db)):
    notification = Notification(**body.model_dump())
    db.add(notification)
    db.commit()
    live_client.notification_created(notification.organization_id, notification.user_id)
    return {"id": notification.id}
