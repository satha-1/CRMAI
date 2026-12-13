import uuid

import pytest

from app.api.v1.endpoints import widget
from app.services import business_client, directory
from tests.conftest import member

KEY = "wk_test"
visitors = []  # identities sent to crm-service


@pytest.fixture
def org(monkeypatch):
    org_id = uuid.uuid4()
    monkeypatch.setattr(business_client, "resolve_widget_key", lambda key: org_id if key == KEY else None)
    visitors.clear()

    def create_visitor(organization_id, external_identity):
        visitors.append(external_identity)
        return uuid.uuid4()

    monkeypatch.setattr(directory, "create_visitor", create_visitor)
    widget._session_hits.clear()
    return org_id


def key_headers(key=KEY):
    return {"X-Widget-Key": key}


def start(client):
    return client.post("/api/v1/widget/session", headers=key_headers(), json={})


def test_widget_key_is_required(client, org):
    assert client.post("/api/v1/widget/session", json={}).status_code == 401
    assert client.post("/api/v1/widget/session", headers=key_headers("wrong"), json={}).status_code == 401


def test_session_creates_a_website_conversation(client, org):
    response = start(client)
    assert response.status_code == 201, response.text
    data = response.json()
    assert set(data) == {"visitor_session_id", "conversation_id", "customer_id"}
    assert visitors == [data["visitor_session_id"]]
    _, staff = member(org)
    inbox = client.get("/api/v1/conversations", headers=staff).json()["items"]
    assert [c["id"] for c in inbox] == [data["conversation_id"]] and inbox[0]["channel"] == "website"


def test_message_roundtrip_with_staff_reply(client, org):
    session = start(client).json()
    sid = session["visitor_session_id"]
    sent = client.post("/api/v1/widget/messages", headers=key_headers(), json={"visitor_session_id": sid, "content": " Hello "})
    assert sent.status_code == 202 and "message_id" in sent.json()
    _, staff = member(org)
    reply = client.post("/api/v1/messages", headers=staff, json={"conversation_id": session["conversation_id"], "content": "Hi there"})
    assert reply.status_code == 201, reply.text
    items = client.get(f"/api/v1/widget/messages?visitor_session_id={sid}", headers=key_headers()).json()["items"]
    assert [(m["direction"], m["content"]) for m in items] == [("inbound", "Hello"), ("outbound", "Hi there")]
    # Visitors never see staff ids or names.
    assert all(set(m) == {"id", "direction", "sender_type", "content", "created_at"} for m in items)


def test_message_validation(client, org):
    sid = start(client).json()["visitor_session_id"]
    for content in ("", "   ", "x" * 2001):
        response = client.post("/api/v1/widget/messages", headers=key_headers(), json={"visitor_session_id": sid, "content": content})
        assert response.status_code in (400, 422)


def test_unknown_session_is_404(client, org):
    missing = str(uuid.uuid4())
    assert client.post("/api/v1/widget/messages", headers=key_headers(), json={"visitor_session_id": missing, "content": "hi"}).status_code == 404
    assert client.get(f"/api/v1/widget/messages?visitor_session_id={missing}", headers=key_headers()).status_code == 404


def test_session_of_another_company_is_404(client, org, monkeypatch):
    sid = start(client).json()["visitor_session_id"]
    other = uuid.uuid4()
    monkeypatch.setattr(business_client, "resolve_widget_key", lambda key: other)
    assert client.get(f"/api/v1/widget/messages?visitor_session_id={sid}", headers=key_headers()).status_code == 404


def test_rate_limits(client, org, monkeypatch):
    sid = start(client).json()["visitor_session_id"]
    codes = [
        client.post("/api/v1/widget/messages", headers=key_headers(), json={"visitor_session_id": sid, "content": "hi"}).status_code
        for _ in range(widget.MESSAGES_PER_SESSION_PER_10_MIN + 1)
    ]
    assert codes[:-1] == [202] * widget.MESSAGES_PER_SESSION_PER_10_MIN and codes[-1] == 429
    monkeypatch.setattr(widget, "SESSIONS_PER_IP_PER_HOUR", 2)
    widget._session_hits.clear()
    assert [start(client).status_code for _ in range(3)] == [201, 201, 429]


def test_fake_forwarded_addresses_do_not_dodge_the_session_limit(client, org, monkeypatch):
    monkeypatch.setattr(widget, "SESSIONS_PER_IP_PER_HOUR", 2)
    codes = [
        client.post("/api/v1/widget/session", headers={**key_headers(), "X-Forwarded-For": f"10.0.0.{i}, 203.0.113.9"}, json={}).status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]


def test_a_retried_message_is_saved_once(client, org, monkeypatch):
    first, second = start(client).json(), start(client).json()
    client_id = str(uuid.uuid4())

    def send(session, **extra):
        body = {"visitor_session_id": session["visitor_session_id"], "content": "hi", **extra}
        response = client.post("/api/v1/widget/messages", headers=key_headers(), json=body)
        assert response.status_code == 202, response.text
        return response.json()["message_id"]

    def saved(session):
        url = f"/api/v1/widget/messages?visitor_session_id={session['visitor_session_id']}"
        return len(client.get(url, headers=key_headers()).json()["items"])

    assert send(first, client_message_id=client_id) == send(first, client_message_id=client_id)
    assert saved(first) == 1
    # Another visitor using the same id, and messages without an id, are all kept.
    send(second, client_message_id=client_id)
    send(first)
    send(first)
    assert (saved(first), saved(second)) == (3, 1)
    # A retry still gets its answer when the visitor has reached the limit.
    monkeypatch.setattr(widget, "MESSAGES_PER_SESSION_PER_10_MIN", 1)
    send(first, client_message_id=client_id)
