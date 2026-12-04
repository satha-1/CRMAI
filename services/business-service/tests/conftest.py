import os
import secrets
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Throwaway key that stands in for auth-service's, set before the app reads its settings.
ISSUER = "crmai-auth"
_keys = Path(tempfile.mkdtemp())
TEST_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
(_keys / "public.pem").write_bytes(
    TEST_PRIVATE_KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
)
os.environ["JWT_PUBLIC_KEY_PATH"] = str(_keys / "public.pem")

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402


def token_for(user_id, **overrides):
    now = datetime.now(UTC)
    claims = {
        "iss": ISSUER, "sub": str(user_id), "role": "admin", "type": "access",
        "iat": now, "exp": now + timedelta(minutes=5),
    }
    return jwt.encode({**claims, **overrides}, TEST_PRIVATE_KEY, algorithm="RS256")


# Accounts live in auth-service's database (ADR-012). The tests keep them here instead.
ACCOUNTS = {}


def insert_user(connection, email, role="admin"):
    """Creates an account in the stand-in for auth-service. connection and role are unused."""
    user_id = uuid.uuid4()
    ACCOUNTS[user_id] = {"id": str(user_id), "email": email, "full_name": email.split("@")[0], "is_active": True}
    return user_id


def insert_company(connection, name="Acme"):
    org_id = uuid.uuid4()
    connection.execute(
        text("INSERT INTO organizations (id, name, industry, plan, widget_key, timezone, product_label, created_at) "
             "VALUES (:id, :name, 'Retail', 'trial', :key, 'Asia/Colombo', 'package', now())"),
        {"id": org_id, "name": name, "key": f"wk_{secrets.token_urlsafe(12)}"},
    )
    return org_id


def insert_membership(connection, user_id, org_id, role="admin", manager_id=None):
    connection.execute(
        text("INSERT INTO memberships (id, user_id, organization_id, role_id, manager_user_id, created_at) "
             "VALUES (:id, :user, :org, (SELECT id FROM roles WHERE name = :role), :manager, clock_timestamp())"),
        {"id": uuid.uuid4(), "user": user_id, "org": org_id, "role": role, "manager": manager_id},
    )


@pytest.fixture(scope="session", autouse=True)
def database():
    """Recreate the test database and build it with this service's real migrations."""
    url = make_url(os.environ["DATABASE_URL"])
    assert url.database.endswith("_test"), "Tests drop this database, so it must be a test database"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_state(database):
    from app.db.session import engine

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE organizations, memberships, organization_channels CASCADE"))
    ACCOUNTS.clear()


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def deleted_accounts(monkeypatch):
    """Stands in for auth-service's lookup and delete. Returns the ids deleted as compensation."""
    from app.services import auth_client

    deleted = []

    def delete(user_id):
        deleted.append(user_id)
        ACCOUNTS.pop(user_id, None)

    monkeypatch.setattr(auth_client, "lookup_users", lambda ids: {i: ACCOUNTS[i] for i in ids if i in ACCOUNTS})
    monkeypatch.setattr(auth_client, "delete_account", delete)
    return deleted


@pytest.fixture
def accounts(monkeypatch):
    """Stands in for auth-service's account creation: records the call and creates the account."""
    from app.core.errors import AppError
    from app.services import auth_client

    calls = []

    def fake(email, full_name, password):
        calls.append({"email": email, "full_name": full_name, "password": password})
        existing = next((uuid.UUID(a["id"]) for a in ACCOUNTS.values() if a["email"] == email), None)
        if existing:
            return existing, False
        if not password or len(password) < 10:
            raise AppError(400, "VALIDATION_ERROR", "Password must be at least 10 characters")
        user_id = insert_user(None, email)
        ACCOUNTS[user_id]["full_name"] = full_name
        return user_id, True

    monkeypatch.setattr(auth_client, "find_or_create_account", fake)
    return calls
