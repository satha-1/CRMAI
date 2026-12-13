# omnichannel-service: `omnichannel_db` ER diagram

**Status:** Tables built (migrations: `services/omnichannel-service/app/db/migrations`). Inbox, messages and staff reply APIs are in; widget, takeover and escalation APIs come next.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `omnichannel-service` connects to `omnichannel_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

```mermaid
erDiagram
    conversations ||--o{ messages : "contains"
    conversations ||--o{ escalations : "escalated as"
    conversations {
        uuid id PK
        uuid organization_id "ref business"
        uuid customer_id "ref crm"
        varchar channel_code
        enum status "open, pending_human, assigned, resolved, closed"
        uuid assigned_user_id "ref auth.users"
        boolean ai_enabled
        uuid locked_by_user_id "ref auth.users"
        varchar subject
        timestamptz last_message_at
        timestamptz created_at
        timestamptz updated_at
    }
    messages {
        uuid id PK
        uuid organization_id "ref business"
        uuid conversation_id FK
        varchar channel_code
        enum direction "inbound, outbound"
        enum sender_type "customer, ai_agent, staff, system"
        uuid sender_user_id "ref auth.users"
        varchar external_message_id "unique per channel, dedupe"
        enum message_type
        text content
        jsonb metadata
        timestamptz created_at
    }
    escalations {
        uuid id PK
        uuid organization_id "ref business"
        uuid conversation_id FK
        uuid customer_id "ref crm"
        varchar reason_code
        varchar reason_detail
        enum priority
        enum status
        enum triggered_by
        uuid assigned_user_id "ref auth.users"
        timestamptz sla_due_at
        varchar resolution_notes
        timestamptz resolved_at
        timestamptz created_at
    }
```
