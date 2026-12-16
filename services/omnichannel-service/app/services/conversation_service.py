import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.api.deps import Member
from app.channels import whatsapp
from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Conversation, Escalation, Message
from app.schemas.conversations import ConversationOut, MessageOut
from app.services import directory, live, notification_client


def _scoped(query: Select, member: Member) -> Select:
    query = query.where(Conversation.organization_id == member.organization_id)
    # Executives see conversations nobody has taken and their own, as in the mock API.
    if member.role.endswith("_executive"):
        query = query.where(
            or_(Conversation.assigned_user_id.is_(None), Conversation.assigned_user_id == member.user_id)
        )
    return query


def _views(db: Session, member: Member, conversations: list[Conversation]) -> list[ConversationOut]:
    ids = [c.id for c in conversations]
    previews = {}
    if ids:
        latest = (
            select(Message.conversation_id, Message.content)
            .where(Message.conversation_id.in_(ids))
            .ext(distinct_on(Message.conversation_id))
            .order_by(Message.conversation_id, Message.created_at.desc(), Message.seq.desc())
        )
        previews = {row.conversation_id: row.content for row in db.execute(latest)}
    customers = directory.customer_names(member.organization_id, {c.customer_id for c in conversations})
    staff = directory.user_names({c.assigned_user_id for c in conversations} | {c.locked_by_user_id for c in conversations})
    return [
        ConversationOut(
            id=c.id,
            organization_id=c.organization_id,
            customer_id=c.customer_id,
            channel=c.channel_code,
            status=c.status,
            assigned_user_id=c.assigned_user_id,
            assigned_user_name=staff.get(c.assigned_user_id),
            ai_enabled=c.ai_enabled,
            locked_by_user_id=c.locked_by_user_id,
            locked_by_name=staff.get(c.locked_by_user_id),
            subject=c.subject,
            last_message_at=c.last_message_at or c.created_at,
            customer_name=customers.get(c.customer_id),
            last_message_preview=previews.get(c.id, ""),
        )
        for c in conversations
    ]


def list_conversations(
    db: Session,
    member: Member,
    statuses: list[str] | None,
    channel: str | None,
    customer_id: uuid.UUID | None,
    assigned: str,
) -> list[ConversationOut]:
    query = _scoped(select(Conversation), member)
    if statuses:
        query = query.where(Conversation.status.in_(statuses))
    if channel:
        query = query.where(Conversation.channel_code == channel)
    if customer_id:
        query = query.where(Conversation.customer_id == customer_id)
    if assigned == "me":
        query = query.where(Conversation.assigned_user_id == member.user_id)
    elif assigned == "none":
        query = query.where(Conversation.assigned_user_id.is_(None))
    # shortcut: returns every match; add the cursor from the API spec when an inbox gets long.
    query = query.order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.created_at.desc())
    return _views(db, member, list(db.scalars(query)))


def get_conversation(db: Session, member: Member, conversation_id: uuid.UUID, for_update: bool = False) -> Conversation:
    query = _scoped(select(Conversation).where(Conversation.id == conversation_id), member)
    conversation = db.scalar(query.with_for_update() if for_update else query)
    # Another company's or another executive's conversation looks the same as one that does not exist.
    if conversation is None:
        raise AppError(404, "NOT_FOUND", "Not found")
    return conversation


def view(db: Session, member: Member, conversation: Conversation) -> ConversationOut:
    return _views(db, member, [conversation])[0]


def _message_views(messages: list[Message]) -> list[MessageOut]:
    names = directory.user_names({m.sender_user_id for m in messages})
    return [
        MessageOut(
            id=m.id,
            conversation_id=m.conversation_id,
            direction=m.direction,
            sender_type=m.sender_type,
            sender_user_id=m.sender_user_id,
            sender_name=names.get(m.sender_user_id),
            message_type=m.message_type,
            content=m.content,
            created_at=m.created_at,
        )
        for m in messages
    ]


def messages(db: Session, conversation: Conversation) -> list[MessageOut]:
    query = (
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at, Message.seq)
    )
    # shortcut: returns the whole thread; page it when conversations get long.
    return _message_views(list(db.scalars(query)))


