import uuid

from app.db.session import engine
from tests.conftest import insert_customer, member


def create_test_lead(client, auth, customer_id, **changes):
    data = {
        "customer_id": str(customer_id),
        "title": "Premium Package",
        "product_name": "Premium",
        "interest_summary": "Customer interested in package",
        "source_channel": "website",
        "estimated_value": 50000,
    }

    data.update(changes)

    return client.post(
        "/api/v1/leads",
        headers=auth,
        json=data,
    )


def prepare_customer(monkeypatch):
    from app.api.v1.endpoints import leads

    # Stand in for the business-service channel settings.
    monkeypatch.setattr(
        leads,
        "get_enabled_channels",
        lambda member: {"website"},
    )

    org_id = uuid.uuid4()

    with engine.begin() as connection:
        customer_id = insert_customer(connection, org_id)

    return org_id, customer_id, member(org_id)


# Test lead creation and its timeline event.
def test_create_lead(client, monkeypatch):
    org_id, customer_id, auth = prepare_customer(monkeypatch)

    response = create_test_lead(client, auth, customer_id)

    assert response.status_code == 201, response.text

    data = response.json()

    assert data["status"] == "new"
    assert data["organization_id"] == str(org_id)
    assert data["estimated_value"] == 50000
    assert data["source_channel"] == "website"

    timeline = client.get(
        f"/api/v1/customers/{customer_id}/timeline",
        headers=auth,
    )

    assert timeline.status_code == 200
    assert any(
        event["event_type"] == "lead_created"
        for event in timeline.json()["items"]
    )


# Reject duplicate open leads, ignoring product name case.
def test_duplicate_lead(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    first = create_test_lead(client, auth, customer_id)

    assert first.status_code == 201

    second = create_test_lead(
        client, auth, customer_id,
        product_name="premium",
    )

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "CONFLICT"


# Reject unknown customers.
def test_lead_unknown_customer(client, monkeypatch):
    _, _, auth = prepare_customer(monkeypatch)

    response = create_test_lead(
        client, auth, uuid.uuid4()
    )

    assert response.status_code == 404


# Reject customers from another organization.
def test_lead_customer_organization_isolation(
    client, monkeypatch
):
    _, customer_id, _ = prepare_customer(monkeypatch)

    response = create_test_lead(
        client,
        member(uuid.uuid4()),
        customer_id,
    )

    assert response.status_code == 404


# Reject disabled communication channels.
def test_lead_disabled_channel(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    response = create_test_lead(
        client, auth, customer_id,
        source_channel="whatsapp",
    )

    assert response.status_code == 400


# Reject creation without permission.
def test_create_lead_without_permission(client, monkeypatch):
    org_id, customer_id, _ = prepare_customer(monkeypatch)

    response = create_test_lead(
        client,
        member(org_id, "admin"),
        customer_id,
    )

    assert response.status_code == 403


# Retrieve lead details.
def test_get_lead(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)

    assert created.status_code == 201

    lead_id = created.json()["id"]

    response = client.get(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
    )

    assert response.status_code == 200
    assert response.json()["id"] == lead_id


# List and filter leads.
def test_list_leads(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)

    assert created.status_code == 201

    response = client.get(
        "/api/v1/leads",
        headers=auth,
        params={
            "status": "new",
            "customer_id": str(customer_id),
        },
    )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1


# Prevent access to another organization's leads.
def test_lead_organization_isolation(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)

    assert created.status_code == 201

    lead_id = created.json()["id"]
    other_auth = member(uuid.uuid4())

    response = client.get(
        f"/api/v1/leads/{lead_id}",
        headers=other_auth,
    )

    assert response.status_code == 404

    response = client.get(
        "/api/v1/leads",
        headers=other_auth,
    )

    assert response.status_code == 200
    assert response.json()["items"] == []


# Verify cursor pagination.
def test_lead_pagination(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    for i in range(3):
        created = create_test_lead(
            client,
            auth,
            customer_id,
            product_name=f"Product {i}",
        )

        assert created.status_code == 201

    first = client.get(
        "/api/v1/leads",
        headers=auth,
        params={"limit": 2},
    ).json()

    assert len(first["items"]) == 2
    assert first["next_cursor"] is not None

    second = client.get(
        "/api/v1/leads",
        headers=auth,
        params={
            "limit": 2,
            "cursor": first["next_cursor"],
        },
    ).json()

    assert len(second["items"]) == 1
    assert second["next_cursor"] is None


def test_update_lead(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)
    assert created.status_code == 201

    lead_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
        json={
            "title": "Updated Package",
            "estimated_value": 75000,
            "status": "contacted",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Updated Package"
    assert response.json()["estimated_value"] == 75000
    assert response.json()["status"] == "contacted"


def test_qualify_lead(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)
    lead_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
        json={"status": "qualified"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "qualified"

    timeline = client.get(
        f"/api/v1/customers/{customer_id}/timeline",
        headers=auth,
    )

    assert any(
        event["event_type"] == "qualification"
        for event in timeline.json()["items"]
    )


def test_convert_lead(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)
    lead_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
        json={"status": "converted"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "converted"

    timeline = client.get(
        f"/api/v1/customers/{customer_id}/timeline",
        headers=auth,
    )

    events = [
        event["event_type"]
        for event in timeline.json()["items"]
    ]

    assert "conversion" in events
    assert "purchase" in events


def test_closed_lead_cannot_return_to_new(
    client, monkeypatch
):
    _, customer_id, auth = prepare_customer(monkeypatch)

    for status in ("lost", "converted"):
        created = create_test_lead(
            client, auth, customer_id,
            product_name=status,
        )

        lead_id = created.json()["id"]

        closed = client.patch(
            f"/api/v1/leads/{lead_id}",
            headers=auth,
            json={"status": status},
        )

        assert closed.status_code == 200

        response = client.patch(
            f"/api/v1/leads/{lead_id}",
            headers=auth,
            json={"status": "new"},
        )

        assert response.status_code == 400


def test_conversion_requires_customer_permission(
    client, monkeypatch
):
    org_id, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)
    lead_id = created.json()["id"]

    qualified = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
        json={"status": "qualified"},
    )

    assert qualified.status_code == 200

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=member(org_id, "sales_manager"),
        json={"status": "converted"},
    )

    assert response.status_code == 403


def test_update_duplicate_product(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    first = create_test_lead(
        client, auth, customer_id,
        product_name="Product A",
    )

    second = create_test_lead(
        client, auth, customer_id,
        product_name="Product B",
    )

    assert first.status_code == 201
    assert second.status_code == 201

    lead_id = second.json()["id"]

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
        json={"product_name": "product a"},
    )

    assert response.status_code == 409


def test_update_other_organization_lead(
    client, monkeypatch
):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)
    lead_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=member(uuid.uuid4()),
        json={"title": "Unauthorized update"},
    )

    assert response.status_code == 404


def test_invalid_assigned_user(client, monkeypatch):
    _, customer_id, auth = prepare_customer(monkeypatch)

    created = create_test_lead(client, auth, customer_id)
    lead_id = created.json()["id"]

    response = client.patch(
        f"/api/v1/leads/{lead_id}",
        headers=auth,
        json={"assigned_user_id": str(uuid.uuid4())},
    )

    assert response.status_code == 400