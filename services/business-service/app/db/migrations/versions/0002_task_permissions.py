"""Let the four staff roles read and write tasks (CRM-37)

Revision ID: 0002
Revises: 0001
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

CODES = ["task.read", "task.write"]
# Not admin: admins only manage people.
STAFF_ROLES = ["marketing_manager", "marketing_executive", "sales_manager", "sales_executive"]

roles = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("name", sa.String()))
permissions = sa.table(
    "permissions", sa.column("id", sa.Uuid()), sa.column("code", sa.String()), sa.column("description", sa.String())
)
role_permissions = sa.table("role_permissions", sa.column("role_id", sa.Uuid()), sa.column("permission_id", sa.Uuid()))


def upgrade() -> None:
    for code in CODES:
        permission_id = uuid.uuid4()
        op.bulk_insert(permissions, [{"id": permission_id, "code": code, "description": code}])
        op.execute(
            role_permissions.insert().from_select(
                ["role_id", "permission_id"],
                sa.select(roles.c.id, sa.literal(permission_id, sa.Uuid())).where(roles.c.name.in_(STAFF_ROLES)),
            )
        )


def downgrade() -> None:
    # role_permissions rows go with them (ON DELETE CASCADE).
    op.execute(permissions.delete().where(permissions.c.code.in_(CODES)))
