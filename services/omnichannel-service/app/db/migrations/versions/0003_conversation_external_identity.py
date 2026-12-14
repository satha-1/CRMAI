"""Remember the customer's channel identity on each conversation, so replies can be sent on that channel

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A WhatsApp number (wa_id), a Messenger or Instagram user id. Null for website chats, which reply by polling.
    op.add_column("conversations", sa.Column("external_identity", sa.String(320)))
    op.create_index(
        "ix_conversations_identity", "conversations", ["organization_id", "channel_code", "external_identity"]
    )


def downgrade() -> None:
    op.drop_index("ix_conversations_identity", "conversations")
    op.drop_column("conversations", "external_identity")
