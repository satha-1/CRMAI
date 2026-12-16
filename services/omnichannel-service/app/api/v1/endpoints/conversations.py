import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import Member, get_db, require_permission
from app.core.errors import AppError
from app.schemas.conversations import ConversationOut, ConversationPage, MessageOut, MessagePage, StaffReplyIn
from app.services import conversation_service

router = APIRouter(tags=["conversations"])

STATUSES = {"open", "pending_human", "assigned", "resolved", "closed"}


@router.get("/conversations", response_model=ConversationPage)
def list_conversations(
    status_filter: str | None = Query(default=None, alias="status"),
    channel: str | None = None,
    customer_id: uuid.UUID | None = None,
    assigned: Literal["any", "me", "none"] = "any",
    member: Member = Depends(require_permission("conversation.read")),
    db: Session = Depends(get_db),
):
    statuses = status_filter.split(",") if status_filter else None
    if statuses and not set(statuses) <= STATUSES:
        raise AppError(400, "VALIDATION_ERROR", "Unknown conversation status")
    items = conversation_service.list_conversations(db, member, statuses, channel, customer_id, assigned)
    return ConversationPage(items=items)


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(
    conversation_id: uuid.UUID,
    member: Member = Depends(require_permission("conversation.read")),
    db: Session = Depends(get_db),
):
    return conversation_service.view(db, member, conversation_service.get_conversation(db, member, conversation_id))


@router.post("/conversations/{conversation_id}/takeover", response_model=ConversationOut)
def takeover(
    conversation_id: uuid.UUID,
    member: Member = Depends(require_permission("conversation.takeover")),
    db: Session = Depends(get_db),
):
    return conversation_service.takeover(db, member, conversation_id)


@router.post("/conversations/{conversation_id}/release", response_model=ConversationOut)
def release(
    conversation_id: uuid.UUID,
    member: Member = Depends(require_permission("conversation.read")),
    db: Session = Depends(get_db),
):
    return conversation_service.release(db, member, conversation_id)


@router.get("/conversations/{conversation_id}/messages", response_model=MessagePage)
def list_messages(
    conversation_id: uuid.UUID,
    member: Member = Depends(require_permission("conversation.read")),
    db: Session = Depends(get_db),
):
    conversation = conversation_service.get_conversation(db, member, conversation_id)
    return MessagePage(items=conversation_service.messages(db, conversation))


@router.post("/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def staff_reply(
    body: StaffReplyIn,
    member: Member = Depends(require_permission("conversation.reply")),
    db: Session = Depends(get_db),
):
    return conversation_service.send_staff_reply(db, member, body.conversation_id, body.content)
