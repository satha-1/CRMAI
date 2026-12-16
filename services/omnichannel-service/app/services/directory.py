import json
import logging
import urllib.error
import urllib.request
import uuid

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _post(url: str, body: dict) -> list:
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)


def _names(url: str, body: dict, field: str) -> dict[uuid.UUID, str]:
    # Names are a convenience: when the other service is down, the inbox still loads, without them.
    try:
        return {uuid.UUID(row["id"]): row[field] for row in _post(url, body)}
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        logger.exception("Name lookup failed: %s", url)
        return {}


def user_names(ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    url = f"{get_settings().auth_service_url}/internal/users/lookup"
    return _names(url, {"ids": [str(i) for i in ids]}, "full_name")


def customer_names(organization_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    url = f"{get_settings().crm_service_url}/internal/customers/lookup"
    body = {"organization_id": str(organization_id), "ids": [str(i) for i in ids]}
    return _names(url, body, "full_name")


def create_visitor(
    organization_id: uuid.UUID,
    external_identity: str,
    channel: str = "website",
    full_name: str | None = None,
    primary_phone: str | None = None,
) -> uuid.UUID:
    """Asks crm-service for the customer behind a channel identity, creating a provisional one if new. Unlike names, this must work."""
    from app.core.errors import AppError

    url = f"{get_settings().crm_service_url}/internal/customers/visitor"
    try:
        body = {"organization_id": str(organization_id), "external_identity": external_identity, "channel": channel}
        body |= {k: v for k, v in {"full_name": full_name, "primary_phone": primary_phone}.items() if v}
        return uuid.UUID(_post(url, body)["customer_id"])
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        logger.exception("Could not create a visitor customer")
        raise AppError(502, "UPSTREAM_FAILED", "Chat is unavailable. Try again in a moment") from None
