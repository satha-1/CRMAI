import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import uuid

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


def _message(error: urllib.error.HTTPError) -> str | None:
    try:
        return json.load(error)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return None


def get_member_access(organization_id: uuid.UUID, user_id: uuid.UUID) -> dict | None:
    """The person's role and permissions in one workspace, or None if they are not an active member."""
    url = f"{get_settings().business_service_url}/internal/organizations/{organization_id}/members/{user_id}"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        # Only business-service's own answer means "not a member"; any other 404 (an older image without
        # this route, a wrong URL) is a fault, not a refusal.
        if e.code == 404 and _message(e) == "Not a member of this workspace":
            return None
        logger.error("business-service returned %s for a member check", e.code)
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not reach business-service")
    raise AppError(502, "UPSTREAM_FAILED", "Could not check your permissions. Try again in a moment")


def resolve_widget_key(widget_key: str) -> uuid.UUID | None:
    """The company that owns this public widget key, or None if the key is unknown."""
    url = f"{get_settings().business_service_url}/internal/widget-keys/{urllib.parse.quote(widget_key, safe='')}"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return uuid.UUID(json.load(response)["organization_id"])
    except urllib.error.HTTPError as e:
        if e.code == 404 and _message(e) == "Unknown widget key":
            return None
        logger.error("business-service returned %s for a widget key", e.code)
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not reach business-service")
    raise AppError(502, "UPSTREAM_FAILED", "Chat is unavailable. Try again in a moment")
