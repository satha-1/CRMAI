from sqlalchemy import text

from app.db.session import engine

BASE = "/api/v1/auth"
PASSWORD = "correct-horse-battery"


def scalar(query, **params):
    with engine.connect() as connection:
        return connection.scalar(text(query), params)


def signup(client, email="owner@acme.example"):
    response = client.post(
        f"{BASE}/signup",
        json={"company_name": "Acme", "full_name": "Owner", "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def account(client, **overrides):
    body = {"email": "New@Acme.example", "full_name": "New Person", "password": PASSWORD}
    return client.post("/internal/accounts", json={**body, **overrides})


def test_creates_an_account_with_only_a_password_hash(client):
    response = account(client)
    assert response.status_code == 200, response.text
    assert response.json()["created"] is True
    stored = scalar("SELECT password_hash FROM users WHERE email = 'new@acme.example'")
    assert stored.startswith("$2b$12$")
    assert PASSWORD not in response.text


def test_existing_account_is_returned_and_its_password_is_not_changed(client):
    first = account(client).json()
    before = scalar("SELECT password_hash FROM users")
    second = account(client, password="another-long-password", full_name="Other Name").json()
    assert second == {"id": first["id"], "created": False}
    assert scalar("SELECT password_hash FROM users") == before
    assert scalar("SELECT full_name FROM users") == "New Person"


def test_new_account_needs_a_password_of_ten_characters(client):
    for password in (None, "", "too-short"):
        response = account(client, password=password)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert scalar("SELECT count(*) FROM users") == 0


def test_delete_account_removes_it_and_its_sessions(client):
    tokens = signup(client)
    response = client.delete(f"/internal/accounts/{tokens['user']['id']}")
    assert response.status_code == 204
    assert scalar("SELECT count(*) FROM users") == 0
    assert scalar("SELECT count(*) FROM refresh_tokens") == 0
    # The sign-in history stays, without the account.
    assert scalar("SELECT count(*) FROM auth_audit_logs WHERE action = 'user.signup' AND user_id IS NULL") == 1


def test_delete_of_an_unknown_account_is_harmless(client):
    assert client.delete("/internal/accounts/00000000-0000-0000-0000-000000000000").status_code == 204


def test_lookup_returns_names_and_never_the_password(client):
    first = account(client).json()
    second = account(client, email="two@acme.example", full_name="Two").json()
    response = client.post("/internal/users/lookup", json={"ids": [first["id"], second["id"], "00000000-0000-0000-0000-000000000000"]})
    assert response.status_code == 200
    people = {p["id"]: p for p in response.json()}
    assert set(people) == {first["id"], second["id"]}
    assert people[second["id"]]["full_name"] == "Two"
    assert people[first["id"]]["is_active"] is True
    assert "password" not in response.text


def test_person_with_no_active_company_cannot_sign_in_or_refresh(client, business):
    tokens = signup(client)
    business.memberships[tokens["user"]["id"]][0]["is_active"] = False
    assert client.post(f"{BASE}/login", json={"email": "owner@acme.example", "password": PASSWORD}).status_code == 401
    assert client.post(f"{BASE}/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    me = client.get(f"{BASE}/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 401


def test_me_shows_only_active_companies(client, business):
    tokens = signup(client)
    other = signup(client, email="other@acme.example")
    other_org = business.memberships[other["user"]["id"]][0]["organization"]
    business.add(tokens["user"]["id"], other_org, "sales_manager")
    business.memberships[tokens["user"]["id"]][1]["is_active"] = False
    me = client.get(f"{BASE}/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}).json()
    assert [m["organization"]["id"] for m in me["memberships"]] == [tokens["organization_id"]]
