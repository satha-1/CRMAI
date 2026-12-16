"""Tells notification-service. A notification is a convenience: if it fails, the action that caused it still stands."""
import json
import logging
import urllib.error
import urllib.request
import uuid

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def notify(
    organization_id: uuid.UUID, user_id: uuid.UUID, type: str, title: str, entity_type: str, entity_id: uuid.UUID
) -> None:
    body = {
        "organization_id": str(organization_id), "user_id": str(user_id), "type": type, "title": title[:200],
        "entity_type": entity_type, "entity_id": str(entity_id),
    }
    url = f"{get_settings().notification_service_url}/internal/notifications"
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        # shortcut: sent in the request, so a slow notification-service adds up to 2 seconds.
        with urllib.request.urlopen(request, timeout=2):
            pass
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not send a %s notification", type)
