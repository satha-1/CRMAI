import urllib.error
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db
from app.db.session import SessionLocal, engine
from app.main import app
from app.services import business_client, journey_service
from tests.conftest import headers, insert_customer, member


@pytest.fixture
def org():
    return uuid.uuid4()


@pytest.fixture
def customer(org):
    with engine.begin() as connection:
        return insert_customer(connection, org)


def add_event(org, customer, event_type, summary, visibility="customer_safe", when=None):
    with SessionLocal() as db:
        event = journey_service.append(
            db, organization_id=org, customer_id=customer, event_type=event_type, summary=summary,
            actor_type="user", channel_code="website", visibility=visibility,
        )
        if when:
            event.occurred_at = when
        db.commit()


def timeline(client, customer, as_headers):
    return client.get(f"/api/v1/customers/{customer}/timeline", headers=as_headers)


def error_code(response):
    return response.json()["error"]["code"]


def test_health_checks_the_database(client):
    assert client.get("/health").json() == {"status": "ok", "service": "crm"}


def test_migrations_create_every_crm_table():
    with engine.connect() as connection:
        tables = set(connection.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")))
    assert {
        "customers", "customer_contacts", "leads", "follow_ups", "tasks", "customer_interactions", "call_logs",
        "site_visits",
    } <= tables


def test_timeline_is_oldest_first_in_the_frontend_shape(client, org, customer):
    now = datetime.now(UTC)
    add_event(org, customer, "lead_created", "Lead for Premium", when=now)
    add_event(org, customer, "first_contact", "First message on the website", when=now - timedelta(hours=1))
    response = timeline(client, customer, member(org))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["next_cursor"] is None
    assert [e["event_type"] for e in body["items"]] == ["first_contact", "lead_created"]
    first = body["items"][0]
    assert first["channel"] == "website"
    assert first["actor_type"] == "user"
    assert set(first) >= {"id", "summary", "occurred_at", "visibility", "lead_id", "conversation_id", "escalation_id"}


def test_executives_do_not_see_staff_only_events(client, org, customer):
    add_event(org, customer, "inquiry", "Asked about prices")
    add_event(org, customer, "support", "Internal note", visibility="staff")
    manager = timeline(client, customer, member(org, "sales_manager")).json()["items"]
    executive = timeline(client, customer, member(org, "sales_executive")).json()["items"]
    assert len(manager) == 2
    assert [e["summary"] for e in executive] == ["Asked about prices"]


def test_another_companys_customer_is_not_found(client, org, customer):
    add_event(org, customer, "inquiry", "Asked about prices")
    other = uuid.uuid4()
    response = timeline(client, customer, member(other))
    assert response.status_code == 404
    assert error_code(response) == "NOT_FOUND"
    assert timeline(client, uuid.uuid4(), member(org)).status_code == 404


def test_role_without_customer_read_is_refused(client, org, customer):
    response = timeline(client, customer, member(org, "admin"))
    assert response.status_code == 403
    assert error_code(response) == "FORBIDDEN"


def test_non_member_and_missing_workspace_are_refused(client, org, customer):
    outsider = headers(uuid.uuid4(), org)
    assert timeline(client, customer, outsider).status_code == 403
    no_workspace = {"Authorization": member(org)["Authorization"]}
    assert timeline(client, customer, no_workspace).status_code == 403


def test_missing_bad_and_expired_tokens(client, org, customer):
    assert error_code(client.get(f"/api/v1/customers/{customer}/timeline")) == "AUTH_INVALID"
    user_id = uuid.uuid4()
    member_headers = member(org)
    bad = {**member_headers, "Authorization": "Bearer garbage"}
    assert error_code(timeline(client, customer, bad)) == "AUTH_INVALID"
    now = datetime.now(UTC)
    expired = headers(user_id, org, iat=now - timedelta(hours=1), exp=now - timedelta(minutes=5))
    response = timeline(client, customer, expired)
    assert response.status_code == 401
    assert error_code(response) == "AUTH_EXPIRED"


def test_business_service_down_is_a_clean_error(client, org, customer, monkeypatch):
    def refuse(*args, **kwargs):
        raise urllib.error.URLError("connection refused")

    monkeypatch.undo()
    monkeypatch.setattr(business_client.urllib.request, "urlopen", refuse)
    response = timeline(client, customer, headers(uuid.uuid4(), org))
    assert response.status_code == 502
    assert error_code(response) == "UPSTREAM_FAILED"


def test_journey_rejects_unknown_values(org, customer):
    with SessionLocal() as db, pytest.raises(ValueError):
        journey_service.append(db, organization_id=org, customer_id=customer, event_type="hacked", summary="x",
                               actor_type="user")


def test_only_one_open_lead_per_product(org, customer):
    insert = text(
        "INSERT INTO leads (id, organization_id, customer_id, title, product_name, source_channel_code, status, "
        "interest_summary, created_actor_type, created_at, updated_at) "
        "VALUES (gen_random_uuid(), :org, :customer, 'Premium', 'Premium', 'website', :status, 'x', 'user', now(), now())"
    )
    with engine.begin() as connection:
        connection.execute(insert, {"org": org, "customer": customer, "status": "lost"})
        connection.execute(insert, {"org": org, "customer": customer, "status": "new"})
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(insert, {"org": org, "customer": customer, "status": "contacted"})


def test_unsupported_method_and_unknown_path(client):
    assert error_code(client.delete("/health")) == "METHOD_NOT_ALLOWED"
    assert error_code(client.get("/api/v1/nope")) == "NOT_FOUND"


def test_unreachable_database_returns_a_clean_error(client, org, customer):
    broken = create_engine("postgresql+psycopg://crm:secret-pw@127.0.0.1:1/crm", connect_args={"connect_timeout": 2})

    def broken_db():
        with sessionmaker(broken)() as db:
            yield db

    app.dependency_overrides[get_db] = broken_db
    try:
        response = timeline(client, customer, member(org))
        assert response.status_code == 500
        assert error_code(response) == "INTERNAL"
        assert "secret-pw" not in response.text
    finally:
        app.dependency_overrides.clear()


def test_open_lead_guard_ignores_product_case(org, customer):
    insert = text(
        "INSERT INTO leads (id, organization_id, customer_id, title, product_name, source_channel_code, "
        "interest_summary, created_actor_type, created_at, updated_at) "
        "VALUES (gen_random_uuid(), :org, :customer, 'Premium', :product, 'website', 'x', 'user', now(), now())"
    )
    with engine.begin() as connection:
        connection.execute(insert, {"org": org, "customer": customer, "product": "Premium"})
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(insert, {"org": org, "customer": customer, "product": "premium"})


def test_events_at_the_same_time_keep_their_written_order(client, org, customer):
    when = datetime.now(UTC)
    for event_type in ("first_contact", "inquiry", "lead_created"):
        add_event(org, customer, event_type, event_type, when=when)
    items = timeline(client, customer, member(org)).json()["items"]
    assert [e["event_type"] for e in items] == ["first_contact", "inquiry", "lead_created"]


def test_missing_business_route_is_a_fault_not_a_refusal(client, org, customer, monkeypatch):
    import io

    def missing_route(*args, **kwargs):
        body = io.BytesIO(b'{"error": {"code": "NOT_FOUND", "message": "Not found"}}')
        raise urllib.error.HTTPError("http://business-service", 404, "Not Found", {}, body)

    monkeypatch.undo()
    monkeypatch.setattr(business_client.urllib.request, "urlopen", missing_route)
    response = timeline(client, customer, headers(uuid.uuid4(), org))
    assert response.status_code == 502
    assert error_code(response) == "UPSTREAM_FAILED"


def test_customer_lookup_returns_only_this_companys_names(client, org, customer):
    with engine.begin() as connection:
        other = insert_customer(connection, uuid.uuid4(), "Someone Else")
    body = {"organization_id": str(org), "ids": [str(customer), str(other), str(uuid.uuid4())]}
    response = client.post("/internal/customers/lookup", json=body)
    assert response.status_code == 200
    assert response.json() == [{"id": str(customer), "full_name": "Nimal Perera"}]


def test_whatsapp_sender_becomes_one_customer_with_name_and_phone(client, org):
    body = {"organization_id": str(org), "external_identity": "94771234567", "channel": "whatsapp",
            "full_name": "Kasun", "primary_phone": "+94771234567"}
    first = client.post("/internal/customers/visitor", json=body)
    assert first.status_code == 201, first.text
    again = client.post("/internal/customers/visitor", json={**body, "full_name": "Someone else"})
    assert again.json()["customer_id"] == first.json()["customer_id"]
    saved = row_of(first.json()["customer_id"])
    assert (saved.full_name, saved.primary_phone, saved.preferred_channel) == ("Kasun", "+94771234567", "whatsapp")
    # The same number on the website is a different identity.
    website = client.post("/internal/customers/visitor", json={**body, "channel": "website"})
    assert website.json()["customer_id"] != first.json()["customer_id"]


def row_of(customer_id):
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT full_name, primary_phone, preferred_channel FROM customers WHERE id = :c"), {"c": customer_id}
        ).one()
