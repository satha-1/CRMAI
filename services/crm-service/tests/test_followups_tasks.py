import uuid
from datetime import UTC, datetime, timedelta

from app.db.session import engine
from tests.conftest import PERMISSIONS, insert_customer, member

PERMISSIONS["marketing_manager"] |= {"task.read", "task.write"}


def soon(days=2):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def setup():
    org_id = uuid.uuid4()
    with engine.begin() as connection:
        customer_id = insert_customer(connection, org_id)
    return org_id, customer_id, member(org_id)


def make_followup(client, auth, customer_id, **changes):
    body = {"customer_id": str(customer_id), "scheduled_at": soon(), "channel": "whatsapp", "reason": "Call back about the quote"}
    return client.post("/api/v1/followups", headers=auth, json={**body, **changes})


def test_create_followup_and_timeline(client):
    _, customer_id, auth = setup()
    response = make_followup(client, auth, customer_id)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "scheduled" and data["channel"] == "whatsapp"
    events = client.get(f"/api/v1/customers/{customer_id}/timeline", headers=auth).json()["items"]
    assert any(e["event_type"] == "follow_up_scheduled" for e in events)


def test_followup_time_rules(client):
    _, customer_id, auth = setup()
    past = make_followup(client, auth, customer_id, scheduled_at=soon(-1))
    far = make_followup(client, auth, customer_id, scheduled_at=soon(45))
    assert past.status_code == 400 and past.json()["error"]["code"] == "FOLLOWUP_REJECTED"
    assert far.status_code == 400 and far.json()["error"]["code"] == "FOLLOWUP_REJECTED"


def test_followup_customer_of_another_company(client):
    _, customer_id, _ = setup()
    _, _, other = setup()
    response = make_followup(client, other, customer_id)
    assert response.status_code == 400 and response.json()["error"]["code"] == "FOLLOWUP_REJECTED"


def test_list_filters_and_paging(client):
    _, customer_id, auth = setup()
    for _ in range(3):
        make_followup(client, auth, customer_id)
    page = client.get("/api/v1/followups?limit=2&assignee=me", headers=auth).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    rest = client.get(f"/api/v1/followups?limit=2&cursor={page['next_cursor']}", headers=auth).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None
    assert client.get("/api/v1/followups?status=completed", headers=auth).json()["items"] == []


def test_complete_then_cancel_conflicts(client):
    _, customer_id, auth = setup()
    fid = make_followup(client, auth, customer_id).json()["id"]
    done = client.post(f"/api/v1/followups/{fid}/complete", headers=auth, json={"notes": "Spoke to them"})
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["completed_at"]
    again = client.post(f"/api/v1/followups/{fid}/cancel", headers=auth)
    assert again.status_code == 409
    events = client.get(f"/api/v1/customers/{customer_id}/timeline", headers=auth).json()["items"]
    assert any(e["event_type"] == "follow_up_completed" for e in events)


def test_cancel_and_other_company_404(client):
    _, customer_id, auth = setup()
    fid = make_followup(client, auth, customer_id).json()["id"]
    _, _, other = setup()
    assert client.post(f"/api/v1/followups/{fid}/cancel", headers=other).status_code == 404
    assert client.post(f"/api/v1/followups/{fid}/cancel", headers=auth).json()["status"] == "cancelled"


def test_task_create_list_patch(client):
    _, customer_id, auth = setup()
    created = client.post("/api/v1/tasks", headers=auth, json={"title": "Send brochure", "priority": "urgent", "customer_id": str(customer_id)})
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "open" and task["priority"] == "urgent"
    assert client.get("/api/v1/tasks?status=open", headers=auth).json()["items"][0]["id"] == task["id"]
    patched = client.patch(f"/api/v1/tasks/{task['id']}", headers=auth, json={"status": "done"})
    assert patched.status_code == 200 and patched.json()["status"] == "done"
    assert client.patch(f"/api/v1/tasks/{task['id']}", headers=auth, json={"title": "x"}).status_code == 400


def test_task_validation_and_permission(client):
    _, _, auth = setup()
    assert client.post("/api/v1/tasks", headers=auth, json={"title": "ab"}).status_code == 400
    org_id = uuid.uuid4()
    assert client.post("/api/v1/tasks", headers=member(org_id, "sales_executive"), json={"title": "Valid title"}).status_code == 403
