"""WhatsApp Cloud API (Meta): checks webhook signatures, reads incoming messages, sends replies (ADR-006)."""
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass

from app.channels.base import CanonicalMessage
from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

# Meta error code for a free-form message sent more than 24 hours after the customer's last message.
OUTSIDE_24H_WINDOW = 131047


@dataclass
class Sender:
    wa_id: str  # the customer's WhatsApp number, digits only
    name: str | None  # their WhatsApp profile name


class WhatsAppAdapter:
    code = "whatsapp"

    def validate_webhook(self, headers: dict, body: bytes) -> None:
        """Meta signs every webhook with the app secret. Checked on the raw bytes, before anything is parsed."""
        secret = get_settings().meta_app_secret
        signature = headers.get("x-hub-signature-256", "")
        expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(signature, expected):
            raise AppError(401, "AUTH_INVALID", "Invalid webhook signature")

    def normalize_inbound(self, payload: dict) -> CanonicalMessage:
        """One message object from a webhook's value.messages."""
        kind = payload.get("type")
        if kind == "text":
            message_type, content = "text", payload["text"]["body"]
        elif kind == "image":
            message_type, content = "image", payload["image"].get("caption") or "[Image]"
        elif kind in ("audio", "voice"):
            message_type, content = "audio", "[Voice message]"
        else:
            # Stickers, locations, documents and so on are kept as a note so staff know something arrived.
            message_type, content = "text", f"[{kind or 'unknown'} message, not shown here]"
        return CanonicalMessage(
            channel=self.code,
            external_identity=payload["from"],
            external_message_id=payload["id"],
            message_type=message_type,
            content=content,
        )


def incoming(payload: dict) -> Iterator[tuple[dict, Sender]]:
    """Every customer message in a webhook for our number. Delivery receipts (statuses) are skipped."""
    number_id = get_settings().whatsapp_phone_number_id
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if change.get("field") != "messages" or value.get("metadata", {}).get("phone_number_id") != number_id:
                continue
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for message in value.get("messages", []):
                yield message, Sender(message["from"], names.get(message["from"]))


def send_text(to: str, body: str) -> str:
    """Sends a free-form text and returns Meta's message id (wamid). Raises AppError the inbox can show."""
    settings = get_settings()
    request = urllib.request.Request(
        f"{settings.graph_api_url}/{settings.whatsapp_phone_number_id}/messages",
        json.dumps({"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": body}}).encode(),
        {"Authorization": f"Bearer {settings.whatsapp_access_token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)["messages"][0]["id"]
    except urllib.error.HTTPError as e:
        try:
            error = json.load(e).get("error", {})
        except ValueError:
            error = {}
        logger.error("WhatsApp send failed: %s %s", e.code, error.get("code"))
        if error.get("code") == OUTSIDE_24H_WINDOW:
            raise AppError(
                409, "WHATSAPP_WINDOW_CLOSED",
                "More than 24 hours since the customer's last message. WhatsApp now only allows approved templates.",
            ) from None
        if error.get("code") == 190:
            raise AppError(502, "UPSTREAM_FAILED", "The WhatsApp access token has expired. Generate a new one.") from None
        raise AppError(502, "UPSTREAM_FAILED", "WhatsApp did not accept the message. Try again in a moment.") from None
    except (urllib.error.URLError, TimeoutError):
        logger.exception("Could not reach the WhatsApp Cloud API")
        raise AppError(502, "UPSTREAM_FAILED", "Could not reach WhatsApp. Try again in a moment.") from None
