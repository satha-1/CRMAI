"""CRM-38: each error code in docs/architecture/ERROR-HANDLING.md, at a permission boundary, with the documented body."""
import uuid

import pytest
from sqlalchemy import text

from tests.conftest import MEMBERS, headers, insert_customer, member


def expect(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["message"] and "request_id" in error


@pytest.fixture
def world():
    from app.db.session import engine

    org, other_org = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as connection:
        mine, theirs = insert_customer(connection, org), insert_customer(connection, other_org)
        lead = uuid.uuid4()
        connection.execute(text(
            "INSERT INTO leads (id, organization_id, customer_id, title, source_channel_code, status, interest_summary, "
            "created_actor_type, created_at, updated_at) VALUES (:id, :org, :c, 'Lead', 'website', 'new', 'x', 'staff', "
            "now(), now())"), {"id": lead, "org": org, "c": mine})
    return {"org": org, "mine": mine, "theirs": theirs, "lead": lead}


def test_400_validation_error(client, world):
    expect(client.post("/api/v1/leads", headers=member(world["org"]), json={"title": ""}), 400, "VALIDATION_ERROR")
    expect(client.get("/api/v1/tasks?cursor=not-a-cursor", headers=member(world["org"])), 400, "VALIDATION_ERROR")


def test_401_without_or_with_an_expired_token(client, world):
    expect(client.get("/api/v1/customers"), 401, "AUTH_INVALID")
    user = uuid.uuid4()
    MEMBERS[(world["org"], user)] = "marketing_manager"
    expect(client.get("/api/v1/customers", headers=headers(user, world["org"], exp=0)), 401, "AUTH_EXPIRED")


def test_403_for_a_missing_permission_or_another_company(client, world):
    expect(client.get("/api/v1/customers", headers=member(world["org"], "admin")), 403, "FORBIDDEN")
    expect(client.post("/api/v1/leads/assign", headers=member(world["org"], "marketing_executive"), json={
        "team": "marketing", "user_id": str(uuid.uuid4()), "lead_ids": [str(world["lead"])]}), 403, "FORBIDDEN")
    expect(client.get("/api/v1/customers", headers=headers(uuid.uuid4(), world["org"])), 403, "FORBIDDEN")


def test_404_for_unknown_ids_and_other_companies_data(client, world):
    me = member(world["org"])
    expect(client.get(f"/api/v1/customers/{uuid.uuid4()}", headers=me), 404, "NOT_FOUND")
    expect(client.get(f"/api/v1/customers/{world['theirs']}", headers=me), 404, "NOT_FOUND")


def test_409_for_a_second_open_lead_on_the_same_product(client, world, monkeypatch):
    from app.api.v1.endpoints import leads

    monkeypatch.setattr(leads, "get_enabled_channels", lambda member: {"website"})  # business-service's settings
    me = member(world["org"])
    body = {"customer_id": str(world["mine"]), "title": "Premium plan", "product_name": "Premium",
            "interest_summary": "Asked about Premium", "source_channel": "website"}
    assert client.post("/api/v1/leads", headers=me, json=body).status_code == 201
    expect(client.post("/api/v1/leads", headers=me, json=body), 409, "CONFLICT")
