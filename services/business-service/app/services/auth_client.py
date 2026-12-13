import json
import logging
import urllib.error
import urllib.request
import uuid

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)
UPSTREAM_FAILED = AppError(502, "UPSTREAM_FAILED", "Could not reach the account service. Try again in a moment")


def _call(method: str, path: str, body: dict | None = None):
    """Calls auth-service's internal API. Only that service handles passwords and accounts (ADR-012)."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"{get_settings().auth_service_url}{path}", data, {"Content-Type": "application/json"}, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response) if response.status != 204 else None
    except urllib.error.HTTPError as e:
        if e.code == 400:
            raise AppError(400, "VALIDATION_ERROR", json.load(e)["error"]["message"]) from None
        logger.error("auth-service returned %s for %s %s", e.code, method, path)
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not reach auth-service")
    raise UPSTREAM_FAILED


def find_or_create_account(email: str, full_name: str, password: str | None) -> tuple[uuid.UUID, bool]:
    """Returns the account id, and whether this call created it."""
    body = _call("POST", "/internal/accounts", {"email": email, "full_name": full_name, "password": password})
    return uuid.UUID(body["id"]), body["created"]


def delete_account(user_id: uuid.UUID) -> None:
    """Compensation: removes an account this service created but could not attach to a company."""
    try:
        _call("DELETE", f"/internal/accounts/{user_id}")
    except AppError:
        # The caller is already failing. Log it so someone can remove the account by hand.
        logger.error("Could not delete account %s after a failed staff add", user_id)


def lookup_users(ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Name, email and status for each account, keyed by id."""
    if not ids:
        return {}
    rows = _call("POST", "/internal/users/lookup", {"ids": [str(i) for i in ids]})
    return {uuid.UUID(row["id"]): row for row in rows}
