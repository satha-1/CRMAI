"""Meta's webhook for WhatsApp (and later Messenger and Instagram). Public through Kong, no staff token:
Meta proves who it is with the X-Hub-Signature-256 signature on every message (docs/integrations/WHATSAPP-SETUP.md)."""
import hmac
import json
import logging

from fastapi import APIRouter, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.channels import router as channel_router
from app.channels.whatsapp import Sender, incoming
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import SessionLocal
from app.models import Conversation
from app.services import directory, live

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.get("/meta", response_class=PlainTextResponse)
def verify_subscription(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    """Meta calls this once when the webhook is registered, and expects the challenge back."""
    expected = get_settings().meta_verify_token
    if mode != "subscribe" or not expected or not hmac.compare_digest(token, expected):
        raise AppError(403, "FORBIDDEN", "Webhook verification failed")
    return challenge


@router.post("/meta")
async def receive(request: Request):
    # The signature covers the exact bytes Meta sent, so read them before anything parses the body.
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    stored = await run_in_threadpool(_handle, body, headers)
    return {"received": stored}


def _handle(body: bytes, headers: dict) -> int:
    settings = get_settings()
    if not settings.whatsapp_connected:
        raise AppError(503, "CHANNEL_NOT_CONNECTED", "WhatsApp is not connected")
    adapter = channel_router.ADAPTERS["whatsapp"]
    adapter.validate_webhook(headers, body)
    try:
        payload = json.loads(body)
    except ValueError:
        raise AppError(400, "VALIDATION_ERROR", "Body is not JSON") from None
    stored = 0
    for message, sender in incoming(payload):
        # Each message in its own transaction. If one fails, Meta gets an error and resends the whole webhook;
        # messages already saved are skipped as duplicates.
        with SessionLocal() as db:
            if _store(db, settings.whatsapp_organization_id, adapter.normalize_inbound(message), sender):
                stored += 1
    return stored


def _conversation(db: Session, organization_id, customer_id, wa_id: str) -> Conversation:
    """The customer's WhatsApp conversation, locked. One per customer and number; a closed one reopens."""
    query = (
        select(Conversation)
        .where(Conversation.organization_id == organization_id, Conversation.customer_id == customer_id,
               Conversation.channel_code == "whatsapp")
        .order_by(Conversation.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    conversation = db.scalar(query)
    if conversation is None:
        conversation = Conversation(
            organization_id=organization_id, customer_id=customer_id, channel_code="whatsapp", status="open",
            external_identity=wa_id,
        )
        db.add(conversation)
        try:
            db.flush()
        except IntegrityError:
            # Two webhooks for a new customer at once: the other one created it.
            db.rollback()
            conversation = db.scalar(query)
    return conversation


def _store(db: Session, organization_id, message, sender: Sender) -> bool:
    customer_id = directory.create_visitor(organization_id, sender.wa_id, "whatsapp", sender.name, f"+{sender.wa_id}")
    conversation = _conversation(db, organization_id, customer_id, sender.wa_id)
    if channel_router.find_duplicate(db, organization_id, message):
        db.rollback()
        return False
    channel_router.store_inbound(db, conversation, message)
    db.commit()
    live.message_created(organization_id, conversation.id)
    return True
