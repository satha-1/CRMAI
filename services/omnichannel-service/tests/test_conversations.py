import urllib.error
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.session import engine
from app.services import directory
from tests.conftest import SENT, STAFF, insert_conversation, insert_message, member


@pytest.fixture
def org():
    return uuid.uuid4()


def error_code(response):
    return response.json()["error"]["code"]


def row(query, **params):
    with engine.connect() as connection:
        return connection.execute(text(query), params).first()


def test_health_checks_the_database(client):
    assert client.get("/health").json() == {"status": "ok", "service": "omnichannel"}


def test_migrations_create_the_tables():
    with engine.connect() as connection:
        tables = set(connection.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")))
    assert {"conversations", "messages", "escalations"} <= tables


def test_inbox_is_newest_first_with_names_and_preview(client, org):
    manager, headers = member(org)
    with engine.begin() as connection:
        older = insert_conversation(connection, org, "Kamal Silva")
        insert_message(connection, older, "Hello", minutes_ago=30)
        newer = insert_conversation(connection, org, "Nimal Perera", status="assigned", assigned=manager)
        insert_message(connection, newer, "First question", minutes_ago=10)
        insert_message(connection, newer, "Is Premium available?", minutes_ago=5)
    response = client.get("/api/v1/conversations", headers=headers)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [c["id"] for c in items] == [str(newer), str(older)]
    first = items[0]
    assert first["customer_name"] == "Nimal Perera"
    assert first["last_message_preview"] == "Is Premium available?"
    assert first["assigned_user_name"] == STAFF[manager]
    assert first["channel"] == "website"
    assert response.json()["next_cursor"] is None


def test_inbox_filters(client, org):
    manager, headers = member(org)
    with engine.begin() as connection:
        mine = insert_conversation(connection, org, status="assigned", assigned=manager)
        waiting = insert_conversation(connection, org, status="pending_human")
        insert_conversation(connection, org, status="resolved")
    ids = lambda q: {c["id"] for c in client.get(f"/api/v1/conversations{q}", headers=headers).json()["items"]}  # noqa: E731
    assert ids("?status=open,pending_human,assigned") == {str(mine), str(waiting)}
    assert ids("?assigned=me") == {str(mine)}
    assert str(waiting) in ids("?assigned=none")
    customer = row("SELECT customer_id FROM conversations WHERE id = :c", c=waiting)[0]
    assert ids(f"?customer_id={customer}") == {str(waiting)}
    assert client.get("/api/v1/conversations?status=bogus", headers=headers).status_code == 400


def test_executives_see_unassigned_and_their_own_only(client, org):
    executive, headers = member(org, "marketing_executive")
    other, _ = member(org, "marketing_executive")
    with engine.begin() as connection:
        open_one = insert_conversation(connection, org)
        theirs = insert_conversation(connection, org, status="assigned", assigned=executive)
        someone_elses = insert_conversation(connection, org, status="assigned", assigned=other)
    ids = {c["id"] for c in client.get("/api/v1/conversations", headers=headers).json()["items"]}
    assert ids == {str(open_one), str(theirs)}
    assert client.get(f"/api/v1/conversations/{someone_elses}", headers=headers).status_code == 404


def test_another_companys_conversation_is_hidden(client, org):
    with engine.begin() as connection:
        theirs = insert_conversation(connection, uuid.uuid4())
    _, headers = member(org)
    assert client.get("/api/v1/conversations", headers=headers).json()["items"] == []
    assert client.get(f"/api/v1/conversations/{theirs}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/conversations/{theirs}/messages", headers=headers).status_code == 404
    reply = client.post("/api/v1/messages", json={"conversation_id": str(theirs), "content": "hi"}, headers=headers)
    assert reply.status_code == 404


def test_messages_are_oldest_first_with_sender_names(client, org):
    manager, headers = member(org, name="Demo Marketing Manager")
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
        insert_message(connection, conversation, "Hi, is Premium available?", minutes_ago=10)
        insert_message(connection, conversation, "Yes, it is.", sender_type="staff", sender=manager, minutes_ago=5)
    items = client.get(f"/api/v1/conversations/{conversation}/messages", headers=headers).json()["items"]
    assert [m["content"] for m in items] == ["Hi, is Premium available?", "Yes, it is."]
    assert items[1]["sender_name"] == "Demo Marketing Manager"
    assert items[1]["direction"] == "outbound"


def test_staff_reply_is_saved_and_takes_the_conversation(client, org):
    manager, headers = member(org)
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
        insert_message(connection, conversation, "Hello?", minutes_ago=5)
    response = client.post(
        "/api/v1/messages", json={"conversation_id": str(conversation), "content": "  Hi! How can I help?  "}, headers=headers
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["content"] == "Hi! How can I help?"
    assert (body["direction"], body["sender_type"], body["sender_user_id"]) == ("outbound", "staff", str(manager))
    saved = row("SELECT assigned_user_id, last_message_at FROM conversations WHERE id = :c", c=conversation)
    assert saved[0] == manager
    inbox = client.get("/api/v1/conversations", headers=headers).json()["items"][0]
    assert inbox["last_message_preview"] == "Hi! How can I help?"
    assert inbox["last_message_at"].startswith(body["created_at"][:19])


def test_reply_keeps_an_existing_assignee(client, org):
    owner, _ = member(org)
    helper, headers = member(org)
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org, status="assigned", assigned=owner)
    client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "On it"}, headers=headers)
    assert row("SELECT assigned_user_id FROM conversations WHERE id = :c", c=conversation)[0] == owner


