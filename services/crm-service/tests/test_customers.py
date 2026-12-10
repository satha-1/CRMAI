import uuid

from app.db.session import engine
from tests.conftest import insert_customer, member


# Check whether an authorized staff member can view a customer.
def test_get_customer_details(client):
    org_id = uuid.uuid4()

    with engine.begin() as connection:
        customer_id = insert_customer(connection, org_id)

    response = client.get(
        f"/api/v1/customers/{customer_id}",
        headers=member(org_id),
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(customer_id)
    assert response.json()["full_name"] == "Nimal Perera"


# Check an ID that does not exist.
def test_get_unknown_customer(client):
    org_id = uuid.uuid4()

    response = client.get(
        f"/api/v1/customers/{uuid.uuid4()}",
        headers=member(org_id),
    )

    assert response.status_code == 404


# Prevent users from viewing another organization's customers.
def test_get_customer_from_another_organization(client):
    org_id = uuid.uuid4()
    other_org_id = uuid.uuid4()

    with engine.begin() as connection:
        customer_id = insert_customer(connection, org_id)

    response = client.get(
        f"/api/v1/customers/{customer_id}",
        headers=member(other_org_id),
    )

    assert response.status_code == 404


# Check access when the user has no customer.read permission.
def test_get_customer_without_permission(client):
    org_id = uuid.uuid4()

    with engine.begin() as connection:
        customer_id = insert_customer(connection, org_id)

    response = client.get(
        f"/api/v1/customers/{customer_id}",
        headers=member(org_id, "admin"),
    )

    assert response.status_code == 403


    # Check whether customer creation works correctly.
def test_create_customer(client):
    org_id = uuid.uuid4()
    auth = member(org_id)

    response = client.post(
        "/api/v1/customers",
        headers=auth,
        json={
            "full_name": "Nimal Perera",
            "primary_email": "nimal@example.com",
            "primary_phone": "+94771234567",
            "company_name": "ABC Company",
            "preferred_channel": "website",
            "status": "active",
            "notes": "Interested customer",
        },
    )

    assert response.status_code == 201, response.text

    data = response.json()

    assert data["full_name"] == "Nimal Perera"
    assert data["organization_id"] == str(org_id)
    assert data["status"] == "active"
    assert data["notes"] == "Interested customer"

    # Confirm the customer was saved.
    saved = client.get(
        f"/api/v1/customers/{data['id']}",
        headers=auth,
    )

    assert saved.status_code == 200
    assert saved.json()["id"] == data["id"]


# Check creation with only the required field.
def test_create_customer_with_minimum_data(client):
    response = client.post(
        "/api/v1/customers",
        headers=member(uuid.uuid4()),
        json={"full_name": "New Customer"},
    )

    assert response.status_code == 201, response.text


# Reject duplicate email addresses.
def test_create_duplicate_customer_email(client):
    auth = member(uuid.uuid4())

    data = {
        "full_name": "Customer One",
        "primary_email": "test@example.com",
    }

    first = client.post(
        "/api/v1/customers",
        headers=auth,
        json=data,
    )

    assert first.status_code == 201

    second = client.post(
        "/api/v1/customers",
        headers=auth,
        json=data,
    )

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "CONFLICT"


# Reject duplicate phone numbers.
def test_create_duplicate_customer_phone(client):
    auth = member(uuid.uuid4())

    data = {
        "full_name": "Customer One",
        "primary_phone": "+94771234567",
    }

    first = client.post(
        "/api/v1/customers",
        headers=auth,
        json=data,
    )

    assert first.status_code == 201

    second = client.post(
        "/api/v1/customers",
        headers=auth,
        json=data,
    )

    assert second.status_code == 409


# Different organizations can have the same customer email.
def test_same_email_in_different_organizations(client):
    data = {
        "full_name": "Shared Customer",
        "primary_email": "shared@example.com",
    }

    first = client.post(
        "/api/v1/customers",
        headers=member(uuid.uuid4()),
        json=data,
    )

    second = client.post(
        "/api/v1/customers",
        headers=member(uuid.uuid4()),
        json=data,
    )

    assert first.status_code == 201
    assert second.status_code == 201


# Reject customer creation without permission.
def test_create_customer_without_permission(client):
    response = client.post(
        "/api/v1/customers",
        headers=member(uuid.uuid4(), "admin"),
        json={"full_name": "Test Customer"},
    )

    assert response.status_code == 403


# Reject an invalid communication channel.
def test_create_customer_invalid_channel(client):
    response = client.post(
        "/api/v1/customers",
        headers=member(uuid.uuid4()),
        json={
            "full_name": "Test Customer",
            "preferred_channel": "invalid_channel",
        },
    )

    assert response.status_code == 400


# Reject phone numbers exceeding the database field length.
def test_create_customer_phone_too_long(client):
    response = client.post(
        "/api/v1/customers",
        headers=member(uuid.uuid4()),
        json={
            "full_name": "Test Customer",
            "primary_phone": "1" * 33,
        },
    )

    assert response.status_code == 400

   # Create a customer for list and search tests.
def create_test_customer(client, auth, name, **fields):
    response = client.post(
        "/api/v1/customers",
        headers=auth,
        json={"full_name": name, **fields},
    )

    assert response.status_code == 201, response.text
    return response.json()


# List customers in the current organization.
def test_list_customers(client):
    auth = member(uuid.uuid4())

    create_test_customer(client, auth, "Customer One")
    create_test_customer(client, auth, "Customer Two")

    response = client.get(
        "/api/v1/customers",
        headers=auth,
    )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 2


# Search customers by name, email and phone.
def test_search_customers(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client,
        auth,
        "Nimal Perera",
        primary_email="nimal@example.com",
        primary_phone="+94771234567",
    )

    create_test_customer(client, auth, "Amali Silva")

    for search in ["nimal", "nimal@example.com", "771234567"]:
        response = client.get(
            "/api/v1/customers",
            headers=auth,
            params={"q": search},
        )

        assert response.status_code == 200
        items = response.json()["items"]
        assert len(items) == 1
        assert items[0]["id"] == customer["id"]


# Filter customers by status.
def test_filter_customers_by_status(client):
    auth = member(uuid.uuid4())

    create_test_customer(
        client, auth, "Active Customer", status="active"
    )

    create_test_customer(
        client, auth, "Inactive Customer", status="inactive"
    )

    response = client.get(
        "/api/v1/customers",
        headers=auth,
        params={"status": "active"},
    )

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["status"] == "active"


# Check that pagination returns different records.
def test_customer_pagination(client):
    auth = member(uuid.uuid4())

    for i in range(3):
        create_test_customer(client, auth, f"Customer {i}")

    first = client.get(
        "/api/v1/customers",
        headers=auth,
        params={"limit": 2},
    )

    assert first.status_code == 200
    page_one = first.json()
    assert len(page_one["items"]) == 2
    assert page_one["next_cursor"] is not None

    second = client.get(
        "/api/v1/customers",
        headers=auth,
        params={
            "limit": 2,
            "cursor": page_one["next_cursor"],
        },
    )

    assert second.status_code == 200
    page_two = second.json()

    assert len(page_two["items"]) == 1
    assert page_two["next_cursor"] is None

    first_ids = {item["id"] for item in page_one["items"]}
    second_ids = {item["id"] for item in page_two["items"]}

    assert first_ids.isdisjoint(second_ids)


# Prevent customers from other organizations appearing.
def test_list_customer_organization_isolation(client):
    auth = member(uuid.uuid4())
    other_auth = member(uuid.uuid4())

    create_test_customer(client, auth, "My Customer")
    create_test_customer(client, other_auth, "Other Customer")

    response = client.get(
        "/api/v1/customers",
        headers=auth,
    )

    assert response.status_code == 200
    items = response.json()["items"]

    assert len(items) == 1
    assert items[0]["full_name"] == "My Customer"


# Reject an invalid pagination cursor.
def test_invalid_customer_cursor(client):
    response = client.get(
        "/api/v1/customers",
        headers=member(uuid.uuid4()),
        params={"cursor": "invalid-cursor"},
    )

    assert response.status_code == 400


# Reject users without customer.read permission.
def test_list_customers_without_permission(client):
    response = client.get(
        "/api/v1/customers",
        headers=member(uuid.uuid4(), "admin"),
    )

    assert response.status_code == 403

    # Check a partial customer update and its timeline event.
def test_update_customer(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Nimal Perera",
        status="provisional",
    )

    url = f"/api/v1/customers/{customer['id']}"

    response = client.patch(
        url,
        headers=auth,
        json={
            "status": "active",
            "notes": "Customer verified",
        },
    )

    assert response.status_code == 200, response.text

    data = response.json()
    assert data["status"] == "active"
    assert data["notes"] == "Customer verified"
    assert data["full_name"] == "Nimal Perera"

    timeline = client.get(
        f"{url}/timeline",
        headers=auth,
    )

    assert timeline.status_code == 200

    assert any(
        event["event_type"] == "profile_updated"
        for event in timeline.json()["items"]
    )


# Check whether optional fields can be cleared.
def test_clear_customer_phone(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer",
        primary_phone="+94771234567",
    )

    response = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=auth,
        json={"primary_phone": None},
    )

    assert response.status_code == 200
    assert response.json()["primary_phone"] is None


