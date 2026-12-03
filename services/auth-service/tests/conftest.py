import os
import tempfile
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Throwaway keys, set before the app reads its settings.
_keys = Path(tempfile.mkdtemp())
_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
(_keys / "private.pem").write_bytes(
    _key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
)
(_keys / "public.pem").write_bytes(
    _key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
)
os.environ["JWT_PRIVATE_KEY_PATH"] = str(_keys / "private.pem")
os.environ["JWT_PUBLIC_KEY_PATH"] = str(_keys / "public.pem")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    """Recreate the test database and build it with the real migrations."""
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
    from app.core.rate_limit import login_throttle
    from app.db.session import engine

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users, refresh_tokens, auth_audit_logs CASCADE"))
    login_throttle.clear()


class FakeBusiness:
    """Stands in for business-service, which owns companies, memberships and permissions (ADR-012)."""

    PERMISSIONS = {"admin": ["notification.read", "org.manage", "user.manage"]}

    def __init__(self):
        self.memberships = {}  # user_id -> list of {"organization": {...}, "role": str, "is_active": bool}
        self.down = False

    def _check(self):
        if self.down:
            from app.core.errors import AppError

            raise AppError(502, "UPSTREAM_FAILED", "Could not reach the company service. Try again in a moment")

    def get_access(self, user_id):
        self._check()
        active = [m for m in self.memberships.get(str(user_id), []) if m["is_active"]]
        role = active[0]["role"] if active else None
        return {
            "role": role,
            "permissions": self.PERMISSIONS.get(role, ["customer.read"]) if role else [],
            "memberships": [{"organization": m["organization"], "role": m["role"]} for m in active],
        }

    def create_workspace(self, user_id, company_name, industry):
        self._check()
        organization = {
            "id": str(uuid.uuid4()), "name": company_name, "industry": industry, "plan": "trial",
            "widget_key": f"wk_{uuid.uuid4().hex}", "timezone": "Asia/Colombo", "product_label": "package",
            "created_at": "2026-12-03T00:00:00Z", "channels": [{"code": "website", "is_enabled": True}],
        }
        self.add(user_id, organization, "admin")
        return uuid.UUID(organization["id"])

    def add(self, user_id, organization, role):
        self.memberships.setdefault(str(user_id), []).append({"organization": organization, "role": role, "is_active": True})


@pytest.fixture(autouse=True)
def business(monkeypatch):
    from app.services import business_client

    fake = FakeBusiness()
    monkeypatch.setattr(business_client, "get_access", fake.get_access)
    monkeypatch.setattr(business_client, "create_workspace", fake.create_workspace)
    return fake


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app, raise_server_exceptions=False)
