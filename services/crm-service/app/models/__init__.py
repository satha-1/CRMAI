# crm_db tables (ADR-012, docs/services/crm-service/ER-DIAGRAM.md). The migrations in app/db/migrations create them.
# Indexes and constraints live in the migrations only, so autogenerate sees no drift.
# Ids of records in other services (users, conversations, escalations) are plain uuids with no foreign key.
# shortcut: status-like columns are varchar checked in the API schemas, not PostgreSQL enums; switch if values start to drift.
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow

EVENT_TYPES = (
    "first_contact", "inquiry", "lead_created", "qualification", "follow_up_scheduled", "follow_up_completed",
    "conversion", "purchase", "support", "complaint", "escalation", "resolution", "channel_switch", "profile_updated",
)
ACTOR_TYPES = ("user", "ai_agent", "system")
VISIBILITIES = ("customer_safe", "staff")


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column()
    full_name: Mapped[str] = mapped_column(String(160))
    primary_email: Mapped[str | None] = mapped_column(String(254))
    primary_phone: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="provisional")
    company_name: Mapped[str | None] = mapped_column(String(160))
    preferred_channel: Mapped[str | None] = mapped_column(String(32))
    notes: Mapped[str] = mapped_column(Text, default="")
    owner_user_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CustomerContact(Base):
    __tablename__ = "customer_contacts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    channel_code: Mapped[str] = mapped_column(String(32))
    external_identity: Mapped[str] = mapped_column(String(320))
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column()
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    conversation_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(String(120))
    product_name: Mapped[str | None] = mapped_column(String(120))
    source_channel_code: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="new")
    interest_summary: Mapped[str] = mapped_column(String(1000))
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    assigned_user_id: Mapped[uuid.UUID | None]
    created_actor_type: Mapped[str] = mapped_column(String(16))
    created_actor_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FollowUp(Base):
    __tablename__ = "follow_ups"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id"))
    conversation_id: Mapped[uuid.UUID | None]
    assigned_user_id: Mapped[uuid.UUID | None]
    channel_code: Mapped[str] = mapped_column(String(32))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    created_actor_type: Mapped[str] = mapped_column(String(16))
    created_actor_id: Mapped[uuid.UUID | None]
    notes: Mapped[str] = mapped_column(String(1000), default="")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id"))
    conversation_id: Mapped[uuid.UUID | None]
    escalation_id: Mapped[uuid.UUID | None]
    assigned_user_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(String(140))
    description: Mapped[str] = mapped_column(String(2000), default="")
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    status: Mapped[str] = mapped_column(String(16), default="open")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_actor_type: Mapped[str] = mapped_column(String(16))
    created_actor_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CustomerInteraction(Base):
    """The customer timeline. Append-only: write rows with app.services.journey_service.append."""

    __tablename__ = "customer_interactions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id"))
    follow_up_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("follow_ups.id"))
    conversation_id: Mapped[uuid.UUID | None]
    escalation_id: Mapped[uuid.UUID | None]
    event_type: Mapped[str] = mapped_column(String(32))
    channel_code: Mapped[str | None] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(String(500))
    visibility: Mapped[str] = mapped_column(String(16), default="customer_safe")
    actor_type: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID | None]
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Insertion order, so events with the same occurred_at keep the order they were written in.
    seq: Mapped[int] = mapped_column(BigInteger, Identity())


class CallLog(Base):
    __tablename__ = "call_logs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    user_id: Mapped[uuid.UUID]
    outcome: Mapped[str] = mapped_column(String(16))
    temperature: Mapped[str | None] = mapped_column(String(16))
    notes: Mapped[str] = mapped_column(String(1000), default="")
    next_call_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handed_over: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SiteVisit(Base):
    __tablename__ = "site_visits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID]
    lead_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leads.id"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    user_id: Mapped[uuid.UUID]
    assigned_by: Mapped[uuid.UUID | None]
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    outcome: Mapped[str | None] = mapped_column(String(16))
    notes: Mapped[str] = mapped_column(String(1000), default="")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


__all__ = [
    "ACTOR_TYPES", "EVENT_TYPES", "VISIBILITIES", "Base", "CallLog", "Customer", "CustomerContact",
    "CustomerInteraction", "FollowUp", "Lead", "SiteVisit", "Task",
]