# Reject duplicate email and phone updates.
def test_update_duplicate_customer_details(client):
    auth = member(uuid.uuid4())

    create_test_customer(
        client, auth, "First Customer",
        primary_email="first@example.com",
        primary_phone="+94771234567",
    )

    customer = create_test_customer(
        client, auth, "Second Customer"
    )

    for changes in (
        {"primary_email": "first@example.com"},
        {"primary_phone": "+94771234567"},
    ):
        response = client.patch(
            f"/api/v1/customers/{customer['id']}",
            headers=auth,
            json=changes,
        )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONFLICT"


# Prevent updates to customers outside the organization.
def test_update_customer_organization_isolation(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Original Name"
    )

    response = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=member(uuid.uuid4()),
        json={"full_name": "Changed Name"},
    )

    assert response.status_code == 404

    saved = client.get(
        f"/api/v1/customers/{customer['id']}",
        headers=auth,
    )

    assert saved.json()["full_name"] == "Original Name"


# Reject updates from staff without permission.
def test_update_customer_without_permission(client):
    org_id = uuid.uuid4()
    auth = member(org_id)

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    response = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=member(org_id, "admin"),
        json={"status": "inactive"},
    )

    assert response.status_code == 403


# Reject invalid update values.
def test_update_customer_invalid_data(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    for changes in (
        {"status": "invalid"},
        {"full_name": ""},
        {"status": None},
        {"primary_phone": "1" * 33},
    ):
        response = client.patch(
            f"/api/v1/customers/{customer['id']}",
            headers=auth,
            json=changes,
        )

        assert response.status_code == 400


# Allow assignment to an active member of the organization.
def test_update_customer_owner(client):
    from tests.conftest import MEMBERS

    org_id = uuid.uuid4()
    auth = member(org_id)

    owner_id = next(
        user_id
        for organization_id, user_id in MEMBERS
        if organization_id == org_id
    )

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}"

    response = client.patch(
        url,
        headers=auth,
        json={"owner_user_id": str(owner_id)},
    )

    assert response.status_code == 200, response.text
    assert response.json()["owner_user_id"] == str(owner_id)

    response = client.patch(
        url,
        headers=auth,
        json={"owner_user_id": None},
    )

    assert response.status_code == 200
    assert response.json()["owner_user_id"] is None


