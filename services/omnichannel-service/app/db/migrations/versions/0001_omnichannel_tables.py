"""Create the omnichannel_db tables

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

ACTIVE = "status IN ('open', 'pending_human', 'assigned')"


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("channel_code", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("assigned_user_id", sa.Uuid()),
        sa.Column("ai_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("locked_by_user_id", sa.Uuid()),
        sa.Column("subject", sa.String(200)),
        sa.Column("last_message_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('open', 'pending_human', 'assigned', 'resolved', 'closed')", name="ck_conversations_status"
        ),
        # A staff lock always turns the AI off.
        sa.CheckConstraint("ai_enabled = false OR locked_by_user_id IS NULL", name="ck_conversations_lock_ai"),
    )
    op.create_index("ix_conversations_inbox", "conversations", ["organization_id", "status", "last_message_at"])
    op.create_index("ix_conversations_customer_id", "conversations", ["organization_id", "customer_id"])
    op.create_index("ix_conversations_assigned_user_id", "conversations", ["assigned_user_id"])
    # One active conversation per customer and channel.
    op.create_index(
        "uq_conversations_active", "conversations", ["organization_id", "customer_id", "channel_code"], unique=True,
        postgresql_where=sa.text(ACTIVE),
    )

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_code", sa.String(32), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("sender_type", sa.String(16), nullable=False),
        sa.Column("sender_user_id", sa.Uuid()),
        sa.Column("external_message_id", sa.String(128)),
        sa.Column("message_type", sa.String(16), nullable=False, server_default="text"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.CheckConstraint("direction IN ('inbound', 'outbound')", name="ck_messages_direction"),
        sa.CheckConstraint("sender_type IN ('customer', 'ai_agent', 'staff', 'system')", name="ck_messages_sender"),
        sa.CheckConstraint("message_type IN ('text', 'image', 'audio', 'system')", name="ck_messages_type"),
        sa.CheckConstraint("sender_type <> 'staff' OR sender_user_id IS NOT NULL", name="ck_messages_staff_sender"),
    )
    op.create_index("ix_messages_thread", "messages", ["conversation_id", "created_at", "seq"])
    # The same provider event delivered twice creates one message (webhook retries are safe).
    op.create_index(
        "uq_messages_external_id", "messages", ["organization_id", "channel_code", "external_message_id"], unique=True,
        postgresql_where=sa.text("external_message_id IS NOT NULL"),
    )

    op.create_table(
        "escalations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=False),
        sa.Column("reason_detail", sa.String(1000), nullable=False),
        sa.Column("priority", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("triggered_by", sa.String(16), nullable=False),
        sa.Column("assigned_user_id", sa.Uuid()),
        sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolution_notes", sa.String(2000)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high', 'urgent')", name="ck_escalations_priority"),
        sa.CheckConstraint(
            "status IN ('open', 'assigned', 'in_progress', 'resolved', 'cancelled')", name="ck_escalations_status"
        ),
        sa.CheckConstraint(
            "triggered_by IN ('ai_agent', 'customer', 'staff', 'policy')", name="ck_escalations_triggered_by"
        ),
    )
    op.create_index("ix_escalations_queue", "escalations", ["organization_id", "status", "priority", "created_at"])
    op.create_index("ix_escalations_conversation_id", "escalations", ["conversation_id"])
    # One active escalation per conversation.
    op.create_index(
        "uq_escalations_active", "escalations", ["conversation_id"], unique=True,
        postgresql_where=sa.text("status IN ('open', 'assigned', 'in_progress')"),
    )


def downgrade() -> None:
    for table in ("escalations", "messages", "conversations"):
        op.drop_table(table)
