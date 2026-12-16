import uuid

import pytest
from sqlalchemy import text

from app.db.session import engine
from tests.conftest import insert_company, insert_membership, token_for

READ = {"customer.read", "lead.read", "followup.read", "conversation.read", "notification.read"}

# Written out by hand so a wrong migration fails here. Must match frontend/src/auth/permissions.ts.
TASKS = {"task.read", "task.write"}
EXPECTED_PERMISSIONS = {
    "admin": {"user.manage", "org.manage", "notification.read"},
    "marketing_manager": READ
    | TASKS
    | {
        "customer.write", "lead.write", "lead.delete", "lead.assign.marketing", "call.log", "followup.write",
        "conversation.reply", "conversation.takeover", "escalation.read", "escalation.assign", "knowledge.read",
        "knowledge.write", "knowledge.publish", "analytics.read", "team.performance", "audit.read",
    },
    "marketing_executive": READ | TASKS | {"customer.write", "lead.write", "call.log", "followup.write"},
    "sales_manager": READ
    | TASKS
    | {
        "lead.write", "lead.assign.sales", "visit.assign", "visit.manage", "analytics.read", "team.performance",
        "audit.read",
    },
    "sales_executive": READ | TASKS | {"lead.write", "visit.manage"},
}


def access(client, user_id):
    response = client.get(f"/internal/users/{user_id}/access")
    assert response.status_code == 200, response.text
    return response.json()


def test_database_has_every_role():
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM roles")) == len(EXPECTED_PERMISSIONS)


def test_only_admin_can_manage_users():
    assert [role for role, granted in EXPECTED_PERMISSIONS.items() if "user.manage" in granted] == ["admin"]


@pytest.mark.parametrize("role", EXPECTED_PERMISSIONS)
def test_each_role_gets_its_exact_permissions(client, role):
    user_id = uuid.uuid4()
    with engine.begin() as connection:
        insert_membership(connection, user_id, insert_company(connection), role)
    body = access(client, user_id)
    assert body["role"] == role
    assert set(body["permissions"]) == EXPECTED_PERMISSIONS[role]
    assert [m["role"] for m in body["memberships"]] == [role]


def test_first_company_sets_the_role_and_inactive_ones_are_hidden(client):
    user_id = uuid.uuid4()
    with engine.begin() as connection:
        first = insert_company(connection, "First")
        second = insert_company(connection, "Second")
        gone = insert_company(connection, "Gone")
        insert_membership(connection, user_id, first, "sales_manager")
        insert_membership(connection, user_id, second, "admin")
        insert_membership(connection, user_id, gone, "admin")
        connection.execute(text("UPDATE memberships SET is_active = false WHERE organization_id = :o"), {"o": gone})
    body = access(client, user_id)
    assert body["role"] == "sales_manager"
    assert [m["organization"]["name"] for m in body["memberships"]] == ["First", "Second"]
    assert {"code": "website", "is_enabled": True} in body["memberships"][0]["organization"]["channels"]


def test_person_with_no_company_has_no_access(client):
    assert access(client, uuid.uuid4()) == {"role": None, "permissions": [], "memberships": []}


def test_workspace_creation_makes_the_account_its_admin(client):
    user_id = uuid.uuid4()
    response = client.post("/internal/workspaces", json={"user_id": str(user_id), "name": "Blue Beach", "industry": "Retail"})
    assert response.status_code == 201, response.text
    organization_id = response.json()["id"]
    body = access(client, user_id)
    assert body["role"] == "admin"
    assert body["memberships"][0]["organization"]["id"] == organization_id
    headers = {"Authorization": f"Bearer {token_for(user_id)}", "X-Organization-Id": organization_id}
    assert client.get("/api/v1/organizations/current", headers=headers).json()["name"] == "Blue Beach"


def test_workspace_needs_a_name(client):
    response = client.post("/internal/workspaces", json={"user_id": str(uuid.uuid4()), "name": "x"})
    assert response.status_code == 400


def test_retried_workspace_creation_returns_the_same_company(client):
    """auth-service retries a call it saw time out, and that call may have succeeded anyway."""
    user_id = uuid.uuid4()
    body = {"user_id": str(user_id), "name": "Blue Beach", "industry": "Retail"}
    first = client.post("/internal/workspaces", json=body)
    second = client.post("/internal/workspaces", json=body)
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    assert len(access(client, user_id)["memberships"]) == 1
def test_member_access_is_scoped_to_one_workspace(client):
    user_id = uuid.uuid4()
    with engine.begin() as connection:
        sales = insert_company(connection, "Sales Co")
        other = insert_company(connection, "Other Co")
        insert_membership(connection, user_id, sales, "sales_manager")
        insert_membership(connection, user_id, other, "admin")
        connection.execute(text("UPDATE memberships SET is_active = false WHERE organization_id = :o"), {"o": other})
    body = client.get(f"/internal/organizations/{sales}/members/{user_id}").json()
    assert body["role"] == "sales_manager"
    assert set(body["permissions"]) == EXPECTED_PERMISSIONS["sales_manager"]
    assert client.get(f"/internal/organizations/{other}/members/{user_id}").status_code == 404
    assert client.get(f"/internal/organizations/{uuid.uuid4()}/members/{user_id}").status_code == 404