# Reject an owner who is not a workspace member.
def test_update_customer_invalid_owner(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    response = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=auth,
        json={"owner_user_id": str(uuid.uuid4())},
    )

    assert response.status_code == 400


# Reject an update when the customer does not exist.
def test_update_unknown_customer(client):
    response = client.patch(
        f"/api/v1/customers/{uuid.uuid4()}",
        headers=member(uuid.uuid4()),
        json={"full_name": "New Name"},
    )

    assert response.status_code == 404

    # Create and retrieve a customer's contact identity.
def test_create_customer_contact(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}/contacts"

    response = client.post(
        url,
        headers=auth,
        json={
            "channel": "email",
            "external_identity": "test@example.com",
            "is_verified": True,
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["channel"] == "email"
    assert response.json()["is_verified"] is True

    saved = client.get(url, headers=auth)

    assert saved.status_code == 200
    assert len(saved.json()["items"]) == 1
    assert saved.json()["items"][0]["id"] == response.json()["id"]


# A contact identity cannot belong to two customers.
def test_duplicate_customer_contact(client):
    auth = member(uuid.uuid4())

    first = create_test_customer(
        client, auth, "First Customer"
    )

    second = create_test_customer(
        client, auth, "Second Customer"
    )

    data = {
        "channel": "whatsapp",
        "external_identity": "+94771234567",
        "is_verified": False,
    }

    response = client.post(
        f"/api/v1/customers/{first['id']}/contacts",
        headers=auth,
        json=data,
    )

    assert response.status_code == 201

    response = client.post(
        f"/api/v1/customers/{second['id']}/contacts",
        headers=auth,
        json=data,
    )

    assert response.status_code == 409


# Repeating the same request must not create duplicate rows.
def test_repeat_customer_contact(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}/contacts"

    data = {
        "channel": "facebook",
        "external_identity": "facebook_user_001",
        "is_verified": False,
    }

    first = client.post(url, headers=auth, json=data)
    second = client.post(url, headers=auth, json=data)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    assert len(
        client.get(url, headers=auth).json()["items"]
    ) == 1


# Prevent another organization accessing contact identities.
def test_contact_organization_isolation(client):
    auth = member(uuid.uuid4())
    other_auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}/contacts"

    response = client.get(url, headers=other_auth)

    assert response.status_code == 404

    response = client.post(
        url,
        headers=other_auth,
        json={
            "channel": "email",
            "external_identity": "test@example.com",
            "is_verified": False,
        },
    )

    assert response.status_code == 404


# Reject access without the required permissions.
def test_customer_contact_permissions(client):
    org_id = uuid.uuid4()
    auth = member(org_id)
    admin = member(org_id, "admin")

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}/contacts"

    assert client.get(
        url, headers=admin
    ).status_code == 403

    response = client.post(
        url,
        headers=admin,
        json={
            "channel": "email",
            "external_identity": "test@example.com",
            "is_verified": False,
        },
    )

    assert response.status_code == 403


