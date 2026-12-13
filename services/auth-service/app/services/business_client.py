import json
import logging
import urllib.error
import urllib.request
import uuid

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


def _call(method: str, path: str, body: dict | None = None) -> dict:
    """Calls business-service's internal API, which owns companies, roles and permissions (ADR-012)."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{get_settings().business_service_url}{path}", data, {"Content-Type": "application/json"}, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        logger.error("business-service returned %s for %s %s", e.code, method, path)
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not reach business-service")
    raise AppError(502, "UPSTREAM_FAILED", "Could not reach the company service. Try again in a moment")


def get_access(user_id: uuid.UUID) -> dict:
    """The person's active companies, the role in their first one, and that role's permissions."""
    return _call("GET", f"/internal/users/{user_id}/access")


def create_workspace(user_id: uuid.UUID, company_name: str, industry: str) -> uuid.UUID:
    """Creates a company with this person as its admin."""
    body = {"user_id": str(user_id), "name": company_name, "industry": industry}
    return uuid.UUID(_call("POST", "/internal/workspaces", body)["id"])
