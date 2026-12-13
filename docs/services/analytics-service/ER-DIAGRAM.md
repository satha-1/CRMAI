# analytics-service: `analytics_db` ER diagram

**Status:** Planned. No code yet; build the tables from this diagram.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `analytics-service` connects to `analytics_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

Analytics can no longer read other databases. A nightly job asks each service for daily counts and stores them here; dashboards read only this table.

```mermaid
erDiagram
    metric_snapshots {
        uuid id PK
        uuid organization_id "ref business"
        date day
        varchar metric "leads_created, conversations_resolved, escalations_opened, ai_replies..."
        uuid user_id "ref auth.users, null for company totals"
        numeric value
        timestamptz computed_at
    }
```