# Reject invalid channel codes and empty identities.
def test_invalid_customer_contact(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}/contacts"

    for data in (
        {
            "channel": "invalid",
            "external_identity": "test",
            "is_verified": False,
        },
        {
            "channel": "email",
            "external_identity": "",
            "is_verified": False,
        },
    ):
        response = client.post(
            url, headers=auth, json=data
        )

        assert response.status_code == 400


# Check contact pagination.
def test_customer_contact_pagination(client):
    auth = member(uuid.uuid4())

    customer = create_test_customer(
        client, auth, "Test Customer"
    )

    url = f"/api/v1/customers/{customer['id']}/contacts"

    for i in range(3):
        response = client.post(
            url,
            headers=auth,
            json={
                "channel": "email",
                "external_identity": f"user{i}@example.com",
                "is_verified": False,
            },
        )

        assert response.status_code == 201

    first = client.get(
        url, headers=auth, params={"limit": 2}
    ).json()

    assert len(first["items"]) == 2
    assert first["next_cursor"] is not None

    second = client.get(
        url,
        headers=auth,
        params={
            "limit": 2,
            "cursor": first["next_cursor"],
        },
    ).json()

    assert len(second["items"]) == 1
    assert second["next_cursor"] is None

    assert {
        item["id"] for item in first["items"]
    }.isdisjoint({
        item["id"] for item in second["items"]
    })