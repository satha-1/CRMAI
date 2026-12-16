"""CRM-38: each error code in docs/architecture/ERROR-HANDLING.md, at a permission boundary, with the documented body."""
import uuid

import pytest

from app.api.v1.endpoints import widget
from tests.conftest import headers, insert_conversation, member
from tests.test_widget import key_headers, org, start  # noqa: F401  (org is a fixture)


def expect(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["message"] and "request_id" in error


@pytest.fixture
def chats():
    from app.db.session import engine

    org_id, other = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as connection:
        return org_id, insert_conversation(connection, org_id), insert_conversation(connection, other)


def test_400_validation_error(client, chats):
    org_id, mine, _ = chats
    _, me = member(org_id)
    expect(client.post("/api/v1/messages", headers=me, json={"conversation_id": str(mine), "content": ""}),
           400, "VALIDATION_ERROR")


def test_401_without_or_with_an_expired_token(client, chats):
    org_id, _, _ = chats
    expect(client.get("/api/v1/conversations"), 401, "AUTH_INVALID")
    user_id, _ = member(org_id)
    expect(client.get("/api/v1/conversations", headers=headers(user_id, org_id, exp=0)), 401, "AUTH_EXPIRED")


def test_403_for_a_missing_permission_or_another_company(client, chats):
    org_id, mine, _ = chats
    _, admin = member(org_id, "admin")
    expect(client.get("/api/v1/conversations", headers=admin), 403, "FORBIDDEN")
    _, executive = member(org_id, "marketing_executive")
    expect(client.post("/api/v1/messages", headers=executive, json={"conversation_id": str(mine), "content": "Hi"}),
           403, "FORBIDDEN")
    expect(client.get("/api/v1/conversations", headers=headers(uuid.uuid4(), org_id)), 403, "FORBIDDEN")


def test_404_for_unknown_ids_and_other_companies_conversations(client, chats):
    org_id, _, theirs = chats
    _, me = member(org_id)
    expect(client.get(f"/api/v1/conversations/{uuid.uuid4()}", headers=me), 404, "NOT_FOUND")
    expect(client.get(f"/api/v1/conversations/{theirs}", headers=me), 404, "NOT_FOUND")


def test_409_when_taking_over_a_closed_conversation(client):
    from app.db.session import engine

    org_id = uuid.uuid4()
    with engine.begin() as connection:
        closed = insert_conversation(connection, org_id, status="closed")
    _, manager = member(org_id)
    expect(client.post(f"/api/v1/conversations/{closed}/takeover", headers=manager), 409, "CONFLICT")


def test_429_when_a_visitor_starts_too_many_chats(client, org):  # noqa: F811
    for _ in range(widget.SESSIONS_PER_IP_PER_HOUR):
        assert start(client).status_code == 201
    expect(client.post("/api/v1/widget/session", headers=key_headers(), json={}), 429, "RATE_LIMITED")
