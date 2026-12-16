import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models import WidgetSession
from app.services import business_client, live

router = APIRouter(prefix="/ws", tags=["live"])
# Not routed by Kong, so only other containers reach it.
internal_router = APIRouter(prefix="/internal", tags=["internal"])


async def _hold(socket: WebSocket) -> None:
    """Keep the socket open until the client leaves. Clients send nothing that matters."""
    try:
        while True:
            await socket.receive_text()
    except WebSocketDisconnect:
        pass


@router.websocket("/inbox")
async def inbox(socket: WebSocket, jwt: str = "", organization_id: str = ""):
    # Browsers cannot set headers on a WebSocket, so the token comes as ?jwt= (Kong checks it there too).
    # shortcut: checked once when the socket opens; a socket outlives its 15-minute token until it drops.
    try:
        user_id = uuid.UUID(decode_access_token(jwt)["sub"])
        org = uuid.UUID(organization_id)
        access = await run_in_threadpool(business_client.get_member_access, org, user_id)
    except (AppError, ValueError, KeyError):
        access = None
    if access is None or "conversation.read" not in access["permissions"]:
        await socket.close(code=1008)
        return
    await socket.accept()
    with live.staff_socket(org, user_id, socket):
        await _hold(socket)


def _visitor_conversation(widget_key: str, session_id: uuid.UUID) -> uuid.UUID | None:
    organization_id = business_client.resolve_widget_key(widget_key) if widget_key else None
    with SessionLocal() as db:
        session = db.get(WidgetSession, session_id)
    if organization_id is None or session is None or session.organization_id != organization_id:
        return None
    return session.conversation_id


@router.websocket("/widget")
async def widget(socket: WebSocket, key: str = "", visitor_session_id: str = ""):
    """A visitor hears only about their own chat (the same check as GET /widget/messages)."""
    try:
        conversation_id = await run_in_threadpool(_visitor_conversation, key, uuid.UUID(visitor_session_id))
    except (AppError, ValueError):
        conversation_id = None
    if conversation_id is None:
        await socket.close(code=1008)
        return
    await socket.accept()
    with live.visitor_socket(conversation_id, socket):
        await _hold(socket)


class NotificationEvent(BaseModel):
    organization_id: uuid.UUID
    user_id: uuid.UUID


@internal_router.post("/events/notification", status_code=204)
def notification_created(body: NotificationEvent):
    """notification-service calls this after saving a notification, so the bell updates at once."""
    live.notification_created(body.organization_id, body.user_id)
