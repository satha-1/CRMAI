"""Create the crm_db tables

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


def _now(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("primary_email", sa.String(254)),
        sa.Column("primary_phone", sa.String(32)),
        sa.Column("status", sa.String(16), nullable=False, server_default="provisional"),
        sa.Column("company_name", sa.String(160)),
        sa.Column("preferred_channel", sa.String(32)),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("owner_user_id", sa.Uuid()),
        _now(),
        _now("updated_at"),
        sa.CheckConstraint("status IN ('provisional', 'active', 'inactive')", name="ck_customers_status"),
        sa.CheckConstraint("status = 'provisional' OR full_name <> ''", name="ck_customers_named"),
    )
    op.create_index("ix_customers_organization_id", "customers", ["organization_id", "status"])
    op.create_index("ix_customers_primary_email", "customers", ["organization_id", "primary_email"])
    op.create_index("ix_customers_primary_phone", "customers", ["organization_id", "primary_phone"])

    op.create_table(
        "customer_contacts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_code", sa.String(32), nullable=False),
        sa.Column("external_identity", sa.String(320), nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        _now(),
        # The identity-resolution guard: one identity on one channel belongs to one customer.
        sa.UniqueConstraint("organization_id", "channel_code", "external_identity"),
    )
    op.create_index("ix_customer_contacts_customer_id", "customer_contacts", ["customer_id"])

    op.create_table(
        "leads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("conversation_id", sa.Uuid()),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("product_name", sa.String(120)),
        sa.Column("source_channel_code", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.Column("interest_summary", sa.String(1000), nullable=False),
        sa.Column("estimated_value", sa.Numeric(12, 2)),
        sa.Column("assigned_user_id", sa.Uuid()),
        sa.Column("created_actor_type", sa.String(16), nullable=False),
        sa.Column("created_actor_id", sa.Uuid()),
        _now(),
        _now("updated_at"),
        sa.CheckConstraint(
            "status IN ('new', 'contacted', 'qualified', 'unqualified', 'converted', 'lost')", name="ck_leads_status"
        ),
        sa.CheckConstraint("estimated_value IS NULL OR estimated_value >= 0", name="ck_leads_value"),
    )
    op.create_index("ix_leads_organization_id", "leads", ["organization_id", "status"])
    op.create_index("ix_leads_customer_id", "leads", ["customer_id", "status"])
    op.create_index("ix_leads_assigned_user_id", "leads", ["assigned_user_id"])
    # One open lead per customer and product, so create_lead cannot make duplicates. Case-insensitive.
    op.create_index(
        "uq_leads_open_product", "leads", ["organization_id", "customer_id", sa.text("lower(product_name)")], unique=True,
        postgresql_where=sa.text("status IN ('new', 'contacted', 'qualified') AND product_name IS NOT NULL"),
    )

    op.create_table(
        "follow_ups",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id")),
        sa.Column("conversation_id", sa.Uuid()),
        sa.Column("assigned_user_id", sa.Uuid()),
        sa.Column("channel_code", sa.String(32), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="scheduled"),
        sa.Column("created_actor_type", sa.String(16), nullable=False),
        sa.Column("created_actor_id", sa.Uuid()),
        sa.Column("notes", sa.String(1000), nullable=False, server_default=""),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        _now(),
        sa.CheckConstraint("status IN ('scheduled', 'completed', 'cancelled', 'missed')", name="ck_follow_ups_status"),
    )
    op.create_index("ix_follow_ups_due", "follow_ups", ["organization_id", "status", "scheduled_at"])
    op.create_index("ix_follow_ups_customer_id", "follow_ups", ["customer_id"])
    op.create_index("ix_follow_ups_assigned_user_id", "follow_ups", ["assigned_user_id"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id")),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id")),
        sa.Column("conversation_id", sa.Uuid()),
        sa.Column("escalation_id", sa.Uuid()),
        sa.Column("assigned_user_id", sa.Uuid()),
        sa.Column("title", sa.String(140), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False, server_default=""),
        sa.Column("priority", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("created_actor_type", sa.String(16), nullable=False),
        sa.Column("created_actor_id", sa.Uuid()),
        _now(),
        _now("updated_at"),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high', 'urgent')", name="ck_tasks_priority"),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'done', 'cancelled')", name="ck_tasks_status"),
    )
    op.create_index("ix_tasks_queue", "tasks", ["organization_id", "status", "priority"])
    op.create_index("ix_tasks_customer_id", "tasks", ["customer_id"])
    op.create_index("ix_tasks_assigned_user_id", "tasks", ["assigned_user_id"])

    op.create_table(
        "customer_interactions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id")),
        sa.Column("follow_up_id", sa.Uuid(), sa.ForeignKey("follow_ups.id")),
        sa.Column("conversation_id", sa.Uuid()),
        sa.Column("escalation_id", sa.Uuid()),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("channel_code", sa.String(32)),
        sa.Column("summary", sa.String(500), nullable=False),
        sa.Column("visibility", sa.String(16), nullable=False, server_default="customer_safe"),
        sa.Column("actor_type", sa.String(16), nullable=False),
        sa.Column("actor_id", sa.Uuid()),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.CheckConstraint("visibility IN ('customer_safe', 'staff')", name="ck_interactions_visibility"),
        sa.CheckConstraint("actor_type IN ('user', 'ai_agent', 'system')", name="ck_interactions_actor"),
    )
    op.create_index("ix_customer_interactions_timeline", "customer_interactions", ["customer_id", "occurred_at", "seq"])

    op.create_table(
        "call_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id"), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("temperature", sa.String(16)),
        sa.Column("notes", sa.String(1000), nullable=False, server_default=""),
        sa.Column("next_call_at", sa.DateTime(timezone=True)),
        sa.Column("handed_over", sa.Boolean(), nullable=False, server_default=sa.false()),
        _now(),
        sa.CheckConstraint(
            "outcome IN ('answered', 'no_answer', 'busy', 'wrong_number', 'call_back')", name="ck_call_logs_outcome"
        ),
    )
    op.create_index("ix_call_logs_lead_id", "call_logs", ["lead_id"])
    op.create_index("ix_call_logs_user_id", "call_logs", ["organization_id", "user_id"])

    op.create_table(
        "site_visits",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), sa.ForeignKey("leads.id"), nullable=False),
        sa.Column("customer_id", sa.Uuid(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by", sa.Uuid()),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("location", sa.String(300), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="scheduled"),
        sa.Column("outcome", sa.String(16)),
        sa.Column("notes", sa.String(1000), nullable=False, server_default=""),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        _now(),
        sa.CheckConstraint(
            "status IN ('scheduled', 'on_the_way', 'checked_in', 'completed', 'cancelled', 'no_show')",
            name="ck_site_visits_status",
        ),
        sa.CheckConstraint(
            "outcome IS NULL OR outcome IN ('booked', 'negotiating', 'interested', 'not_interested')",
            name="ck_site_visits_outcome",
        ),
    )
    op.create_index("ix_site_visits_lead_id", "site_visits", ["lead_id"])
    op.create_index("ix_site_visits_user_id", "site_visits", ["organization_id", "user_id", "scheduled_at"])


def downgrade() -> None:
    for table in (
        "site_visits", "call_logs", "customer_interactions", "tasks", "follow_ups", "leads", "customer_contacts",
        "customers",
    ):
        op.drop_table(table)
