"""WhatsApp Cloud API: webhook payloads in Meta's own shape, so these run without a Meta account."""
import hashlib
import hmac
import json
import uuid

import pytest
from sqlalchemy import text

from app.channels import whatsapp
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import engine
from app.services import directory
from tests.conftest import insert_message, member

SECRET = "test-app-secret"
NUMBER_ID = "1541417872380045"
WA_ID = "94771234567"
SENDERS = {}  # wa_id -> (customer_id, name, phone), standing in for crm-service


@pytest.fixture
def org(monkeypatch):
    org_id = uuid.uuid4()
    settings = get_settings()
    for name, value in {
        "meta_app_secret": SECRET, "meta_verify_token": "verify-me", "whatsapp_access_token": "test-token",
        "whatsapp_phone_number_id": NUMBER_ID, "whatsapp_organization_id": org_id,
    }.items():
        monkeypatch.setattr(settings, name, value)
    SENDERS.clear()

    def create_visitor(organization_id, external_identity, channel="website", full_name=None, primary_phone=None):
        assert (organization_id, channel) == (org_id, "whatsapp")
        SENDERS.setdefault(external_identity, (uuid.uuid4(), full_name, primary_phone))
        return SENDERS[external_identity][0]

    monkeypatch.setattr(directory, "create_visitor", create_visitor)
    return org_id


def payload(text_body="Hi, is Premium available?", message_id="wamid.ABC1", number_id=NUMBER_ID, kind="text"):
    message = {"from": WA_ID, "id": message_id, "timestamp": "1765700000", "type": kind}
    message[kind] = {"body": text_body} if kind == "text" else {"id": "media-1"}
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA_ID", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "15556399454", "phone_number_id": number_id},
            "contacts": [{"profile": {"name": "Kasun"}, "wa_id": WA_ID}],
            "messages": [message],
        }}]}],
    }


def post(client, body, secret=SECRET):
    raw = json.dumps(body).encode()
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/api/v1/webhooks/meta", content=raw,
                       headers={"X-Hub-Signature-256": signature, "Content-Type": "application/json"})


def rows(query, **params):
    with engine.connect() as connection:
        return connection.execute(text(query), params).all()


def test_verification_handshake_returns_the_challenge(client, org):
    ok = client.get("/api/v1/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                                     "hub.challenge": "12345"})
    assert (ok.status_code, ok.text) == (200, "12345")
    bad = client.get("/api/v1/webhooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "wrong",
                                                      "hub.challenge": "12345"})
    assert bad.status_code == 403


def test_incoming_message_opens_a_conversation_with_the_sender(client, org):
    response = post(client, payload())
    assert response.status_code == 200, response.text
    assert response.json() == {"received": 1}
    conversation = rows("SELECT id, customer_id, channel_code, external_identity, status FROM conversations")
    assert len(conversation) == 1
    assert conversation[0][2:] == ("whatsapp", WA_ID, "open")
    assert SENDERS[WA_ID][1:] == ("Kasun", f"+{WA_ID}")
    message = rows("SELECT direction, sender_type, content, external_message_id FROM messages")
    assert message == [("inbound", "customer", "Hi, is Premium available?", "wamid.ABC1")]


def test_meta_retrying_the_same_message_stores_it_once(client, org):
    post(client, payload())
    again = post(client, payload())
    assert again.json() == {"received": 0}
    assert rows("SELECT count(*) FROM messages")[0][0] == 1


def test_the_next_message_joins_the_same_conversation(client, org):
    post(client, payload())
    post(client, payload("Also, can you call me?", message_id="wamid.ABC2"))
    assert rows("SELECT count(*) FROM conversations")[0][0] == 1
    assert rows("SELECT count(*) FROM messages")[0][0] == 2


def test_bad_or_missing_signature_stores_nothing(client, org):
    assert post(client, payload(), secret="someone-else").status_code == 401
    unsigned = client.post("/api/v1/webhooks/meta", content=json.dumps(payload()).encode())
    assert unsigned.status_code == 401
    assert rows("SELECT count(*) FROM messages")[0][0] == 0


