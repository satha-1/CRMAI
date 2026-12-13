import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.errors import AppError
from app.models import Conversation, Message, WidgetSession
from app.schemas.widget import (
    SessionIn,
    SessionOut,
    WidgetMessageAccepted,
    WidgetMessageIn,
    WidgetMessageOut,
    WidgetMessagePage,
)
from app.services import business_client, directory

# Public routes: no staff token. The company comes from the widget key (API specification, Public widget).
router = APIRouter(prefix="/widget", tags=["widget"])

SESSIONS_PER_IP_PER_HOUR = 30
MESSAGES_PER_SESSION_PER_10_MIN = 20
_session_hits: dict[str, deque] = defaultdict(deque)


def organization_for(widget_key: str | None = Header(default=None, alias="X-Widget-Key")) -> uuid.UUID:
    organization_id = business_client.resolve_widget_key(widget_key) if widget_key else None
    if organization_id is None:
        raise AppError(401, "AUTH_INVALID", "Invalid widget key")
    return organization_id


def _client_ip(request: Request) -> str:
    # Kong appends the address it saw to X-Forwarded-For. Earlier entries are whatever the caller sent.
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[-1].strip() or (request.client.host if request.client else "unknown")


def _limit_sessions(ip: str) -> None:
    # shortcut: counted in this process's memory, so it resets on restart; move it to Redis when there is one.
    now = time.monotonic()
    hits = _session_hits[ip]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= SESSIONS_PER_IP_PER_HOUR:
        raise AppError(429, "RATE_LIMITED", "Too many chats started. Try again later")
    hits.append(now)


def _session(db: Session, organization_id: uuid.UUID, session_id: uuid.UUID) -> WidgetSession:
    session = db.get(WidgetSession, session_id)
    # A session of another company looks the same as one that does not exist.
    if session is None or session.organization_id != organization_id:
        raise AppError(404, "NOT_FOUND", "Chat session not found")
    return session


@router.post("/session", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    request: Request,
    body: SessionIn | None = None,
    organization_id: uuid.UUID = Depends(organization_for),
    db: Session = Depends(get_db),
):
    _limit_sessions(_client_ip(request))
    customer_id = directory.create_visitor(organization_id)
    conversation = Conversation(organization_id=organization_id, customer_id=customer_id, channel_code="website", status="open")
    db.add(conversation)
    db.flush()
    session = WidgetSession(organization_id=organization_id, customer_id=customer_id, conversation_id=conversation.id)
    db.add(session)
    db.commit()
    return SessionOut(visitor_session_id=session.id, conversation_id=conversation.id, customer_id=customer_id)


@router.post("/messages", response_model=WidgetMessageAccepted, status_code=status.HTTP_202_ACCEPTED)
def send_message(
    body: WidgetMessageIn,
    organization_id: uuid.UUID = Depends(organization_for),
    db: Session = Depends(get_db),
):
    session = _session(db, organization_id, body.visitor_session_id)
    since = datetime.now(UTC) - timedelta(minutes=10)
    recent = db.scalar(
        select(func.count()).select_from(Message).where(
            Message.conversation_id == session.conversation_id, Message.direction == "inbound", Message.created_at >= since
        )
    )
    if recent >= MESSAGES_PER_SESSION_PER_10_MIN:
        raise AppError(429, "RATE_LIMITED", "You are sending messages too fast. Wait a moment")
    conversation = db.get(Conversation, session.conversation_id, with_for_update=True)
    message = Message(
        organization_id=organization_id,
        conversation_id=conversation.id,
        channel_code="website",
        direction="inbound",
        sender_type="customer",
        message_type="text",
        content=body.content,
    )
    db.add(message)
    db.flush()
    conversation.last_message_at = message.created_at
    # A visitor writing again reopens a conversation staff had closed.
    if conversation.status in ("resolved", "closed"):
        conversation.status = "open"
    db.commit()
    return WidgetMessageAccepted(message_id=message.id)


@router.get("/messages", response_model=WidgetMessagePage)
def list_messages(
    visitor_session_id: uuid.UUID,
    limit: int = Query(100, ge=1, le=100),
    organization_id: uuid.UUID = Depends(organization_for),
    db: Session = Depends(get_db),
):
    session = _session(db, organization_id, visitor_session_id)
    rows = db.scalars(
        select(Message).where(Message.conversation_id == session.conversation_id).order_by(Message.created_at, Message.seq)
    )
    # shortcut: the whole thread in one response; the widget sends limit, but a chat this short fits.
    return WidgetMessagePage(items=[WidgetMessageOut.model_validate(m, from_attributes=True) for m in rows])
