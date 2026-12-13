"""The shape every channel is turned into before the service stores it (ADR-006)."""
from typing import Protocol

from pydantic import BaseModel


class CanonicalMessage(BaseModel):
    channel: str
    external_identity: str
    external_message_id: str | None = None
    message_type: str = "text"
    content: str


class ChannelAdapter(Protocol):
    code: str

    def validate_webhook(self, headers: dict, body: bytes) -> None:
        """Raise on a bad signature. No-op for website chat."""

    def normalize_inbound(self, payload: dict) -> CanonicalMessage:
        """Map a provider payload into the canonical message."""
