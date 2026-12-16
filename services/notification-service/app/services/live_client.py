import json
import logging
import urllib.error
import urllib.request
import uuid

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def notification_created(organization_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Asks omnichannel-service to push notification.created to this person's open console (CRM-49).

    Best effort: the notification is already saved and the bell polls, so a failure only delays it.
    """
    body = json.dumps({"organization_id": str(organization_id), "user_id": str(user_id)}).encode()
    url = f"{get_settings().omnichannel_service_url}/internal/events/notification"
    request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=2):
            pass
    except (urllib.error.URLError, TimeoutError):
        logger.warning("Could not push notification.created; the bell will pick it up on its next poll")
