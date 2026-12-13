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
SENT = []  # notifications the service tried to send
MEMBERS = {}  # (organization_id, user_id) -> role


def member(org_id, role="marketing_manager", name=None):
    """A person with this role in this company. Returns (user_id, headers to call the API as them)."""
    user_id = uuid.uuid4()
    MEMBERS[(org_id, user_id)] = role
    STAFF[user_id] = name or role.replace("_", " ").title()
    return user_id, headers(user_id, org_id)


def token_for(user_id, **overrides):
    now = datetime.now(UTC)
    claims = {"iss": ISSUER, "sub": str(user_id), "type": "access", "iat": now, "exp": now + timedelta(minutes=5)}
    return jwt.encode({**claims, **overrides}, TEST_PRIVATE_KEY, algorithm="RS256")


def headers(user_id, org_id, **claims):
    return {"Authorization": f"Bearer {token_for(user_id, **claims)}", "X-Organization-Id": str(org_id)}


CUSTOMERS = {}  # customer_id -> name, standing in for crm-service
STAFF = {}  # user_id -> name, standing in for auth-service


def insert_conversation(connection, org_id, customer_name="Nimal Perera", status="open", assigned=None, locked=None,
                        channel="website"):
    conversation_id, customer_id = uuid.uuid4(), uuid.uuid4()
    CUSTOMERS[customer_id] = customer_name
    connection.execute(
        text("INSERT INTO conversations (id, organization_id, customer_id, channel_code, status, assigned_user_id, "
             "ai_enabled, locked_by_user_id, created_at, updated_at) "
             "VALUES (:id, :org, :customer, :channel, :status, :assigned, :ai, :locked, now(), now())"),
        {"id": conversation_id, "org": org_id, "customer": customer_id, "channel": channel, "status": status,
         "assigned": assigned, "ai": locked is None, "locked": locked},
    )
    return conversation_id


def insert_message(connection, conversation_id, content, sender_type="customer", sender=None, minutes_ago=0):
    connection.execute(
        text("INSERT INTO messages (id, organization_id, conversation_id, channel_code, direction, sender_type, "
             "sender_user_id, content, created_at) "
             "SELECT gen_random_uuid(), organization_id, id, channel_code, :direction, :sender_type, :sender, :content, "
             "now() - make_interval(mins => :ago) FROM conversations WHERE id = :conversation"),
        {"conversation": conversation_id, "content": content, "sender_type": sender_type, "sender": sender,
         "direction": "inbound" if sender_type == "customer" else "outbound", "ago": minutes_ago},
    )
    connection.execute(
        text("UPDATE conversations SET last_message_at = GREATEST(COALESCE(last_message_at, '-infinity'), "
             "now() - make_interval(mins => :ago)) WHERE id = :conversation"),
        {"conversation": conversation_id, "ago": minutes_ago},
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
def clean_state(database, monkeypatch):
    from app.db.session import engine
    from app.services import business_client, directory, notification_client

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE conversations CASCADE"))
    MEMBERS.clear()
    CUSTOMERS.clear()
    STAFF.clear()

    def access(org_id, user_id):
        role = MEMBERS.get((org_id, user_id))
        return None if role is None else {"role": role, "permissions": sorted(PERMISSIONS[role])}

    monkeypatch.setattr(business_client, "get_member_access", access)
    SENT.clear()
    monkeypatch.setattr(notification_client, "notify", lambda *args: SENT.append(args))
    monkeypatch.setattr(directory, "customer_names", lambda org, ids: {i: CUSTOMERS[i] for i in ids if i in CUSTOMERS})
    monkeypatch.setattr(directory, "user_names", lambda ids: {i: STAFF[i] for i in ids if i in STAFF})


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app, raise_server_exceptions=False)
