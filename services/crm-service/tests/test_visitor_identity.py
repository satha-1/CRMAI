import uuid


def test_a_website_visitor_is_matched_to_the_same_customer(client):
    org_id = str(uuid.uuid4())

    def visit(identity, organization_id=org_id):
        body = {"organization_id": organization_id, "external_identity": identity}
        response = client.post("/internal/customers/visitor", json=body)
        assert response.status_code == 201, response.text
        return response.json()["customer_id"]

    first = visit("session-1")
    assert visit("session-1") == first
    assert visit("session-2") != first
    assert visit("session-1", str(uuid.uuid4())) != first