def send_staff_reply(db: Session, member: Member, conversation_id: uuid.UUID, content: str) -> MessageOut:
    # Row lock, so a reply and a takeover by someone else cannot pass each other.
    conversation = get_conversation(db, member, conversation_id, for_update=True)
    if conversation.locked_by_user_id and conversation.locked_by_user_id != member.user_id:
        name = directory.user_names({conversation.locked_by_user_id}).get(conversation.locked_by_user_id, "Someone else")
        raise AppError(409, "CONVERSATION_LOCKED", f"{name} is handling this conversation")
    # Sent before it is saved: a message WhatsApp refused must not look delivered in the inbox.
    external_id = _deliver(db, conversation, content)
    if conversation.assigned_user_id is None:
        conversation.assigned_user_id = member.user_id
    message = Message(
        organization_id=member.organization_id,
        conversation_id=conversation.id,
        channel_code=conversation.channel_code,
        direction="outbound",
        sender_type="staff",
        sender_user_id=member.user_id,
        external_message_id=external_id,
        message_type="text",
        content=content,
    )
    db.add(message)
    db.flush()
    conversation.last_message_at = message.created_at
    db.commit()
    live.message_created(member.organization_id, conversation.id)
    return _message_views([message])[0]


WHATSAPP_WINDOW = timedelta(hours=24)


def _deliver(db: Session, conversation: Conversation, content: str) -> str | None:
    """Sends a staff reply on the conversation's channel. Returns the channel's message id, if it has one."""
    if conversation.channel_code == "website":
        return None  # the website widget reads new outbound messages by polling (CRM-48)
    if conversation.channel_code != "whatsapp" or not get_settings().whatsapp_connected or not conversation.external_identity:
        raise AppError(409, "CHANNEL_NOT_CONNECTED", f"Replies on {conversation.channel_code} are not connected yet")
    last_inbound = db.scalar(
        select(func.max(Message.created_at)).where(
            Message.conversation_id == conversation.id, Message.direction == "inbound"
        )
    )
    # Checked here too, so staff get a clear answer without a round trip to Meta.
    if last_inbound is None or datetime.now(UTC) - last_inbound > WHATSAPP_WINDOW:
        raise AppError(
            409, "WHATSAPP_WINDOW_CLOSED",
            "More than 24 hours since the customer's last message. WhatsApp now only allows approved templates.",
        )
    return whatsapp.send_text(conversation.external_identity, content)


def _active_escalation(db: Session, conversation_id: uuid.UUID) -> Escalation | None:
    return db.scalar(
        select(Escalation).where(
            Escalation.conversation_id == conversation_id, Escalation.status.in_(("open", "assigned", "in_progress"))
        )
    )


def takeover(db: Session, member: Member, conversation_id: uuid.UUID) -> ConversationOut:
    """A person takes the conversation: it is locked to them and the AI is switched off."""
    conversation = get_conversation(db, member, conversation_id, for_update=True)
    holder = conversation.locked_by_user_id
    # A supervisor may move the lock from someone else.
    if holder and holder != member.user_id and "escalation.assign" not in member.permissions:
        name = directory.user_names({holder}).get(holder, "someone else")
        raise AppError(409, "CONFLICT", f"Locked by {name}")
    if conversation.status in ("resolved", "closed"):
        raise AppError(409, "CONFLICT", "This conversation is closed")
    conversation.locked_by_user_id = member.user_id
    conversation.assigned_user_id = member.user_id
    conversation.ai_enabled = False
    conversation.status = "assigned"
    escalation = _active_escalation(db, conversation.id)
    if escalation:
        escalation.status = "in_progress"
        escalation.assigned_user_id = member.user_id
    db.commit()
    if holder and holder != member.user_id:
        notification_client.notify(
            member.organization_id, holder, "conversation_assigned", "A supervisor took over your conversation",
            "conversation", conversation.id,
        )
    return view(db, member, conversation)


def release(db: Session, member: Member, conversation_id: uuid.UUID) -> ConversationOut:
    conversation = get_conversation(db, member, conversation_id, for_update=True)
    if conversation.locked_by_user_id != member.user_id and "escalation.assign" not in member.permissions:
        raise AppError(403, "FORBIDDEN", "Only the lock holder or a supervisor can release")
    conversation.locked_by_user_id = None
    conversation.ai_enabled = True
    # A closed conversation stays closed, and one with an open escalation keeps waiting for a person.
    if conversation.status == "assigned" and not _active_escalation(db, conversation.id):
        conversation.status = "open"
    db.commit()
    return view(db, member, conversation)