def test_reply_to_a_conversation_locked_by_someone_else_is_refused(client, org):
    holder, holder_headers = member(org, name="Sathsara")
    _, headers = member(org)
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org, status="assigned", assigned=holder, locked=holder)
    response = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Hi"}, headers=headers)
    assert response.status_code == 409
    assert error_code(response) == "CONVERSATION_LOCKED"
    assert "Sathsara" in response.json()["error"]["message"]
    assert row("SELECT count(*) FROM messages")[0] == 0
    ok = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Hi"}, headers=holder_headers)
    assert ok.status_code == 201


@pytest.mark.parametrize("content", ["", "   ", "x" * 4001])
def test_reply_needs_1_to_4000_characters(client, org, content):
    _, headers = member(org)
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
    response = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": content}, headers=headers)
    assert response.status_code == 400
    assert error_code(response) == "VALIDATION_ERROR"


def test_roles_without_permission_are_refused(client, org):
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
    _, sales_manager = member(org, "sales_manager")
    _, admin = member(org, "admin")
    reply = client.post("/api/v1/messages", json={"conversation_id": str(conversation), "content": "Hi"}, headers=sales_manager)
    assert reply.status_code == 403
    assert client.get("/api/v1/conversations", headers=admin).status_code == 403
    assert client.get("/api/v1/conversations").status_code == 401


def test_inbox_still_loads_when_names_cannot_be_looked_up(client, org, monkeypatch):
    _, headers = member(org)
    with engine.begin() as connection:
        insert_conversation(connection, org)

    def refuse(*args, **kwargs):
        raise urllib.error.URLError("connection refused")

    # Use the real name lookups, with crm-service and auth-service unreachable.
    monkeypatch.undo()
    from app.services import business_client

    access = {"role": "marketing_manager", "permissions": ["conversation.read"]}
    monkeypatch.setattr(business_client, "get_member_access", lambda org_id, user_id: access)
    monkeypatch.setattr(directory.urllib.request, "urlopen", refuse)
    response = client.get("/api/v1/conversations", headers=headers)
    assert response.status_code == 200
    assert response.json()["items"][0]["customer_name"] is None


def test_one_active_conversation_per_customer_and_channel(org):
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
        customer = connection.scalar(text("SELECT customer_id FROM conversations WHERE id = :c"), {"c": conversation})
    duplicate = text(
        "INSERT INTO conversations (id, organization_id, customer_id, channel_code, created_at, updated_at) "
        "VALUES (gen_random_uuid(), :org, :customer, 'website', now(), now())"
    )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(duplicate, {"org": org, "customer": customer})


def test_same_provider_message_is_stored_once(org):
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
    insert = text(
        "INSERT INTO messages (id, organization_id, conversation_id, channel_code, direction, sender_type, "
        "external_message_id, content, created_at) VALUES (gen_random_uuid(), :org, :c, 'website', 'inbound', "
        "'customer', 'evt-1', 'hi', now())"
    )
    with engine.begin() as connection:
        connection.execute(insert, {"org": org, "c": conversation})
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(insert, {"org": org, "c": conversation})


def test_takeover_locks_the_conversation_and_release_frees_it(client, org):
    first, first_headers = member(org)
    _, executive = member(org, "marketing_executive")
    _, second_headers = member(org)
    with engine.begin() as connection:
        conversation = insert_conversation(connection, org)
    url = f"/api/v1/conversations/{conversation}"
    assert client.post(url + "/takeover", headers=executive).status_code == 403
    taken = client.post(url + "/takeover", headers=first_headers).json()
    assert (taken["locked_by_user_id"], taken["assigned_user_id"]) == (str(first), str(first))
    assert (taken["ai_enabled"], taken["status"]) == (False, "assigned")
    released = client.post(url + "/release", headers=first_headers).json()
    assert (released["locked_by_user_id"], released["ai_enabled"], released["status"]) == (None, True, "open")
    # A marketing manager is also a supervisor, so can move another person's lock.
    client.post(url + "/takeover", headers=first_headers)
    assert SENT == []
    assert client.post(url + "/takeover", headers=second_headers).status_code == 200
    # The person who lost the lock is told.
    assert [(n[1], n[2]) for n in SENT] == [(first, "conversation_assigned")]


def test_takeover_and_release_respect_the_lock_and_the_company(client, org):
    holder, _ = member(org)
    _, sales = member(org, "sales_manager")
    _, outsider = member(uuid.uuid4())
    with engine.begin() as connection:
        locked = insert_conversation(connection, org, status="assigned", assigned=holder, locked=holder)
        closed = insert_conversation(connection, org, "Amina Shah", status="closed")
    assert client.post(f"/api/v1/conversations/{locked}/release", headers=sales).status_code == 403
    assert client.post(f"/api/v1/conversations/{locked}/takeover", headers=outsider).status_code == 404
    _, manager = member(org)
    assert client.post(f"/api/v1/conversations/{closed}/takeover", headers=manager).status_code == 409
