# business-service: `business_db` ER diagram

**Status:** Built. Migrations: `services/business-service/app/db/migrations`.  
**Rules:** [ADR-012](../../adr/ADR-012-database-per-service.md). Only `business-service` connects to `business_db`. A column marked `ref` holds another service's id as a plain `uuid` with no foreign key. Every business table carries `organization_id` for tenancy ([ADR-010](../../adr/ADR-010-multi-tenancy.md)).

Owns companies, staff membership, roles and permissions.

```mermaid
erDiagram
    organizations ||--o{ organization_channels : "enables"
    organizations ||--o{ memberships : "employs"
    roles ||--o{ memberships : "given to"
    roles ||--o{ role_permissions : "grants"
    permissions ||--o{ role_permissions : "granted by"
    organizations {
        uuid id PK
        varchar name
        varchar industry
        varchar plan
        varchar widget_key UK
        varchar timezone
        varchar product_label
        timestamptz created_at
    }
    organization_channels {
        uuid organization_id PK,FK
        varchar code PK "website, email, whatsapp..."
        boolean is_enabled
    }
    memberships {
        uuid id PK
        uuid user_id "ref auth.users"
        uuid organization_id FK
        uuid role_id FK
        uuid manager_user_id "ref auth.users, null"
        boolean is_active
        timestamptz created_at
    }
    roles {
        uuid id PK
        varchar name UK
        varchar description
    }
    permissions {
        uuid id PK
        varchar code UK
        varchar description
    }
    role_permissions {
        uuid role_id PK,FK
        uuid permission_id PK,FK
    }
```
