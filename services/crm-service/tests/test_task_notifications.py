import uuid

from tests.conftest import MEMBERS, SENT
from tests.test_followups_tasks import setup


def test_only_a_task_given_to_someone_else_sends_a_notification(client):
    org_id, _, headers = setup()
    manager = next(user for org, user in MEMBERS if org == org_id)
    other = uuid.uuid4()
    MEMBERS[(org_id, other)] = "sales_executive"

    client.post("/api/v1/tasks", headers=headers, json={"title": "Mine", "assigned_user_id": str(manager)})
    assert SENT == []
    task = client.post("/api/v1/tasks", headers=headers, json={"title": "Call Amina", "assigned_user_id": str(other)}).json()
    assert [(n[1], n[2], n[3]) for n in SENT] == [(other, "task_assigned", "New task: Call Amina")]
    # Editing something else does not tell them again.
    client.patch(f"/api/v1/tasks/{task['id']}", headers=headers, json={"priority": "high"})
    assert len(SENT) == 1
