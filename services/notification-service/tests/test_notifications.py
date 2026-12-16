import uuid

from tests.conftest import PUSHED, member


def notify(client, org_id, user_id, title="New task"):
    body = {
        "organization_id": str(org_id), "user_id": str(user_id), "type": "task_assigned", "title": title,
        "entity_type": "task", "entity_id": str(uuid.uuid4()),
    }
    response = client.post("/internal/notifications", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_each_person_sees_only_their_own_and_can_mark_them_read(client):
    org_id = uuid.uuid4()
    me, mine = member(org_id)
    other, theirs = member(org_id)
    first = notify(client, org_id, me, "First")
    notify(client, org_id, me, "Second")
    notify(client, org_id, other)
    assert [n["title"] for n in client.get("/api/v1/notifications", headers=mine).json()["items"]] == ["Second", "First"]
    assert client.post(f"/api/v1/notifications/{first}/read", headers=theirs).status_code == 404
    assert client.post(f"/api/v1/notifications/{first}/read", headers=mine).status_code == 204
    unread = client.get("/api/v1/notifications?unread=true", headers=mine).json()["items"]
    assert [n["title"] for n in unread] == ["Second"]


def test_signing_in_is_required_and_bad_types_are_refused(client):
    assert client.get("/api/v1/notifications").status_code == 401
    body = {
        "organization_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4()), "type": "nonsense", "title": "x",
        "entity_type": "task", "entity_id": str(uuid.uuid4()),
    }
    assert client.post("/internal/notifications", json=body).status_code == 400


def test_a_saved_notification_is_pushed_to_the_persons_console(client):
    org_id, user_id = uuid.uuid4(), uuid.uuid4()
    notify(client, org_id, user_id)
    assert PUSHED == [(org_id, user_id)]
