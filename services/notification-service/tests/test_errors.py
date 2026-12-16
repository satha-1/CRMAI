"""CRM-38: each error code notification-service can return, with the documented body."""
import uuid

from tests.conftest import headers, member
from tests.test_notifications import notify


def expect(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["message"] and "request_id" in error


def test_400_for_a_bad_notification(client):
    expect(client.post("/internal/notifications", json={"type": "nonsense"}), 400, "VALIDATION_ERROR")


def test_401_without_or_with_an_expired_token(client):
    org_id = uuid.uuid4()
    expect(client.get("/api/v1/notifications"), 401, "AUTH_INVALID")
    user_id, _ = member(org_id)
    expect(client.get("/api/v1/notifications", headers=headers(user_id, org_id, exp=0)), 401, "AUTH_EXPIRED")


def test_403_for_someone_outside_the_company(client):
    expect(client.get("/api/v1/notifications", headers=headers(uuid.uuid4(), uuid.uuid4())), 403, "FORBIDDEN")


def test_404_for_someone_elses_notification(client):
    org_id = uuid.uuid4()
    owner, _ = member(org_id)
    _, other = member(org_id)
    notification_id = notify(client, org_id, owner)
    expect(client.post(f"/api/v1/notifications/{notification_id}/read", headers=other), 404, "NOT_FOUND")
