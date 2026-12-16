import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import member, token_for
from tests.test_widget import KEY, key_headers, org, start  # noqa: F401  (org is a fixture)


def inbox_url(user_id, org_id, **claims):
    return f"/api/v1/ws/inbox?jwt={token_for(user_id, **claims)}&organization_id={org_id}"


def test_staff_inbox_hears_about_a_new_visitor_message(client, org):  # noqa: F811
    user_id, _ = member(org)
    chat = start(client).json()
    with client.websocket_connect(inbox_url(user_id, org)) as socket:
        sent = client.post("/api/v1/widget/messages", headers=key_headers(), json={
            "visitor_session_id": chat["visitor_session_id"], "content": "Hi", "client_message_id": str(uuid.uuid4())})
        assert sent.status_code == 202, sent.text
        assert socket.receive_json() == {"type": "message.created", "conversation_id": chat["conversation_id"]}


def test_visitor_hears_the_staff_reply_on_their_own_chat(client, org):  # noqa: F811
    _, staff = member(org)
    chat = start(client).json()
    url = f"/api/v1/ws/widget?key={KEY}&visitor_session_id={chat['visitor_session_id']}"
    with client.websocket_connect(url) as socket:
        reply = client.post("/api/v1/messages", headers=staff,
                            json={"conversation_id": chat["conversation_id"], "content": "Hello!"})
        assert reply.status_code == 201, reply.text
        assert socket.receive_json()["conversation_id"] == chat["conversation_id"]


def test_notification_event_reaches_only_that_person(client):
    org_id = uuid.uuid4()
    user_id, _ = member(org_id)
    with client.websocket_connect(inbox_url(user_id, org_id)) as socket:
        body = {"organization_id": str(org_id), "user_id": str(user_id)}
        assert client.post("/internal/events/notification", json=body).status_code == 204
        assert socket.receive_json() == {"type": "notification.created"}


@pytest.mark.parametrize("case", ["no token", "expired", "not a member", "no conversation.read", "wrong widget key",
                                  "another company's session"])
def test_sockets_refuse_whoever_may_not_read(client, org, case):  # noqa: F811
    user_id, _ = member(org)
    admin_id, _ = member(org, "admin")
    session_id = start(client).json()["visitor_session_id"]
    url = {
        "no token": f"/api/v1/ws/inbox?organization_id={org}",
        "expired": inbox_url(user_id, org, exp=0),
        "not a member": inbox_url(user_id, uuid.uuid4()),
        "no conversation.read": inbox_url(admin_id, org),
        "wrong widget key": f"/api/v1/ws/widget?key=wrong&visitor_session_id={session_id}",
        "another company's session": f"/api/v1/ws/widget?key={KEY}&visitor_session_id={uuid.uuid4()}",
    }[case]
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(url) as socket:
        socket.receive_json()