def test_receipts_and_other_numbers_are_ignored(client, org):
    status_only = payload()
    value = status_only["entry"][0]["changes"][0]["value"]
    value.pop("messages")
    value["statuses"] = [{"id": "wamid.X", "status": "delivered"}]
    assert post(client, status_only).json() == {"received": 0}
    assert post(client, payload(number_id="999")).json() == {"received": 0}
    assert rows("SELECT count(*) FROM conversations")[0][0] == 0


def test_non_text_messages_are_kept_as_a_note(client, org):
    post(client, payload(kind="sticker"))
    assert rows("SELECT content FROM messages")[0][0] == "[sticker message, not shown here]"


def test_webhook_is_refused_when_whatsapp_is_not_connected(client, org, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_access_token", "")
    assert post(client, payload()).status_code == 503


def _whatsapp_conversation(client, org):
    post(client, payload())
    return rows("SELECT id FROM conversations")[0][0]


def test_staff_reply_is_sent_to_whatsapp_then_saved(client, org, monkeypatch):
    conversation = _whatsapp_conversation(client, org)
    sent = []
    monkeypatch.setattr(whatsapp, "send_text", lambda to, body: sent.append((to, body)) or "wamid.OUT1")
    _, staff = member(org)
    response = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Yes, it is!"},
                           headers=staff)
    assert response.status_code == 201, response.text
    assert sent == [(WA_ID, "Yes, it is!")]
    assert rows("SELECT external_message_id FROM messages WHERE direction = 'outbound'") == [("wamid.OUT1",)]


def test_reply_refused_by_whatsapp_is_not_saved(client, org, monkeypatch):
    conversation = _whatsapp_conversation(client, org)

    def refuse(to, body):
        raise AppError(502, "UPSTREAM_FAILED", "WhatsApp did not accept the message. Try again in a moment.")

    monkeypatch.setattr(whatsapp, "send_text", refuse)
    _, staff = member(org)
    response = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Hi"},
                           headers=staff)
    assert response.status_code == 502
    assert rows("SELECT count(*) FROM messages WHERE direction = 'outbound'")[0][0] == 0


def test_reply_after_24_hours_is_refused_before_calling_meta(client, org, monkeypatch):
    conversation = _whatsapp_conversation(client, org)
    with engine.begin() as connection:
        connection.execute(text("UPDATE messages SET created_at = now() - interval '25 hours'"))
    monkeypatch.setattr(whatsapp, "send_text", lambda to, body: pytest.fail("Meta must not be called"))
    _, staff = member(org)
    response = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Hi"},
                           headers=staff)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "WHATSAPP_WINDOW_CLOSED"


def test_meta_window_error_is_shown_as_window_closed(monkeypatch):
    import io
    import urllib.error

    def fail(*args, **kwargs):
        body = io.BytesIO(json.dumps({"error": {"code": 131047, "message": "Re-engagement message"}}).encode())
        raise urllib.error.HTTPError("https://graph.facebook.com", 400, "Bad Request", {}, body)

    monkeypatch.setattr(whatsapp.urllib.request, "urlopen", fail)
    with pytest.raises(AppError) as error:
        whatsapp.send_text(WA_ID, "Hi")
    assert error.value.code == "WHATSAPP_WINDOW_CLOSED"


def test_website_replies_still_need_no_channel_call(client, monkeypatch):
    org_id = uuid.uuid4()
    with engine.begin() as connection:
        from tests.conftest import insert_conversation

        conversation = insert_conversation(connection, org_id)
        insert_message(connection, conversation, "Hello")
    monkeypatch.setattr(whatsapp, "send_text", lambda to, body: pytest.fail("website must not call WhatsApp"))
    _, staff = member(org_id)
    response = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Hi"},
                           headers=staff)
    assert response.status_code == 201
