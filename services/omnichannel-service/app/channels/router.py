"""Picks the adapter, drops repeats and stores inbound messages."""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.channels.base import CanonicalMessage, ChannelAdapter
from app.channels.website import WebsiteChatAdapter
from app.channels.whatsapp import WhatsAppAdapter
from app.models import Conversation, Message

ADAPTERS: dict[str, ChannelAdapter] = {a.code: a for a in (WebsiteChatAdapter(), WhatsAppAdapter())}


def normalize(channel: str, payload: dict, headers: dict | None = None, body: bytes = b"") -> CanonicalMessage:
    adapter = ADAPTERS[channel]
    adapter.validate_webhook(headers or {}, body)
    return adapter.normalize_inbound(payload)


def find_duplicate(db: Session, organization_id: uuid.UUID, message: CanonicalMessage) -> Message | None:
    """Call with the conversation row locked, so two copies arriving together are handled one at a time."""
    if message.external_message_id is None:
        return None
    return db.scalar(
        select(Message).where(
            Message.organization_id == organization_id,
            Message.channel_code == message.channel,
            Message.external_message_id == message.external_message_id,
        )
    )


def store_inbound(db: Session, conversation: Conversation, message: CanonicalMessage) -> Message:
    row = Message(
        organization_id=conversation.organization_id,
        conversation_id=conversation.id,
        channel_code=message.channel,
        external_message_id=message.external_message_id,
        direction="inbound",
        sender_type="customer",
        message_type=message.message_type,
        content=message.content,
    )
    db.add(row)
    db.flush()
    conversation.last_message_at = row.created_at
    # A customer writing again reopens a conversation staff had closed.
    if conversation.status in ("resolved", "closed"):
        conversation.status = "open"
    return row
