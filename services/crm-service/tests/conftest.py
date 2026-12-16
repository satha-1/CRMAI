import os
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
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402

READ = {"customer.read", "lead.read", "followup.read", "conversation.read", "notification.read"}
# Same matrix as business-service's migration. Memberships live there (ADR-012), so the tests stand in for it.
PERMISSIONS = {
    "admin": {"user.manage", "org.manage", "notification.read"},
    "marketing_manager": READ | {"customer.write", "lead.write", "lead.delete", "lead.assign.marketing", "call.log",
                                 "followup.write", "conversation.reply", "conversation.takeover", "escalation.read",
                                 "escalation.assign", "analytics.read", "team.performance", "audit.read"},
    "marketing_executive": READ | {"customer.write", "lead.write", "call.log", "followup.write"},
    "sales_manager": READ | {"lead.write", "lead.assign.sales", "visit.assign", "visit.manage", "analytics.read",
                             "team.performance", "audit.read"},
    "sales_executive": READ | {"lead.write", "visit.manage"},
}
for role in ("marketing_manager", "marketing_executive", "sales_manager", "sales_executive"):
    PERMISSIONS[role] = PERMISSIONS[role] | {"task.read", "task.write"}
SENT = []  # notifications the service tried to send
MEMBERS = {}  # (organization_id, user_id) -> role


def member(org_id, role="marketing_manager"):
    """A person with this role in this company. Returns the headers to call the API as them."""
    user_id = uuid.uuid4()
    MEMBERS[(org_id, user_id)] = role
    return headers(user_id, org_id)


def token_for(user_id, **overrides):
    now = datetime.now(UTC)
    claims = {"iss": ISSUER, "sub": str(user_id), "type": "access", "iat": now, "exp": now + timedelta(minutes=5)}
    return jwt.encode({**claims, **overrides}, TEST_PRIVATE_KEY, algorithm="RS256")


def headers(user_id, org_id, **claims):
    return {"Authorization": f"Bearer {token_for(user_id, **claims)}", "X-Organization-Id": str(org_id)}


def insert_customer(connection, org_id, name="Nimal Perera"):
    customer_id = uuid.uuid4()
    connection.execute(
        text("INSERT INTO customers (id, organization_id, full_name, status, created_at, updated_at) "
             "VALUES (:id, :org, :name, 'active', now(), now())"),
        {"id": customer_id, "org": org_id, "name": name},
    )
    return customer_id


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
def clean_state(database, monkeypatch):
    from app.db.session import engine
    from app.services import business_client, notification_client

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE customers CASCADE"))
    MEMBERS.clear()

    def access(org_id, user_id):
        role = MEMBERS.get((org_id, user_id))
        return None if role is None else {"role": role, "permissions": sorted(PERMISSIONS[role])}

    monkeypatch.setattr(business_client, "get_member_access", access)
    SENT.clear()
    monkeypatch.setattr(notification_client, "notify", lambda *args: SENT.append(args))


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app, raise_server_exceptions=False)
