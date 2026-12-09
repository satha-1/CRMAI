import json
import logging
import urllib.error
import urllib.request
import uuid

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


def get_member_access(organization_id: uuid.UUID, user_id: uuid.UUID) -> dict | None:
    """The person's role and permissions in one workspace, or None if they are not an active member."""
    url = f"{get_settings().business_service_url}/internal/organizations/{organization_id}/members/{user_id}"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        logger.error("business-service returned %s for a member check", e.code)
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not reach business-service")
    raise AppError(502, "UPSTREAM_FAILED", "Could not check your permissions. Try again in a moment")
