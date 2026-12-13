# crm-service: `crm_db` ER diagram

**Status:** Tables built (migrations: `services/crm-service/app/db/migrations`). APIs are being added ticket by ticket.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `crm-service` connects to `crm_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

Customers, leads and the timeline stay together so a change and its timeline entry save in one transaction.

```mermaid
erDiagram
    customers ||--o{ customer_contacts : "reached via"
    customers ||--o{ leads : "has"
    customers ||--o{ customer_interactions : "timeline"
    customers ||--o{ follow_ups : "has"
    customers ||--o{ tasks : "about"
    leads ||--o{ follow_ups : "has"
    leads ||--o{ call_logs : "called"
    leads ||--o{ site_visits : "visited"
    leads ||--o{ customer_interactions : "logged"
    follow_ups ||--o{ customer_interactions : "logged"
    customers {
        uuid id PK
        uuid organization_id "ref business"
        varchar full_name
        varchar primary_email
        varchar primary_phone
        enum status "provisional, active, inactive"
        varchar company_name
        varchar preferred_channel
        text notes
        uuid owner_user_id "ref auth.users"
        timestamptz created_at
        timestamptz updated_at
    }
    customer_contacts {
        uuid id PK
        uuid organization_id "ref business"
        uuid customer_id FK
        varchar channel_code
        varchar external_identity "unique per org + channel"
        boolean is_verified
        timestamptz created_at
    }
    leads {
        uuid id PK
        uuid organization_id "ref business"
        uuid customer_id FK
        uuid conversation_id "ref omnichannel"
        varchar title
        varchar product_name
        varchar source_channel_code
        enum status "new ... converted, lost"
        varchar interest_summary
        numeric estimated_value
        uuid assigned_user_id "ref auth.users"
        enum created_actor_type
        uuid created_actor_id
        timestamptz created_at
        timestamptz updated_at
    }
    customer_interactions {
        uuid id PK
        uuid organization_id "ref business"
        uuid customer_id FK
        uuid lead_id FK
        uuid follow_up_id FK
        uuid conversation_id "ref omnichannel"
        uuid escalation_id "ref omnichannel"
        enum event_type
        varchar channel_code
        varchar summary
        enum visibility
        enum actor_type
        uuid actor_id
        jsonb metadata
        timestamptz occurred_at
    }
    follow_ups {
        uuid id PK
        uuid organization_id "ref business"
        uuid customer_id FK
        uuid lead_id FK
        uuid conversation_id "ref omnichannel"
        uuid assigned_user_id "ref auth.users"
        varchar channel_code
        timestamptz scheduled_at
        varchar reason
        enum status "scheduled, completed, cancelled, missed"
        enum created_actor_type
        uuid created_actor_id
        varchar notes
        timestamptz completed_at
        timestamptz created_at
    }
    tasks {
        uuid id PK
        uuid organization_id "ref business"
        uuid customer_id FK
        uuid lead_id FK
        uuid conversation_id "ref omnichannel"
        uuid escalation_id "ref omnichannel"
        uuid assigned_user_id "ref auth.users"
        varchar title
        varchar description
        enum priority
        enum status
        timestamptz due_at
        enum created_actor_type
        uuid created_actor_id
        timestamptz created_at
        timestamptz updated_at
    }
    call_logs {
        uuid id PK
        uuid organization_id "ref business"
        uuid lead_id FK
        uuid customer_id FK
        uuid user_id "ref auth.users"
        enum outcome "answered, no_answer, busy..."
        enum temperature
        varchar notes
        timestamptz next_call_at
        boolean handed_over
        timestamptz created_at
    }
    site_visits {
        uuid id PK
        uuid organization_id "ref business"
        uuid lead_id FK
        uuid customer_id FK
        uuid user_id "ref auth.users"
        uuid assigned_by "ref auth.users"
        timestamptz scheduled_at
        varchar location
        enum status "scheduled ... no_show"
        enum outcome "booked ... not_interested"
        varchar notes
        timestamptz completed_at
    }
```
