# notification-service: `notification_db` ER diagram

**Status:** Planned. No code yet; build the tables from this diagram.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `notification-service` connects to `notification_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

`reminders` is new. The scanners cannot read crm or omnichannel tables any more, so those services send a reminder when a follow-up is scheduled or an escalation gets an SLA, and the scanner works from this table.

```mermaid
erDiagram
    reminders ||--o{ notifications : "fires"
    notifications {
        uuid id PK
        uuid organization_id "ref business"
        uuid user_id "ref auth.users"
        uuid reminder_id FK "null for direct events"
        varchar type
        varchar title
        varchar body
        varchar entity_type
        uuid entity_id "ref owning service"
        boolean is_read
        timestamptz created_at
    }
    reminders {
        uuid id PK
        uuid organization_id "ref business"
        varchar entity_type "follow_up, escalation"
        uuid entity_id "ref crm or omnichannel"
        uuid user_id "ref auth.users"
        timestamptz due_at
        enum status "pending, fired, cancelled"
        timestamptz fired_at
        timestamptz created_at
    }
```
